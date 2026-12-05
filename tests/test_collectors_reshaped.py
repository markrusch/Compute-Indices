# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mark Rusch
"""Four sources whose pages changed shape and stopped reporting, read again in December
2026: Together (10 November), CoreWeave (30 November), Hyperstack (2 December) and Crusoe
(22 October). Each fixture is the live page captured on 4 December 2026. No network."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tci.collectors import base
from tci.collectors.computable_sources import computable_collectors
from tci.collectors.coreweave_pricing import parse_coreweave
from tci.collectors.crusoe_pricing import parse_crusoe_pricing
from tci.collectors.hyperstack_pricing import parse_hyperstack
from tci.collectors.together import TogetherCollector, parse, parse_column

FIX = Path(__file__).parent / "fixtures"
TOGETHER_SEP = FIX / "together" / "pricing-2026-09-27.html"
TOGETHER_DEC = FIX / "together" / "pricing-2026-12-04.html"
COREWEAVE_DEC = FIX / "computable" / "coreweave" / "pricing-2026-12-04.html"
COREWEAVE_SEP = FIX / "computable" / "coreweave" / "pricing.html"
HYPERSTACK_DEC = FIX / "computable" / "hyperstack" / "gpu-pricing-2026-12-04.html"
HYPERSTACK_STOCK_DEC = FIX / "computable" / "hyperstack" / "gpu-stock-2026-12-04.json"
HYPERSTACK_AUG = FIX / "computable" / "hyperstack" / "gpu-pricing.html"
CRUSOE_DEC = FIX / "computable" / "crusoe" / "pricing-2026-12-04.html"
CRUSOE_AUG = FIX / "computable" / "crusoe" / "pricing.html"

TOGETHER_HEADING = "On-demand hourly rates and reserved capacity"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _nth_replace(text: str, old: str, new: str, n: int) -> str:
    """Replace only the n-th (1-based) occurrence of `old`."""
    at = -1
    for _ in range(n):
        at = text.index(old, at + 1)
    return text[:at] + new + text[at + len(old):]


# ------------------------------------------------------------------------ together


def test_together_reads_the_table_redrawn_on_10_november_2026() -> None:
    """Every session from 11 November to 4 December failed: each priced cell gained a
    capacity badge ("Checking…") beside the price, so no cell's text was a bare figure.
    H100 on-demand was $3.99 before the redraw and is $3.99 after it."""
    page = _read(TOGETHER_DEC)
    on_demand = {v: p for _l, v, p in parse(page)}
    assert on_demand == {"H100_SXM": 3.99, "H200_SXM": 5.99, "B200_SXM": 9.29,
                         "B300_SXM": 11.49}
    header, preemptible = parse_column(page, ("preemptible", "preemptible compute"))
    assert header == "Preemptible"  # "Preemptible Compute" until 10 November
    assert {v: p for _l, v, p in preemptible} == {"H100_SXM": 2.0, "H200_SXM": 3.0,
                                                   "B200_SXM": 4.65, "B300_SXM": 5.75}
    assert {v: p for _l, v, p in parse(_read(TOGETHER_SEP))}["H100_SXM"] == 3.99


def test_together_rows_keep_their_shape_across_the_redraw() -> None:
    old = TogetherCollector().observations(_read(TOGETHER_SEP))
    new = TogetherCollector().observations(_read(TOGETHER_DEC))
    shape = lambda o: (o.source, o.provider, o.gpu_count, o.country, o.region, o.term,  # noqa: E731
                       tuple(sorted(json.loads(o.raw_json))))
    assert {shape(o) for o in old} == {shape(o) for o in new}
    assert {(o.gpu_model, o.tier) for o in old} == {(o.gpu_model, o.tier) for o in new}
    columns = {json.loads(o.raw_json)["column"] for o in new}
    assert columns == {"ON-Demand", "Preemptible"}  # as printed that day


def test_together_never_reads_the_capacity_badge() -> None:
    page = _read(TOGETHER_DEC).replace("Checking…", "Available")
    assert {v: p for _l, v, p in parse(page)}["H100_SXM"] == 3.99


def test_together_refuses_a_cell_carrying_a_second_figure() -> None:
    """A struck-through list price beside a promotional one is the case this guards: the
    collector must not choose between them."""
    page = _read(TOGETHER_DEC)
    head, tail = page.split(TOGETHER_HEADING, 1)
    tail = tail.replace('class="body-s">Checking…</p>', 'class="body-s">was $4.49</p>', 2)
    with pytest.raises(RuntimeError, match="more than one figure"):
        parse(head + TOGETHER_HEADING + tail)


def test_together_refuses_a_price_with_a_qualifier() -> None:
    page = _read(TOGETHER_DEC)
    head, tail = page.split(TOGETHER_HEADING, 1)
    tail = tail.replace(">$3.99</p>", ">from $3.99</p>", 1)
    with pytest.raises(RuntimeError, match="not a bare"):
        parse(head + TOGETHER_HEADING + tail)


# ----------------------------------------------------------------------- coreweave


def test_coreweave_reads_the_page_redesigned_on_30_november_2026() -> None:
    rows, errors = parse_coreweave(_read(COREWEAVE_DEC))
    h100 = {r["tier"]: r for r in rows if r["sku_identifier"] == "NVIDIA HGX H100"}
    assert set(h100) == {"on-demand", "spot"}
    assert (h100["on-demand"]["raw_value"], h100["on-demand"]["gpu_count_basis"],
            h100["on-demand"]["price_native_per_gpu_hr"]) == ("$64.56", 8, 8.07)
    assert (h100["spot"]["raw_value"], h100["spot"]["price_native_per_gpu_hr"]) == (
        "$22.24", 2.78)
    assert {r["region"] for r in rows} == {"unspecified"}  # the page names none
    assert len(rows) == 20
    assert all("GB300" in e for e in errors)  # contact-sales row, counted not priced


def test_coreweave_refuses_the_two_region_page_it_replaced() -> None:
    with pytest.raises(RuntimeError, match="appears 0x"):
        parse_coreweave(_read(COREWEAVE_SEP))


def test_coreweave_refuses_a_region_split_coming_back() -> None:
    page = _read(COREWEAVE_DEC)
    first_row = '<div role="listitem" class="table-row-v2 w-dyn-item'
    page = page.replace(first_row, "<h5>REGION: EUROPE</h5>" + first_row, 1)
    with pytest.raises(RuntimeError, match="split by region"):
        parse_coreweave(page)


def test_coreweave_section_is_found_by_its_heading_tag_not_its_text() -> None:
    """The schema.org block still says "On-demand GPU instances", which contains the new
    heading's text; only the h2 tag counts, and a second real one is refused."""
    page = _read(COREWEAVE_DEC)
    assert page.count("GPU instances") > 1
    heading = '<h2 data-heading-class="">GPU instances</h2>'
    assert page.count(heading) == 1
    with pytest.raises(RuntimeError, match="appears 2x"):
        parse_coreweave(page.replace(heading, heading * 2, 1))


