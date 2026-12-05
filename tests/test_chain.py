# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mark Rusch
"""tci.chain, the price index (v0.12.0), on invented sessions: no database.

Each test states the index-number property it guards. The ones that matter most are the
ones a chain gets wrong quietly: a price change made while a seller is out of the panel,
or on a day the index gaps, must be counted exactly once, and a new node size must not
read as a price change.
"""

from __future__ import annotations

from decimal import Context, Decimal
from fractions import Fraction

import pytest

from tci import chain
from tci.config import ChainIndex
from tci.models import IndexPrint
from tci.normalise import NormalisedObs

CFG = ChainIndex(
    series="EU-CRI-H100-PI", base_date="2026-09-22", base_value=100.0,
    exclude_offer_books=frozenset({"vast.ai"}), max_reference_age_days=30, min_matched=5,
)
JUMP = 30.0
FX = (1.15, "2026-09-21")


def offer(provider: str, price: float, gpus: int | None = 8, currency: str = "USD",
          fx: float = 1.15, tier: str = "list") -> NormalisedObs:
    usd = price * fx if currency == "EUR" else price
    return NormalisedObs(
        provider=provider, source=provider, segment="neocloud", tier=tier,
        model_class="H100", gpu_model="H100_SXM", gpu_count=gpus, price_usd=usd,
        currency=currency, price_native=price, country="DE", last_verified=None,
    )


def quotes(*offers: NormalisedObs) -> tuple[chain.SellerQuote, ...]:
    by: dict[str, list[NormalisedObs]] = {}
    for o in offers:
        by.setdefault(o.provider, []).append(o)
    return tuple(chain.seller_quotes(by))


STABLE = ("a", "b", "c", "d", "e")


def panel(day_prices: dict[str, float], extra: tuple[NormalisedObs, ...] = ()
          ) -> tuple[chain.SellerQuote, ...]:
    return quotes(*(offer(p, v) for p, v in day_prices.items()), *extra)


def flat(**changed: float) -> dict[str, float]:
    """Five sellers at 4.00, any of them overridden."""
    return {p: changed.get(p, 4.0) for p in STABLE}


def run(*days: tuple[str, tuple[chain.SellerQuote, ...]] | tuple[str, tuple[
        chain.SellerQuote, ...], bool]) -> tuple[list[IndexPrint], chain.ChainState]:
    sessions = [
        chain.Session(d[0], d[1], d[2] if len(d) > 2 else True, FX)  # type: ignore[misc]
        for d in days
    ]
    return chain.replay(sessions, CFG, JUMP)


def row(p: IndexPrint, provider: str):  # type: ignore[no-untyped-def]
    return next(c for c in p.constituents if c.provider == provider)


def geo(*relatives: float) -> float:
    """An independent equal-weight geometric mean, in exact rationals where possible."""
    ctx = Context(prec=50)
    logs = [ctx.ln(Decimal(repr(r))) for r in relatives]
    return float(ctx.exp(sum(logs, Decimal(0)) / len(logs)))


# --- base -------------------------------------------------------------------------------


def test_the_base_session_prints_the_base_value_and_every_seller_enters() -> None:
    prints, state = run(("2026-09-22", panel(flat(), (offer("x", 2.0),))))
    base = prints[0]
    assert base.value_usd == 100.0 and base.flags == "base"
    assert base.n_sources == 6
    assert {c.exclusion_reason for c in base.constituents} == {"entered"}
    assert not any(c.included for c in base.constituents)
    assert set(state.references) == set(STABLE) | {"x"}


def test_a_base_below_the_gate_is_a_gap_and_the_next_session_tries_again() -> None:
    prints, state = run(
        ("2026-09-22", panel({"a": 4.0, "b": 4.0, "c": 4.0, "d": 4.0})),
        ("2026-09-23", panel(flat())),
    )
    assert prints[0].value_usd is None and prints[0].flags == "insufficient_matches"
    assert prints[1].value_usd == 100.0 and prints[1].flags == "base"
    assert state.level_date == "2026-09-23"


