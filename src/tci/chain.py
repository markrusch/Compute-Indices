# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mark Rusch
"""EU-CRI-H100-PI, the matched-seller price index (methodology-hashed from v0.12.0).

Pure functions, no database access, so the whole chain is golden-file testable. The
database glue (which sessions printed, what the record holds) is in commands.py.

WHY A SECOND SERIES. The headline is a lower weighted median over seven or eight sellers,
so on every print it equals one seller's posted price, and it moves when the panel does.
From 22 September to 4 December 2026, 41 of 62 day-to-day steps were exactly zero, and
eight of the nine steps above 2% fell on sessions when RunPod or vast.ai entered or left
the panel (+10.5% on 9 November, -9.5% on 11 November, +12.8% on 12 November); one, on
9 October, was RunPod changing its price. That is a sound level estimator and a poor
measure of price change. This index measures only price change: each seller's price against its own
earlier price, so a seller entering or leaving moves nothing.

THE RULES, AND THE FAILURE EACH ONE PREVENTS.

Matching is by product, not by the seller's representative price. A product is one
(provider, GPU count); several admitted offers with the same count on one day (region
rows) price it at their lower median. Scaleway's representative price fell from EUR
3.1928 to EUR 3.1663 on 6 November without any of its prices changing: an 8-GPU SKU at
3.1663 appeared beside the 2- and 4-GPU ones. A seller-level price turns a new SKU into a
price change, which is composition inside one seller, the defect this series exists to
remove. A seller's relative is the geometric mean of its matched products' relatives, and
then every matched seller counts once, so a seller with three node sizes does not vote
three times.

Each product is compared with its price on the seller's reference session, the most recent
earlier session on which the chain printed and the seller was a constituent. Not with
the product's own last appearance: if a seller's 8-GPU node is out of stock for a day
while its 2-GPU node stays listed, and both rise 10% that day, a per-product reference
would count the rise once through the 2-GPU node on the day and again through the 8-GPU
node when it returns. Against the seller's reference session the returning node is new,
and the rise is counted once.

One exception, when no product matches: a seller quoting a single price for every node
size it lists, on both sessions, is compared on that price, because for it the size is
stock and not a product. RunPod is the case (see _assess); without it, its $3.49 to
$3.99 move of 9 October 2026 would never have entered the index.

Printed sessions supply references. A session on which the chain gaps leaves every
matched seller's reference where it was, so the next print chains from the last printed
level and each such seller's relative spans the gap: a price change on a gapped day is
neither lost nor counted twice. The same rule spans a seller's own absence. A reference older than
`max_reference_age_days` is not used; the seller re-enters without a relative, and its
change over that absence is not measured. A seller with no usable reference gets one on a
session that gaps for too few matches (see advance), so a panel that turns over can
recover. If the chain does not print for longer than `max_reference_age_days`, it gaps as
`level_stale` until a new base is set, which is a methodology decision rather than
something this module may do on its own (it would mean carrying a level across the gap).

Equal-weight geometric means at both stages (a Jevons chain). For a fixed set of sellers
a chained geometric mean telescopes exactly into the direct comparison, so a price that
goes up and comes back leaves the level where it started. A chained arithmetic mean of
relatives does not: it drifts upward on every such round trip.

Prices are native: a EUR seller's relative is EUR over EUR, so the index does not move
with EUR/USD. A relative across two currencies means nothing, so a seller whose currency
differs from its reference session matches no product.

ARITHMETIC. Logs, means and the exponential are taken in decimal arithmetic at 34
significant digits with round-half-even, from each float's shortest repr. Python's
`decimal` rounds ln and exp correctly, so the level is the same on every platform and
interpreter; float math.log and math.exp come from the C library and are not. v0.11.1
was a version bump for exactly this class of problem (built-in sum() changed in 3.12).
Product prices and the level are rounded to six decimals, which is also how they are
stored, so the state rebuilt from the record is bit-for-bit the state the replay carries.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date as date_type
from decimal import ROUND_HALF_EVEN, Context, Decimal

from tci.config import ChainIndex
from tci.models import Constituent, IndexPrint
from tci.normalise import NormalisedObs

PRICE_DP = 6
LEVEL_DP = 6
_CTX = Context(prec=34, rounding=ROUND_HALF_EVEN)
_QUANTUM = Decimal(1).scaleb(-LEVEL_DP)

# Exclusion reasons of a seller that is a chain constituent on a printed session without
# contributing a relative. With the matched sellers (included=1) these are the sellers
# whose prices become references.
ENTERED = "entered"  # no earlier printed session as a constituent
REFERENCE_STALE = "reference_stale"  # that session is older than max_reference_age_days
NO_MATCHED_PRODUCT = "no_matched_product"  # none of today's products was on it
CONSTITUENT_REASONS = frozenset({ENTERED, REFERENCE_STALE, NO_MATCHED_PRODUCT})
# Never a constituent.
OFFER_BOOK = "offer_book"
MIXED_CURRENCY = "mixed_currency"
# Gap flags. On a gapped print a seller that would have matched carries the flag as its
# reason; nothing on a gapped print becomes a reference.
INSUFFICIENT_MATCHES = "insufficient_matches"
HEADLINE_GAP = "headline_gap"
# The last printed level is older than max_reference_age_days. Resuming would carry a
# level across a stretch in which no change could be measured; a new base is a
# methodology decision, so the index gaps until a version sets one.
LEVEL_STALE = "level_stale"
BASE = "base"


@dataclass(frozen=True)
class Product:
    """One (provider, GPU count) on one session."""

    gpu_count: int | None
    price_native: float  # lower median of its offers' native prices, rounded to PRICE_DP
    price_usd: float  # the same offer's price in USD at the print's FX (audit only)


@dataclass(frozen=True)
class SellerQuote:
    """Everything the chain reads about one admitted seller on one session."""

    provider: str
    source: str
    tier: str
    currency: str | None  # None when its admitted offers are quoted in more than one
    products: tuple[Product, ...]  # sorted by GPU count, a missing count last


@dataclass(frozen=True)
class Reference:
    """A seller's products on the last printed session it was a constituent of."""

    date: str
    currency: str | None
    prices: tuple[tuple[int | None, float], ...]

    def price_of(self, gpu_count: int | None) -> float | None:
        for key, price in self.prices:
            if key == gpu_count:
                return price
        return None