def test_coreweave_skips_a_row_carrying_a_price_span_it_cannot_attribute() -> None:
    page = _read(COREWEAVE_DEC)
    anchor = '<span class="spot-price">Spot Price: <span class="item-value">$22.24</span>'
    extra = ('<span class="reserved-price">Reserved Price: <span class="item-value">'
             '$30.00</span> / Hour</span>')
    rows, errors = parse_coreweave(page.replace(anchor, extra + anchor, 1))
    assert "NVIDIA HGX H100" not in {r["sku_identifier"] for r in rows}
    assert any("NVIDIA HGX H100" in e and "unattributable" in e for e in errors)


# ---------------------------------------------------------------------- hyperstack


def test_hyperstack_reads_the_page_restyled_on_2_december_2026() -> None:
    """Pure restyle: every figure equals the 1 December rows."""
    rows, errors = parse_hyperstack(_read(HYPERSTACK_DEC))
    assert errors == []
    got = {(r["tier"], r["sku_identifier"]): r["price_native_per_gpu_hr"] for r in rows}
    assert len(got) == 30
    assert got[("on-demand", "NVIDIA H100 SXM")] == 3.84
    assert got[("reserved", "NVIDIA H100 SXM")] == 2.72
    assert got[("spot", "NVIDIA H100 PCIe")] == 2.0
    assert sum(1 for t, _l in got if t == "on-demand") == 13  # not 26: one render read


def test_hyperstack_desktop_rows_and_mobile_cards_must_agree() -> None:
    page = _nth_replace(_read(HYPERSTACK_DEC), "<p>$3.84</p>", "<p>$3.94</p>", 2)
    with pytest.raises(RuntimeError, match="disagree"):
        parse_hyperstack(page)


def test_hyperstack_subtitle_wording_is_free_but_a_renamed_column_raises() -> None:
    page = _read(HYPERSTACK_DEC)
    reworded = page.replace("Only pay for what you use.", "Pay as you go.", 1)
    assert parse_hyperstack(reworded)[0] == parse_hyperstack(page)[0]
    with pytest.raises(RuntimeError, match="column header"):
        parse_hyperstack(page.replace("Max pCPUs", "Max vCPUs"))


def test_hyperstack_august_page_is_refused_not_misread() -> None:
    with pytest.raises(RuntimeError):
        parse_hyperstack(_read(HYPERSTACK_AUG))


# -------------------------------------------------------------------------- crusoe