def test_no_session_before_the_base_date() -> None:
    with pytest.raises(ValueError):
        chain.compute_link("2026-09-21", panel(flat()), chain.ChainState(), CFG, JUMP, FX)


# --- the link ---------------------------------------------------------------------------


def test_unchanged_prices_leave_the_level_exactly_where_it_was() -> None:
    prints, _ = run(*[(f"2026-09-{d}", panel(flat())) for d in range(22, 30)])
    assert [p.value_usd for p in prints] == [100.0] * 8
    assert all(c.relative == 1.0 for c in prints[-1].constituents)


def test_one_sellers_move_enters_as_an_equal_weight_geometric_mean() -> None:
    prints, _ = run(("2026-09-22", panel(flat())), ("2026-09-23", panel(flat(a=4.6))))
    assert prints[1].value_usd == round(100.0 * geo(4.6 / 4.0, 1, 1, 1, 1), 6)
    a = row(prints[1], "a")
    assert a.included and a.weight == 20.0 and a.relative == pytest.approx(1.15, abs=1e-15)
    assert prints[1].n_sources == 5


def test_rounding_is_six_decimals_on_the_previous_rounded_level() -> None:
    # 3.49 -> 3.99 for one of six sellers: the level is the rounded previous level times
    # the link, rounded half-even to six decimals, and nothing carries the unrounded value.
    six = {**flat(), "f": 3.49}
    prints, state = run(("2026-09-22", panel(six)),
                        ("2026-09-23", panel({**six, "f": 3.99})),
                        ("2026-09-24", panel({**six, "f": 3.99, "a": 4.04})))
    link1 = (Fraction("3.99") / Fraction("3.49"))
    first = Context(prec=60).exp(Context(prec=60).ln(Decimal(link1.numerator) /
                                                     Decimal(link1.denominator)) / 6)
    expected = (Decimal(100) * first).quantize(Decimal("0.000001"))
    assert prints[1].value_usd == float(expected)
    assert state.level == prints[2].value_usd
    second = Context(prec=60).exp(Context(prec=60).ln(Decimal("4.04") / Decimal("4")) / 6)
    assert prints[2].value_usd == float((expected * second).quantize(Decimal("0.000001")))


def test_entry_moves_nothing_and_the_entrant_is_matched_from_the_next_session() -> None:
    prints, _ = run(
        ("2026-09-22", panel(flat())),
        ("2026-09-23", panel(flat(), (offer("new", 9.99),))),
        ("2026-09-24", panel(flat(), (offer("new", 10.99),))),
    )
    assert prints[1].value_usd == 100.0
    assert row(prints[1], "new").exclusion_reason == "entered"
    assert row(prints[2], "new").included
    assert prints[2].value_usd == round(100.0 * geo(10.99 / 9.99, 1, 1, 1, 1, 1), 6)


def test_exit_moves_nothing() -> None:
    six = {**flat(), "f": 2.0}
    prints, _ = run(("2026-09-22", panel(six)), ("2026-09-23", panel(flat())))
    assert prints[1].value_usd == 100.0 and prints[1].n_sources == 5


# --- absences and gaps: each change counted exactly once ---------------------------------


def test_a_price_change_during_a_four_session_absence_is_counted_once_on_return() -> None:
    six = {**flat(), "runpod": 3.49}
    away = flat()
    back = {**flat(), "runpod": 3.99}
    prints, _ = run(
        ("2026-11-01", panel(six)),
        ("2026-11-02", panel(away)), ("2026-11-03", panel(away)),
        ("2026-11-04", panel(away)), ("2026-11-05", panel(away)),
        ("2026-11-06", panel(back)),
        ("2026-11-07", panel(back)), ("2026-11-08", panel(back)),
    )
    levels = [p.value_usd for p in prints]
    assert levels[:5] == [100.0] * 5  # absent: the others did not move, nor does the index
    rp = row(prints[5], "runpod")
    assert rp.included and rp.ref_date == "2026-11-01" and rp.ref_price_native == 3.49
    assert rp.relative == pytest.approx(3.99 / 3.49, abs=1e-15)
    once = round(100.0 * geo(3.99 / 3.49, 1, 1, 1, 1, 1), 6)
    assert levels[5:] == [once] * 3  # counted on return, and never again


