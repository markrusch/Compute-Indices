# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mark Rusch
"""EU-CRI index calculation (methodology-hashed: changes require a version bump).

Pure functions — no database access — so the whole calculation is golden-file testable.
Implements METHODOLOGY.md §3 exactly.

v0.3.0 aggregates over **offers**, not over one representative price per provider. That
single change is what makes the estimator sound. A weighted median over ~6 providers has
∂I/∂p = 1 for exactly one constituent and 0 for every other, and steps discontinuously when
the 50% crossing point moves between names — measured on the real panel, +10% on four of six
constituents moved the print by 0.00%. A weighted median over many GPU-count-weighted offers
is the SOFR construction: dense enough to be locally smooth, and it always lands on a price
someone actually quoted (which, on this bimodal panel, a mean provably does not — the mean
falls in the empty interval between the neocloud and hyperscaler clusters).

Concentration is controlled in two stages so density does not become capture:
offers are weighted by capacity within a provider, then each provider's *aggregate* share
is capped and redistributed pro-rata, then that share is spread back over its offers.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date as date_type
from datetime import datetime

from tci.config import Factors
from tci.models import Constituent, IndexPrint
from tci.normalise import NormalisedObs
from tci.weights import apply_concentration_cap


def trim_clamp(values: Sequence[float], k: int) -> tuple[list[float], float, float]:
    """Clamp the k highest and k lowest values to the k-th order statistic from each end.

    Count-based, not percentile-based. Nearest-rank percentile winsorising is *inert* at
    this panel size: at n=6 both p5/p95 and p10/p90 resolve to (min, max) and clamp
    nothing, so the shipped `winsorise_pct: [5, 95]` was a no-op for the entire history of
    the index. A count-based trim binds at every n.
    """
    if not values:
        raise ValueError("empty value list")
    ordered = sorted(values)
    if k <= 0:
        return list(values), ordered[0], ordered[-1]
    k = min(k, (len(ordered) - 1) // 2)
    lo, hi = ordered[k], ordered[len(ordered) - 1 - k]
    return [min(max(v, lo), hi) for v in values], lo, hi


def weighted_median(
    pairs: Sequence[tuple[float, float]], tie_tolerance: float = 0.0
) -> float:
    """Lower weighted median of (price, weight) pairs.

    Sort by price ascending; return the first price at which cumulative weight reaches 50%
    of total weight. Callers guarantee a deterministic secondary order.

    `tie_tolerance` (v0.12.0+, relative) is how close to half the cumulative weight must
    come to count as reaching it. Every weight is built from small integers, so on most
    days the sellers below the middle hold exactly half the weight and the stated rule
    gives the lower of two prices. In floating point "exactly half" is only exact to the
    last bit, and when the cumulative sum lands one ulp short the upper price prints:
    CHANGELOG 0.11.1 found three headline prints ($3.49, $3.64 and $3.99 on 12 September,
    28 September and 10 October 2026, against $3.25, $3.56 and $3.93 under the stated
    rule), and to 4 December the record holds 16 such headline prints, the last five on
    24 to 28 November ($4.41 against $4.39), and 19 in the neocloud series. v0.12.0 sets a
    tolerance of 1e-9: over the 153 stored books that cleared the gate up to 4 December
    2026, 102 cumulative sums sat within 1e-12 of half and the nearest one that was not a
    tie was 0.95% away, so the tolerance decides only ties. It is 0 under every earlier
    version, and with 0 the comparison is the one those prints were computed with.
    """
    if not pairs:
        raise ValueError("empty observation list")
    ordered = sorted(pairs, key=lambda p: p[0])
    # A plain left fold, deliberately not built-in sum(). Python 3.12 made sum() use
    # compensated summation, which moves `total` by an ulp. That is enough to flip a print
    # whose cumulative weight lands on 50% exactly: re-run under 3.13, the 8 October H100
    # print came out $3.85/GPU-hr against the $3.70/GPU-hr published from CI on 3.11, and
    # thirty prints from 4 October no longer reproduced. The fold is the arithmetic every
    # published print was computed with, and it is the same on every interpreter.
    total = 0.0
    for _, w in ordered:
        total += w
    if total <= 0:
        raise ValueError("non-positive total weight")
    half = 0.5 * total
    if tie_tolerance:
        half -= half * tie_tolerance
    cumulative = 0.0
    for price, weight in ordered:
        cumulative += weight
        if cumulative >= half:
            return price
    return ordered[-1][0]  # floating-point safety net


def _staleness_days(last_verified: str, on_date: str) -> int:
    lv = datetime.strptime(last_verified, "%Y-%m-%d").date()
    return (date_type.fromisoformat(on_date) - lv).days


def _offer_capacity(obs: NormalisedObs, factors: Factors) -> float:
    """Capacity a single offer contributes.

    Observable only for offers that state their size; a catalog row that does not is
    given the default, because its multiplicity is region enumeration, not inventory.
    """
    if obs.gpu_count is None:
        return float(factors.weights.default_capacity)
    return float(min(obs.gpu_count, factors.weights.capacity_cap))


def provider_offers(
    observations: Sequence[NormalisedObs],
    factors: Factors,
    on_date: str,
    population: frozenset[str] | None = None,
) -> tuple[dict[str, list[NormalisedObs]], dict[str, str]]:
    """Group qualifying offers by provider, and record why any provider was excluded.

    `population` restricts to a set of market segments — the tier-segregation control.
    The constituent distribution is bimodal (measured separation 5.4 sd between the
    neocloud/marketplace cluster and the hyperscaler cluster), so series draw from one
    side of that gap, never across it.
    """
    kept: dict[str, list[NormalisedObs]] = {}
    excluded: dict[str, str] = {}
    for obs in observations:
        if population is not None and obs.segment not in population:
            excluded.setdefault(obs.provider, "out_of_population")
            continue
        if obs.last_verified is not None and (
            _staleness_days(obs.last_verified, on_date) > factors.staleness.exclude_days
        ):
            excluded.setdefault(obs.provider, "stale")
            continue
        kept.setdefault(obs.provider, []).append(obs)
    for provider in kept:
        excluded.pop(provider, None)  # a provider with any surviving offer is not excluded
    return kept, excluded


def compute_print(
    date: str,
    series: str,
    observations: Sequence[NormalisedObs],
    factors: Factors,
    fx: tuple[float, str] | None,
    population: frozenset[str] | None = None,
    prev_prices: Mapping[str, float] | None = None,
    provider_weights: Mapping[str, float] | None = None,
    not_in_panel: frozenset[str] = frozenset(),
) -> IndexPrint:
    """Compute one print. prev_prices (provider -> last included price) drives jump flags.

    `not_in_panel` names providers observed today in this series' class whom the panel
    does not admit. They take no part in the calculation; they are listed in the audit
    set so a reader can see who was left out and why.
    """
    kept, excluded = provider_offers(observations, factors, date, population)
    for provider in not_in_panel:
        if provider not in kept:
            excluded.setdefault(provider, "not_in_panel")

    n_providers = len(kept)
    n_offers = sum(len(v) for v in kept.values())
    n_executable = sum(
        1 for offers in kept.values() for o in offers if o.tier == "executable"
    )

    def gapped(flag: str) -> IndexPrint:
        audit = tuple(
            Constituent(
                provider=p, source=offers[0].source, tier=offers[0].tier,
                price_usd=min(o.price_usd for o in offers),
                weight=0.0, included=False, exclusion_reason="insufficient_sources",
            )
            for p, offers in sorted(kept.items())
        ) + tuple(
            Constituent(
                provider=p, source="", tier="", price_usd=0.0, weight=0.0,
                included=False, exclusion_reason=reason,
            )
            for p, reason in sorted(excluded.items())
        )
        return IndexPrint(
            date=date, series=series, value_usd=None, value_eur=None,
            fx_rate=fx[0] if fx else None, fx_date=fx[1] if fx else None,
            n_sources=n_providers, n_executable=n_executable,
            flags=flag, constituents=audit,
        )

    if n_providers < factors.aggregation.min_providers:
        return gapped("insufficient_sources")
    if n_offers < factors.aggregation.min_offers:
        return gapped("insufficient_offers")

    # --- stage 1: raw provider weight -------------------------------------------------
    # v0.3.0 weights a provider by TIER ONLY, not by capacity. Capacity is unobservable
    # for every list source — they disclose a rate card, not inventory — so the old
    # `default_capacity: 8` made AWS and Seeweb identical while giving vast.ai, which
    # honestly discloses a real 2-GPU offer, a *lower* weight than either. That inverted
    # the very hierarchy the executable multiplier exists to express. Capacity still
    # drives weighting where it is genuinely observed: between offers within a provider
    # (stage 2). A provider absent from an effective review is not penalised, because
    # under a tier-only rule there is no history to be missing.
    raw_weight: dict[str, float] = {}
    provider_flags: dict[str, str] = {}
    for provider, offers in kept.items():
        executable = any(o.tier == "executable" for o in offers)
        raw_weight[provider] = (
            factors.weights.executable_multiplier if executable else 1.0
        )

    ordered_providers = sorted(kept)
    shares, capped_idx = apply_concentration_cap(
        [raw_weight[p] for p in ordered_providers], factors.weights.max_weight_share_pct
    )
    provider_share = dict(zip(ordered_providers, shares, strict=True))
    for i, provider in enumerate(ordered_providers):
        if i in capped_idx:
            existing = provider_flags.get(provider, "")
            provider_flags[provider] = (
                "weight_capped" if not existing else f"{existing},weight_capped"
            )

    # --- stage 2: spread each provider's share over its offers ------------------------
    offer_pairs: list[tuple[float, float, str]] = []  # (price, weight, provider)
    for provider in ordered_providers:
        offers = kept[provider]
        caps = [_offer_capacity(o, factors) for o in offers]
        total_cap = sum(caps) or float(len(offers))
        share = provider_share[provider]
        for obs, cap in zip(offers, caps, strict=True):
            offer_pairs.append((obs.price_usd, share * (cap / total_cap), provider))

    # --- trim, then weighted median over offers ---------------------------------------
    k = factors.aggregation.trim_for(len(offer_pairs))
    clamped, lo, hi = trim_clamp([p for p, _, _ in offer_pairs], k)
    tol = factors.aggregation.tie_tolerance
    value_usd = weighted_median(
        sorted(
            ((c, w) for c, (_, w, _) in zip(clamped, offer_pairs, strict=True)),
            key=lambda t: t[0],
        ),
        tol,
    )
    value_eur = round(value_usd / fx[0], 6) if fx else None

    # --- audit rows: one per provider, carrying its aggregate share -------------------
    prev = prev_prices or {}
    audit: list[Constituent] = []
    for provider in ordered_providers:
        offers = kept[provider]
        idx = [i for i, (_, _, p) in enumerate(offer_pairs) if p == provider]
        # audit shows the price the provider ACTUALLY quoted, never the clamped value —
        # the clamp is recorded as a reason instead, so the trim is visible not silent
        rep = (
            weighted_median([(offer_pairs[i][0], offer_pairs[i][1]) for i in idx], tol)
            if idx
            else min(o.price_usd for o in offers)
        )
        flags = provider_flags.get(provider, "")
        last = prev.get(provider)
        if last is not None and last > 0 and abs(rep - last) / last * 100.0 > factors.jump_flag_pct:
            flags = "jump" if not flags else f"{flags},jump"
        reason = None
        if any(clamped[i] != offer_pairs[i][0] for i in idx):
            reason = "trimmed"
        audit.append(
            Constituent(
                provider=provider,
                source=offers[0].source,
                # The tier the provider was priced from. On-demand prints only ever see
                # `executable` and `list`; a spot print (v0.11.0) records `spot`.
                tier=("executable" if any(o.tier == "executable" for o in offers)
                      else offers[0].tier),
                price_usd=round(rep, 6),
                weight=round(provider_share[provider], 6),
                included=True,
                exclusion_reason=reason,
                flags=flags,
            )
        )
    for provider, reason in sorted(excluded.items()):
        audit.append(
            Constituent(
                provider=provider, source="", tier="", price_usd=0.0, weight=0.0,
                included=False, exclusion_reason=reason,
            )
        )

    executable_share = sum(
        w for _, w, p in offer_pairs
        if any(o.tier == "executable" for o in kept[p])
    )
    flags = ""
    if executable_share <= 0:
        flags = "no_executable_input"  # a list-price-only print, and it says so

    return IndexPrint(
        date=date, series=series, value_usd=round(value_usd, 6), value_eur=value_eur,
        fx_rate=fx[0] if fx else None, fx_date=fx[1] if fx else None,
        n_sources=n_providers, n_executable=n_executable, flags=flags,
        constituents=tuple(audit),
    )