def test_crusoe_reads_the_table_rebuilt_on_22_october_2026() -> None:
    rows, errors = parse_crusoe_pricing(_read(CRUSOE_DEC))
    got = {r["sku_identifier"]: r["price_native_per_gpu_hr"] for r in rows}
    assert got == {"NVIDIA B300 288GB HGX": 9.9, "NVIDIA B200 180GB HGX": 8.5,
                   "NVIDIA H200 141GB HGX": 5.4, "NVIDIA H100 80GB HGX": 4.5,
                   "NVIDIA A100 80GB SXM": 2.3, "NVIDIA A100 80GB PCIe": 2.0,
                   "NVIDIA L40S 48GB": 1.5, "AMD MI300X 192GB": 3.45}
    assert {r["tier"] for r in rows} == {"on-demand"}  # "Current spot" is gone
    assert len(errors) == 4  # Vera Rubin, GB300, GB200, MI355X: contact sales


def test_crusoe_refuses_lists_whose_ids_do_not_line_up() -> None:
    """GB300's price cell is made to carry B300's CMS id: the pairing is wrong somewhere
    and no price may be read from it."""
    page = _nth_replace(_read(CRUSOE_DEC), "6ad929cdee23991ac12afc75",
                        "6ad929cdee23991ac12afc77", 2)
    with pytest.raises(RuntimeError, match="misaligned"):
        parse_crusoe_pricing(page)


def test_crusoe_refuses_a_pairing_it_cannot_check() -> None:
    page = _read(CRUSOE_DEC)
    head, rest = page.split('<div role="listitem" class="gpu-row w-dyn-item">', 1)
    rest = rest.replace("data-wf-cms-context=", "data-x=")
    with pytest.raises(RuntimeError, match="cannot be checked"):
        parse_crusoe_pricing(head + '<div role="listitem" class="gpu-row w-dyn-item">' + rest)


def test_crusoe_refuses_lists_of_different_lengths() -> None:
    page = _read(CRUSOE_DEC)
    cell = '<div role="listitem" class="gpu-row w-dyn-item">'
    at = page.rindex(cell)
    end = page.index("</div></div>", at) + len("</div></div>")
    with pytest.raises(RuntimeError, match="no longer line up"):
        parse_crusoe_pricing(page[:at] + page[end:])


def test_crusoe_october_page_is_refused_not_misread() -> None:
    with pytest.raises(RuntimeError, match="found 0x"):
        parse_crusoe_pricing(_read(CRUSOE_AUG))


# ------------------------------------------------------------- through the adapter


def _collect(name: str, monkeypatch: pytest.MonkeyPatch, pages: dict[str, Path]) -> list:
    src = next(c for c in computable_collectors() if c.name == name)

    def fake(url: str, *a: object, **k: object) -> str:
        for key, path in pages.items():
            if key in url:
                return _read(path)
        raise AssertionError(url)

    monkeypatch.setattr(src.module, "fetch", fake)
    return src.collect(base.make_session())


def test_the_three_sources_are_read_by_tci_recipes_under_their_own_ids() -> None:
    """The panel admits rows by source id, so the ids stay; only the recipe changes."""
    by_name = {c.name: c for c in computable_collectors()}
    for name in ("coreweave", "hyperstack", "crusoe"):
        assert by_name[name].recipe == f"tci/{name}"
        assert by_name[name].module.__name__ == f"tci.collectors.{name}_pricing"
    assert by_name["ovh"].recipe == "computable/ovh"


def test_coreweave_h100_reaches_the_us_block_at_the_page_price(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = _collect("coreweave", monkeypatch, {"coreweave.com": COREWEAVE_DEC})
    h100 = sorted((o.tier, o.term, o.gpu_count, o.country, round(o.price_usd_per_gpu_hr, 4))
                  for o in rows if o.gpu_model == "H100_SXM")
    assert h100 == [("list", "on_demand", 8, "US", 8.07), ("spot", "on_demand", 8, "US", 2.78)]
    raw = json.loads(next(o for o in rows if o.gpu_model == "H100_SXM").raw_json)
    assert raw["recipe"] == "tci/coreweave" and raw["region_as_published"] == "unspecified"
    # Spain, for what CoreWeave offers there; CoreWeave's panel entry reads none of it.
    assert {o.gpu_model for o in rows if o.country == "ES"} == {
        "H200_SXM", "B200_SXM", "RTX_PRO_6000"}


def test_hyperstack_places_todays_stock(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = _collect("hyperstack", monkeypatch, {"gpu-pricing": HYPERSTACK_DEC,
                                                "gpu-stock": HYPERSTACK_STOCK_DEC})
    placed = sorted((o.gpu_model, o.country, o.gpu_count) for o in rows if o.country)
    assert placed == [("B300_SXM", "CA", 8)]  # 4 December: nothing else deployable on demand
    assert len(rows) == 31


def test_crusoe_rows_stay_unplaced(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = _collect("crusoe", monkeypatch, {"crusoe.ai": CRUSOE_DEC})
    assert rows and all(o.country is None for o in rows)
    h100 = [o for o in rows if o.gpu_model == "H100_SXM"]
    assert [(o.tier, o.price_usd_per_gpu_hr) for o in h100] == [("list", 4.5)]