def test_a_fall_taken_during_an_absence_is_counted_too() -> None:
    # The ratchet METHODOLOGY.md §3.1 describes: exit high, re-enter low, and a divisor
    # reset launders the fall. Compared with its own last price, the fall is counted.
    six = {**flat(), "f": 4.0}
    up = {**flat(), "f": 4.4}
    down = {**flat(), "f": 4.0}
    prints, _ = run(
        ("2026-11-01", panel(six)), ("2026-11-02", panel(up)),
        ("2026-11-03", panel(flat())), ("2026-11-04", panel(down)),
    )
    assert prints[1].value_usd > 100.0
    assert prints[3].value_usd == 100.0


def test_a_change_on_a_gapped_session_is_neither_lost_nor_counted_twice() -> None:
    # Session 2 gaps (four matched). Seller a moved on the gapped day and again on the day
    # the chain resumes; b moved only on the gapped day. The resumed link compares every
    # seller with the last PRINTED session, so each change appears exactly once.
    prints, state = run(
        ("2026-11-01", panel(flat())),
        ("2026-11-02", panel({"a": 4.4, "b": 4.2, "c": 4.0, "d": 4.0})),
        ("2026-11-03", panel(flat(a=4.6, b=4.2))),
        ("2026-11-04", panel(flat(a=4.6, b=4.2))),
    )
    gap = prints[1]
    assert gap.value_usd is None and gap.flags == "insufficient_matches"
    assert row(gap, "a").exclusion_reason == "insufficient_matches" and not row(gap, "a").included
    resumed = prints[2]
    assert row(resumed, "a").ref_date == "2026-11-01"
    assert resumed.value_usd == round(100.0 * geo(4.6 / 4.0, 4.2 / 4.0, 1, 1, 1), 6)
    assert prints[3].value_usd == resumed.value_usd
    assert state.level_date == "2026-11-04"


def test_a_headline_gap_is_a_gap_and_changes_no_reference() -> None:
    prints, state = run(
        ("2026-11-01", panel(flat())),
        ("2026-11-02", panel(flat(a=5.0)), False),
        ("2026-11-03", panel(flat(a=5.0))),
    )
    assert prints[1].value_usd is None and prints[1].flags == "headline_gap"
    assert row(prints[2], "a").ref_date == "2026-11-01"
    assert prints[2].value_usd == round(100.0 * geo(5.0 / 4.0, 1, 1, 1, 1), 6)


def test_a_panel_that_turns_over_recovers_on_the_next_session() -> None:
    """Sellers a-g at the base; from the next day a-d stay and x, y, z arrive. Four
    matches is below the gate, so that day gaps. Before 5 December 2026 a gap set no
    references, the newcomers never got one, and the index gapped every day until a-d's
    references went stale, after which it could never print again (found in review). The
    newcomers now take a reference on the gapped session; a-d keep theirs, so their change
    since the base is still counted, once, on the next print."""
    base = {**flat(), "f": 4.0, "g": 4.0}
    turned = {"a": 4.4, "b": 4.0, "c": 4.0, "d": 4.0, "x": 3.0, "y": 5.0, "z": 6.0}
    moved = {**turned, "x": 3.3}
    prints, _ = run(
        ("2026-11-01", panel(base)),
        ("2026-11-02", panel(turned)),
        ("2026-11-03", panel(moved)),
    )
    gap = prints[1]
    assert gap.value_usd is None and gap.flags == "insufficient_matches"
    assert row(gap, "x").exclusion_reason == "entered"
    resumed = prints[2]
    assert resumed.flags == "" and resumed.n_sources == 7
    assert row(resumed, "a").ref_date == "2026-11-01"
    assert row(resumed, "x").ref_date == "2026-11-02"
    assert resumed.value_usd == round(100.0 * geo(4.4 / 4.0, 1, 1, 1, 3.3 / 3.0, 1, 1), 6)