@dataclass(frozen=True)
class ChainState:
    """What the next session chains from: the last printed level and every reference."""

    level: float | None = None
    level_date: str | None = None
    references: Mapping[str, Reference] = field(default_factory=dict)


def _key_order(gpu_count: int | None) -> tuple[int, int]:
    return (1, 0) if gpu_count is None else (0, gpu_count)


def _lower_median(values: Sequence[float]) -> float:
    ordered = sorted(values)
    return ordered[(len(ordered) - 1) // 2]


def seller_quotes(offers: Mapping[str, Sequence[NormalisedObs]]) -> list[SellerQuote]:
    """Products per seller, from the offers the headline admitted (provider -> offers)."""
    out = []
    for provider in sorted(offers):
        obs = offers[provider]
        if not obs:
            continue
        currencies = {o.currency for o in obs}
        by_key: dict[int | None, list[NormalisedObs]] = {}
        for o in obs:
            by_key.setdefault(o.gpu_count, []).append(o)
        products = []
        for key in sorted(by_key, key=_key_order):
            group = sorted(by_key[key], key=lambda o: (o.price_native, o.price_usd))
            pick = group[(len(group) - 1) // 2]  # lower median, unweighted: same size
            products.append(Product(key, round(pick.price_native, PRICE_DP), pick.price_usd))
        out.append(SellerQuote(
            provider=provider,
            source=obs[0].source,
            tier=("executable" if any(o.tier == "executable" for o in obs) else obs[0].tier),
            currency=next(iter(currencies)) if len(currencies) == 1 else None,
            products=tuple(products),
        ))
    return out


def _dec(x: float) -> Decimal:
    return Decimal(repr(x))


def _fmt(x: float) -> str:
    return format(x, f".{PRICE_DP}f")


def products_text(products: Sequence[Product], ref: Reference | None) -> str:
    """`gpus:price[/ref]` per product, `;`-separated; `-` for an offer that states no size.

    A product with `/ref` matched; one without is new against the reference session (or
    the seller had no usable reference). Every relative in the row can be recomputed from
    this field alone, and the next session's references are read back from it.
    """
    parts = []
    for p in products:
        key = "-" if p.gpu_count is None else str(p.gpu_count)
        part = f"{key}:{_fmt(p.price_native)}"
        ref_price = ref.price_of(p.gpu_count) if ref is not None else None
        if ref_price is not None:
            part += f"/{_fmt(ref_price)}"
        parts.append(part)
    return ";".join(parts)


def parse_products(text: str) -> tuple[tuple[int | None, float], ...]:
    """Today's (GPU count, native price) pairs from a stored `products` field."""
    out: list[tuple[int | None, float]] = []
    for part in text.split(";") if text else []:
        key, _, prices = part.partition(":")
        price = prices.split("/", 1)[0]
        out.append((None if key == "-" else int(key), float(price)))
    return tuple(out)


@dataclass(frozen=True)
class _Seller:
    quote: SellerQuote
    reason: str | None  # None: matched
    ref: Reference | None  # the reference used, or the stale one
    log_relative: Decimal | None = None
    matched_products: tuple[Product, ...] = ()
    ref_prices: tuple[float, ...] = ()  # the reference prices the relative was taken over
    single_price: bool = False  # matched on one price across node sizes (see _assess)


def _single(prices: Iterable[float]) -> float | None:
    distinct = set(prices)
    return next(iter(distinct)) if len(distinct) == 1 else None


def _log_ratio(now: float, before: float) -> Decimal:
    return _CTX.ln(_CTX.divide(_dec(now), _dec(before)))


def _assess(quote: SellerQuote, state: ChainState, cfg: ChainIndex, on: date_type) -> _Seller:
    """Whether a seller matches today, and its relative if it does.

    Products match by GPU count against the seller's reference session. One exception,
    when no product matches: a seller that quotes a single price for every node size it
    lists, today and on its reference session, is compared on that price. For such a
    seller the node size records stock, not a product. RunPod publishes one per-GPU price
    for the H100 and its collector records the largest node in stock: from 22 September
    to 4 December 2026 that node differed from the one on its reference session on 31 of
    the 56 sessions RunPod was compared. Matched strictly by size it would have matched on
    the other 25 only, and its move from $3.49 to $3.99 on 9 October (an 8-GPU node in
    stock on the 8th, a 2-GPU node on the 9th, a 4-GPU node on the 10th) would never have
    entered the index. A seller that prices its sizes differently on either session
    (Lambda, Scaleway) never takes this path; RunPod is the only seller that took it.
    """
    if quote.provider in cfg.exclude_offer_books:
        return _Seller(quote, OFFER_BOOK, None)
    if quote.currency is None:
        return _Seller(quote, MIXED_CURRENCY, None)
    ref = state.references.get(quote.provider)
    if ref is None:
        return _Seller(quote, ENTERED, None)
    if (on - date_type.fromisoformat(ref.date)).days > cfg.max_reference_age_days:
        return _Seller(quote, REFERENCE_STALE, ref)
    if ref.currency != quote.currency:
        return _Seller(quote, NO_MATCHED_PRODUCT, ref)
    logs = []
    matched = []
    befores = []
    for p in quote.products:
        before = ref.price_of(p.gpu_count)
        if before is None:
            continue
        logs.append(_log_ratio(p.price_native, before))
        matched.append(p)
        befores.append(before)
    if logs:
        mean = _CTX.divide(sum(logs, Decimal(0)), Decimal(len(logs)))
        return _Seller(quote, None, ref, mean, tuple(matched), tuple(befores))
    now_single = _single(p.price_native for p in quote.products)
    ref_single = _single(price for _, price in ref.prices)
    if now_single is not None and ref_single is not None:
        return _Seller(quote, None, ref, _log_ratio(now_single, ref_single), quote.products,
                       (ref_single,), single_price=True)
    return _Seller(quote, NO_MATCHED_PRODUCT, ref)


def compute_link(
    date: str,
    quotes: Sequence[SellerQuote],
    state: ChainState,
    cfg: ChainIndex,
    jump_flag_pct: float,
    fx: tuple[float, str] | None,
    headline_printed: bool = True,
) -> IndexPrint:
    """One session of the price index, given the state the previous sessions left.

    `quotes` are the sellers the headline admitted on `date` (seller_quotes), and
    `headline_printed` whether the headline itself printed: the index prices exactly the
    headline's sellers, so a day the headline gaps is a day it gaps too.
    """
    on = date_type.fromisoformat(date)
    if on < date_type.fromisoformat(cfg.base_date):
        raise ValueError(f"{cfg.series} has no session before its base date {cfg.base_date}")
    is_base = state.level is None
    sellers = [_assess(q, state, cfg, on) for q in quotes]
    if is_base:
        # The first session sets the base: every seller enters and nobody has a relative.
        sellers = [
            s if s.reason in (OFFER_BOOK, MIXED_CURRENCY) else _Seller(s.quote, ENTERED, None)
            for s in sellers
        ]
        resting = [s for s in sellers if s.reason == ENTERED]
    else:
        resting = [s for s in sellers if s.reason is None]

    level_age = (
        (on - date_type.fromisoformat(state.level_date)).days
        if state.level_date is not None else 0
    )
    if not headline_printed:
        flag = HEADLINE_GAP
    elif not is_base and level_age > cfg.max_reference_age_days:
        flag = LEVEL_STALE
    elif len(resting) < cfg.min_matched:
        flag = INSUFFICIENT_MATCHES
    else:
        flag = BASE if is_base else ""
    gap = flag in (HEADLINE_GAP, INSUFFICIENT_MATCHES, LEVEL_STALE)

    value: float | None = None
    if not gap:
        if is_base:
            value = cfg.base_value
        else:
            assert state.level is not None
            link_log = _CTX.divide(
                sum((s.log_relative for s in resting if s.log_relative is not None),
                    Decimal(0)),
                Decimal(len(resting)),
            )
            level = _CTX.multiply(_dec(state.level), _CTX.exp(link_log))
            value = float(level.quantize(_QUANTUM, rounding=ROUND_HALF_EVEN, context=_CTX))

    rows = [_row(s, flag if gap else "", 0 if is_base else len(resting), jump_flag_pct)
            for s in sellers]
    return IndexPrint(
        date=date, series=cfg.series, value_usd=value, value_eur=None,
        fx_rate=fx[0] if fx else None, fx_date=fx[1] if fx else None,
        n_sources=len(resting),
        n_executable=sum(1 for s in resting if s.quote.tier == "executable"),
        flags=flag, constituents=tuple(rows),
    )


def _row(s: _Seller, gap_flag: str, n_matched: int, jump_flag_pct: float) -> Constituent:
    """The audit row for one seller.

    `price_native` is the lower median of the products the relative was taken over (all of
    today's products when there is no relative) and `ref_price_native` the same for their
    reference prices; `relative` is the seller's geometric mean over those products, which
    is generally not the ratio of the two medians. `products` holds every product, with
    its reference price where it matched. `single_price` marks a seller matched on one
    price across node sizes (see _assess); its relative is price_native/ref_price_native.
    """
    q = s.quote
    matched = s.reason is None
    shown = s.matched_products if matched else q.products
    relative = float(_CTX.exp(s.log_relative)) if s.log_relative is not None else None
    flags = []
    if s.single_price:
        flags.append("single_price")
    if relative is not None and abs(relative - 1.0) * 100.0 > jump_flag_pct:
        flags.append("jump")
    return Constituent(
        provider=q.provider,
        source=q.source,
        tier=q.tier,
        price_usd=round(_lower_median([p.price_usd for p in shown]), 6),
        weight=round(100.0 / n_matched, 6) if matched and n_matched and not gap_flag else 0.0,
        included=matched and not gap_flag,
        exclusion_reason=gap_flag if matched and gap_flag else s.reason,
        flags=",".join(flags),
        currency=q.currency,
        # Native prices in two currencies have no median; the row records the products.
        price_native=None if q.currency is None else _lower_median(
            [p.price_native for p in shown]),
        ref_date=s.ref.date if s.ref is not None else None,
        ref_price_native=_lower_median(s.ref_prices) if s.ref_prices else None,
        relative=relative,
        products=products_text(q.products, s.ref if matched else None),
    )


def advance(state: ChainState, print_: IndexPrint) -> ChainState:
    """The state after a session: after a print, its level, and a new reference for every
    seller that was a constituent of it; after a gap for too few matches, a reference for
    the sellers that had none to match against, and nothing else.

    The one place a reference is set, whether the print was computed a moment ago or read
    back from the record, so the replay and the record cannot disagree about it.

    WHY A GAP CAN SET REFERENCES. If only printed sessions set them, a panel that turns
    over can never print again: from 4 continuing sellers and 3 newcomers the session gaps
    for want of 5 matches, the newcomers never get a reference, and every later session
    gaps the same way until the old references go stale (found in review on 5 December
    2026, with sellers A-G at the base and A-D plus X, Y, Z thereafter). A seller that
    entered, or whose reference was stale or matched no product, carries no relative, so
    giving it a reference on the gapped session counts nothing twice and loses nothing
    that could have been measured. A seller that did match keeps its old reference: its
    change since then is not yet in the level, and the next print must still count it.
    A gap because the headline did not print, or because the level is stale, sets nothing.
    """
    if print_.value_usd is None:
        if print_.flags != INSUFFICIENT_MATCHES:
            return state
        refs = dict(state.references)
        for c in print_.constituents:
            if c.exclusion_reason in CONSTITUENT_REASONS:
                refs[c.provider] = Reference(
                    date=print_.date, currency=c.currency,
                    prices=parse_products(c.products or ""),
                )
        return ChainState(level=state.level, level_date=state.level_date, references=refs)
    refs = dict(state.references)
    for c in print_.constituents:
        if c.included or c.exclusion_reason in CONSTITUENT_REASONS:
            refs[c.provider] = Reference(
                date=print_.date, currency=c.currency, prices=parse_products(c.products or "")
            )
    return ChainState(level=print_.value_usd, level_date=print_.date, references=refs)


@dataclass(frozen=True)
class Session:
    """One session's inputs to the chain."""

    date: str
    quotes: tuple[SellerQuote, ...]
    headline_printed: bool
    fx: tuple[float, str] | None = None


def replay(
    sessions: Iterable[Session],
    cfg: ChainIndex,
    jump_flag_pct: float,
    state: ChainState | None = None,
) -> tuple[list[IndexPrint], ChainState]:
    """Fold compute_link over sessions in date order: every print, and the final state."""
    current = state if state is not None else ChainState()
    prints = []
    for s in sessions:
        p = compute_link(s.date, s.quotes, current, cfg, jump_flag_pct, s.fx,
                         headline_printed=s.headline_printed)
        prints.append(p)
        current = advance(current, p)
    return prints, current