def test_a_level_older_than_thirty_days_gaps_until_a_new_base() -> None:
    """With references now set on gapped sessions, a long run of gaps could otherwise end
    in a print that carries a month-old level across a stretch nothing measured."""
    days = [("2026-11-01", panel(flat()))]
    days += [(f"2026-11-{d:02d}", panel({"a": 4.0, "b": 4.0})) for d in range(2, 31)]
    days += [("2026-12-02", panel(flat(a=4.4)))]
    prints, state = run(*days)
    assert prints[-1].value_usd is None and prints[-1].flags == "level_stale"
    assert state.level_date == "2026-11-01"


def _absent_from_2_to_30_november() -> list[tuple[str, tuple[chain.SellerQuote, ...]]]:
    """f is a constituent on 1 November only; the index prints daily without it."""
    days = [("2026-11-01", panel({**flat(), "f": 3.0}))]
    return days + [(f"2026-11-{d:02d}", panel(flat())) for d in range(2, 31)]


def test_a_reference_older_than_thirty_days_is_not_used() -> None:
    prints, _ = run(*_absent_from_2_to_30_november(),
                    ("2026-12-02", panel({**flat(), "f": 9.0})))  # 31 days
    f = row(prints[-1], "f")
    assert f.exclusion_reason == "reference_stale" and f.relative is None
    assert f.ref_date == "2026-11-01" and f.ref_price_native is None
    assert prints[-1].value_usd == 100.0


def test_a_reference_exactly_thirty_days_old_is_used() -> None:
    prints, _ = run(*_absent_from_2_to_30_november(),
                    ("2026-12-01", panel({**flat(), "f": 3.3})))  # 30 days
    f = row(prints[-1], "f")
    assert f.included and f.relative == pytest.approx(1.1, abs=1e-15)
    assert f.ref_date == "2026-11-01"


def test_a_stale_seller_re_enters_and_is_matched_from_then_on() -> None:
    prints, _ = run(*_absent_from_2_to_30_november(),
                    ("2026-12-02", panel({**flat(), "f": 9.0})),
                    ("2026-12-03", panel({**flat(), "f": 9.9})))
    assert row(prints[-2], "f").exclusion_reason == "reference_stale"
    assert row(prints[-1], "f").included
    assert row(prints[-1], "f").ref_date == "2026-12-02"


# --- products --------------------------------------------------------------------------


def test_a_new_sku_below_the_others_leaves_scaleways_relative_at_one() -> None:
    # Scaleway on 6 November 2026: an 8-GPU instance at EUR 3.16635 appears beside the
    # 2- and 4-GPU ones (3.3099, 3.19275), whose prices do not change. A seller-level
    # median moves from 3.19275 to 3.16635 (-0.83%); by product, nothing moved.
    before = (offer("scaleway", 3.3099, 2, "EUR"), offer("scaleway", 3.19275, 4, "EUR"))
    after = (*before, offer("scaleway", 3.16635, 8, "EUR"))
    prints, state = run(("2026-11-05", panel(flat(), before)),
                        ("2026-11-06", panel(flat(), after)))
    sc = row(prints[1], "scaleway")
    assert sc.included and sc.relative == 1.0 and "single_price" not in sc.flags
    assert sc.products == "2:3.309900/3.309900;4:3.192750/3.192750;8:3.166350"
    # The lower median of the matched products, today and on the reference session.
    assert sc.price_native == 3.19275 and sc.ref_price_native == 3.19275
    assert prints[1].value_usd == 100.0
    assert state.references["scaleway"].price_of(8) == 3.16635  # matched from tomorrow


def test_a_sellers_relative_is_the_geometric_mean_over_its_products() -> None:
    # Lambda on 16 November 2026: 2x/4x/8x from 4.19/4.09/3.99 to 4.79/4.69/4.59.
    before = (offer("lambdalabs", 4.19, 2), offer("lambdalabs", 4.09, 4),
              offer("lambdalabs", 3.99, 8))
    after = (offer("lambdalabs", 4.79, 2), offer("lambdalabs", 4.69, 4),
             offer("lambdalabs", 4.59, 8))
    prints, _ = run(("2026-11-15", panel(flat(), before)),
                    ("2026-11-16", panel(flat(), after)))
    la = row(prints[1], "lambdalabs")
    assert la.relative == pytest.approx(geo(4.79 / 4.19, 4.69 / 4.09, 4.59 / 3.99), abs=1e-15)
    assert la.weight == pytest.approx(100 / 6, abs=1e-6)  # one vote, not three
    assert prints[1].value_usd == round(100.0 * geo(la.relative, 1, 1, 1, 1, 1), 6)


def test_several_offers_of_one_size_price_it_at_their_lower_median() -> None:
    q = quotes(offer("verda", 3.40, 8), offer("verda", 3.30, 8), offer("verda", 3.50, 8),
               offer("verda", 3.20, 8))
    assert q[0].products == (chain.Product(8, 3.30, 3.30),)


def test_a_one_price_seller_is_matched_across_node_sizes() -> None:
    # RunPod lists the largest node in stock and one per-GPU price. On 8 October 2026 the
    # 8-GPU node was in stock at $3.49; on 9 October only the 2-GPU node, at $3.99. Matched
    # by size alone the move would never enter the index.
    prints, _ = run(
        ("2026-10-08", panel(flat(), (offer("runpod", 3.49, 8, tier="executable"),))),
        ("2026-10-09", panel(flat(), (offer("runpod", 3.99, 2, tier="executable"),))),
    )
    rp = row(prints[1], "runpod")
    assert rp.included and "single_price" in rp.flags
    assert rp.relative == pytest.approx(3.99 / 3.49, abs=1e-15)
    assert rp.price_native == 3.99 and rp.ref_price_native == 3.49
    assert prints[1].n_executable == 1


def test_a_seller_whose_sizes_differ_in_price_does_not_take_the_one_price_path() -> None:
    prints, _ = run(
        ("2026-10-08", panel(flat(), (offer("s", 4.19, 2), offer("s", 3.99, 8)))),
        ("2026-10-09", panel(flat(), (offer("s", 4.09, 4),))),
    )
    s = row(prints[1], "s")
    assert s.exclusion_reason == "no_matched_product" and not s.included
    assert prints[1].value_usd == 100.0


def test_a_size_missing_from_the_reference_session_is_new_so_a_move_counts_once() -> None:
    # Two sizes at different prices. The 8-GPU node is out of stock on the 2nd while both
    # sizes rise 10%; it returns on the 3rd. Against the seller's reference session (the
    # 2nd) the 8-GPU node is new, so the 10% enters once, through the 2-GPU node.
    prints, _ = run(
        ("2026-10-01", panel(flat(), (offer("s", 4.00, 2), offer("s", 3.80, 8)))),
        ("2026-10-02", panel(flat(), (offer("s", 4.40, 2),))),
        ("2026-10-03", panel(flat(), (offer("s", 4.40, 2), offer("s", 4.18, 8)))),
    )
    assert row(prints[1], "s").relative == pytest.approx(1.1, abs=1e-15)
    third = row(prints[2], "s")
    assert third.relative == 1.0 and third.products == "2:4.400000/4.400000;8:4.180000"
    assert prints[2].value_usd == prints[1].value_usd


def test_products_text_round_trips_into_a_reference() -> None:
    q = quotes(offer("s", 3.3099, 2), offer("s", 1.0, None), offer("s", 3.19275, 4))[0]
    ref = chain.Reference("2026-01-01", "USD", ((2, 3.0), (None, 1.0)))
    text = chain.products_text(q.products, ref)
    assert text == "2:3.309900/3.000000;4:3.192750;-:1.000000/1.000000"
    assert chain.parse_products(text) == ((2, 3.3099), (4, 3.19275), (None, 1.0))


# --- currency, offer books, the gate, flags --------------------------------------------


def test_a_eur_seller_does_not_move_with_eur_usd() -> None:
    # The rates of 22 September and 4 December 2026 on consecutive sessions: the euro
    # 5.8% weaker, Seeweb's EUR 1.89 unchanged.
    day1 = (offer("seeweb", 1.89, 8, "EUR", fx=1.149),)
    day2 = (offer("seeweb", 1.89, 8, "EUR", fx=1.0827),)
    prints, _ = run(("2026-09-22", panel(flat(), day1)), ("2026-09-23", panel(flat(), day2)))
    sw = row(prints[1], "seeweb")
    assert sw.currency == "EUR" and sw.relative == 1.0 and sw.price_native == 1.89
    assert sw.price_usd == round(1.89 * 1.0827, 6)  # its USD price moved
    assert prints[1].value_usd == 100.0


def test_a_change_of_quote_currency_matches_nothing() -> None:
    prints, _ = run(("2026-10-01", panel(flat(), (offer("s", 3.0, 8, "EUR"),))),
                    ("2026-10-02", panel(flat(), (offer("s", 3.5, 8, "USD"),))))
    assert row(prints[1], "s").exclusion_reason == "no_matched_product"


def test_a_seller_quoting_two_currencies_is_not_priced() -> None:
    prints, state = run(("2026-10-01", panel(flat(), (offer("s", 3.0, 8, "EUR"),
                                                      offer("s", 3.5, 4, "USD")))))
    s = row(prints[0], "s")
    assert s.exclusion_reason == "mixed_currency" and s.price_native is None
    assert "s" not in state.references


def test_an_offer_book_is_never_a_constituent_but_runpod_is() -> None:
    vast = (offer("vast.ai", 2.27, 2, tier="executable"),)
    vast2 = (offer("vast.ai", 3.97, 2, tier="executable"),)
    rp = (offer("runpod", 3.49, 2, tier="executable"),)
    prints, state = run(("2026-11-01", panel(flat(), vast + rp)),
                        ("2026-11-02", panel(flat(), vast2 + rp)))
    v = row(prints[1], "vast.ai")
    assert v.exclusion_reason == "offer_book" and not v.included and v.relative is None
    assert "vast.ai" not in state.references
    assert row(prints[1], "runpod").included
    assert prints[1].value_usd == 100.0  # vast.ai's +75% is a different machine, not a move


def test_five_matched_sellers_print_and_four_do_not() -> None:
    prints, _ = run(("2026-11-01", panel(flat())), ("2026-11-02", panel(flat())))
    assert prints[1].value_usd == 100.0 and prints[1].n_sources == 5
    four = {p: 4.0 for p in STABLE[:4]}
    prints, _ = run(("2026-11-01", panel(flat())), ("2026-11-02", panel(four, (
        offer("new", 4.0),))))
    assert prints[1].value_usd is None and prints[1].flags == "insufficient_matches"
    assert prints[1].n_sources == 4


def test_a_relative_beyond_the_jump_threshold_is_flagged_not_excluded() -> None:
    prints, _ = run(("2026-11-01", panel(flat())), ("2026-11-02", panel(flat(a=5.3))))
    a = row(prints[1], "a")
    assert a.included and a.flags == "jump"
    assert prints[1].value_usd == round(100.0 * geo(5.3 / 4.0, 1, 1, 1, 1), 6)


# --- the state ---------------------------------------------------------------------------


def test_advance_reads_references_back_from_the_audit_rows_exactly() -> None:
    # The stored row is the state: rebuilding references from `products` gives exactly
    # the floats the replay carried, so a print chained from the record and one chained
    # in memory cannot differ.
    before = (offer("scaleway", 3.3099, 2, "EUR"), offer("scaleway", 3.19275, 4, "EUR"))
    prints, state = run(("2026-11-05", panel(flat(a=4.123456789), before)))
    rebuilt = chain.advance(chain.ChainState(), prints[0])
    assert rebuilt == state
    assert state.references["a"].prices == ((8, 4.123457),)


def test_replay_is_compute_link_folded_with_advance() -> None:
    days = [("2026-11-01", panel(flat())), ("2026-11-02", panel(flat(a=4.4))),
            ("2026-11-03", panel({"a": 4.4}), True), ("2026-11-04", panel(flat(b=3.9)))]
    prints, state = run(*days)
    manual = chain.ChainState()
    for (d, q, *_), p in zip(days, prints, strict=True):
        assert chain.compute_link(d, q, manual, CFG, JUMP, FX) == p
        manual = chain.advance(manual, p)
    assert manual == state
