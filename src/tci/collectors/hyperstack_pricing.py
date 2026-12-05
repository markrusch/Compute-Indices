# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mark Rusch
"""Hyperstack's GPU price list, read by TCI's own parser since December 2026.

WHY THIS EXISTS. Between the 05:13 and 06:21 UTC intraday reads on 2 December 2026
Hyperstack restyled www.hyperstack.cloud/gpu-pricing, and the vendored Computable recipe
(tci/vendor/computable/sources/hyperstack.py) has raised on every read since: "on-demand
table header anchor ... missing". Upstream (getcomputable/gpu-index, main at 528b639,
24 September 2026, checked 4 December) has not changed its recipe. This module reads the
restyled page and returns the same Computable-shaped rows, field for field; the stock
feed and its parser are the vendored ones, imported unchanged.

WHAT CHANGED, none of it a price. On 4 December every figure on the page equalled the
1 December rows: H100 SXM $3.84 on demand, $2.72 reservation floor, H100 PCIe $2.00
spot, and so on for all 30 rows the page carries.

- Each table heading gained a one-line subtitle ("Only pay for what you use. Billed per
  minute.", and two others) between the heading and its column header. The vendored
  anchor was heading and column header as one string, so the subtitle broke it. Here the
  heading and the column header are separate anchors, each required exactly once and in
  page order; the subtitle is not part of either, so its wording can change freely, but
  a column added, dropped or renamed still raises.
- "GPU Model" is now printed "GPU MODEL". Column headers are compared case-blind.
- The spot table's columns were "GPU Model | Spot VM" and are now "GPU MODEL | Pricing
  Per Hour". The heading above it still says "Spot VM Pricing", which is what makes the
  tier spot.
- The on-demand table is now rendered twice in the HTML: the desktop rows, then a
  mobile card list headed "GPU Model | Pricing Per Hour" carrying the same rows with
  the price before the specs. Reading both would double every on-demand price; reading
  one blind would miss a page where they disagree. The desktop rows are read, the
  mobile cards are read separately, and the two must agree row for row on label, price
  and every spec, or the day fails.
"""

from __future__ import annotations

import re
from typing import Any

from tci.vendor.computable.http import fetch
from tci.vendor.computable.observation import DEFAULT_TIMEOUT, observation, result
from tci.vendor.computable.sources.hyperstack import STOCK_URL, parse_gpu_stock

SOURCE_ID = "hyperstack"

URL = "https://www.hyperstack.cloud/gpu-pricing"
# One global price list; same label the vendored recipe records.
REGION = "EU-heavy"

_TAGS_RE = re.compile(r"<[^>]+>")
_GAPS_RE = re.compile(r"(?:\||\s|&nbsp;|\xa0)+")

# (what, section heading, column header). Headings are exact; column headers are matched
# case-blind and must sit inside their own section.
_SECTIONS = (
    ("on-demand", "On-Demand|GPU|Pricing",
     "GPU|Model|VRAM|(GB)|Max|pCPUs|per|GPU|Max|RAM|(GB)|per|GPU|Pricing|Per|Hour"),
    ("reserved", "Reservation|Pricing", "GPU|Model|Starting|from|Reserve"),
    ("spot", "Spot|VM|Pricing", "GPU|Model|Pricing|Per|Hour"),
)
# End fence of the spot slice.
_CPU_HEADING = "On-Demand|CPU|Pricing"
# The mobile card list inside the on-demand section (case as printed, 4 December).
_OD_MOBILE_HEADER = "GPU|Model|Pricing|Per|Hour"

_LABEL = r"((?:(?!NVIDIA\|)[A-Za-z0-9-]+\|){1,6}?)"
_PRICE = r"\$([\d,]+(?:\.\d+)?)"
_PRICE_RE = re.compile(_PRICE)
_OD_ROW_RE = re.compile(r"NVIDIA\|" + _LABEL + r"([\d.]+)\|([\d.]+)\|([\d.]+)\|" + _PRICE)
_OD_CARD_RE = re.compile(
    r"NVIDIA\|" + _LABEL + _PRICE + r"\|VRAM\|\(GB\)\|([\d.]+)\|Max\|pCPUs\|per\|GPU\|"
    r"([\d.]+)\|Max\|RAM\|\(GB\)\|per\|GPU\|([\d.]+)"
)
_RESERVED_ROW_RE = re.compile(r"NVIDIA\|" + _LABEL + _PRICE + r"\|Reserve")
_SPOT_ROW_RE = re.compile(r"NVIDIA\|" + _LABEL + _PRICE)

_B300_BANNER = "NVIDIA|B300s|are|coming"


def pipe_text(html: str) -> str:
    return _GAPS_RE.sub("|", _TAGS_RE.sub("|", html))


def _once(txt: str, needle: str, what: str, *, fold: bool = False) -> int:
    hay, pin = (txt.lower(), needle.lower()) if fold else (txt, needle)
    first = hay.find(pin)
    if first < 0:
        raise RuntimeError(f"hyperstack: {what} {needle!r} missing -- page reshaped; "
                           "refusing to guess section bounds")
    if hay.find(pin, first + 1) >= 0:
        raise RuntimeError(f"hyperstack: {what} {needle!r} appears more than once -- a "
                           "second render would double-print rows; refusing to pick one")
    return first


def _number(text: str) -> Any:
    value = float(text)
    return int(value) if value.is_integer() else value


def _slices(txt: str) -> dict[str, str]:
    """Each tier's rows, between its column header and the next section's heading."""
    heads = [_once(txt, heading, f"{tier} heading") for tier, heading, _c in _SECTIONS]
    heads.append(_once(txt, _CPU_HEADING, "CPU heading"))
    if heads != sorted(heads):
        raise RuntimeError("hyperstack: price sections out of page order -- refusing to "
                           "guess which table carries which tier")
    out = {}
    for i, (tier, _heading, columns) in enumerate(_SECTIONS):
        section = txt[heads[i]:heads[i + 1]]
        at = _once(section, columns, f"{tier} column header", fold=True)
        out[tier] = section[at + len(columns):]
    return out


def _tally(tier: str, section: str, matches: list[re.Match[str]], errors: list[str]) -> None:
    row_starts = section.count("NVIDIA|")
    price_cells = len(_PRICE_RE.findall(section))
    if not matches:
        raise RuntimeError(f"hyperstack: {tier} table present but zero readable rows "
                           f"({row_starts} row starts) -- table reshaped or listings pulled")
    if len(matches) < row_starts:
        errors.append(f"{tier} table: {row_starts - len(matches)} of {row_starts} rows had "
                      "no readable price cell -- skipped, not guessed")
    if price_cells > len(matches):
        errors.append(f"{tier} table: {price_cells - len(matches)} of {price_cells} price "
                      "cells matched no NVIDIA row -- skipped, not guessed")


def _label(m: re.Match[str]) -> str:
    return "NVIDIA " + m.group(1).strip("|").replace("|", " ")


def parse_hyperstack(html: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Pure parse: (observations, partial_errors) from the page body."""
    txt = pipe_text(html)
    slices = _slices(txt)
    banner = _B300_BANNER in txt
    rows: list[dict[str, Any]] = []
    errors: list[str] = []

    # On-demand: desktop rows, checked against the mobile cards.
    od = slices["on-demand"]
    split = _once(od, _OD_MOBILE_HEADER, "on-demand mobile card header")
    desktop, mobile = od[:split], od[split + len(_OD_MOBILE_HEADER):]
    od_rows = list(_OD_ROW_RE.finditer(desktop))
    _tally("on-demand", desktop, od_rows, errors)
    cards = list(_OD_CARD_RE.finditer(mobile))
    seen = [(_label(m), m.group(5), m.group(2), m.group(3), m.group(4)) for m in od_rows]
    carded = [(_label(m), m.group(2), m.group(3), m.group(4), m.group(5)) for m in cards]
    if seen != carded or mobile.count("NVIDIA|") != len(cards):
        raise RuntimeError(
            "hyperstack: the on-demand table's desktop rows and mobile cards disagree "
            f"({len(seen)} rows, {len(carded)} cards) -- refusing to pick one"
        )
    for m in od_rows:
        label, price_str = _label(m), m.group(5)
        vram, pcpus, ram = _number(m.group(2)), _number(m.group(3)), _number(m.group(4))
        notes = f"{vram:g}GB VRAM, max {pcpus:g} pCPU / {ram:g}GB RAM per GPU"
        if banner and "B300" in label:
            notes += " (page banner still says B300s are coming - possibly forward-listed)"
        obs = observation(
            sku_identifier=label, price_per_gpu_hr=float(price_str.replace(",", "")),
            raw_value=f"${price_str}", tier="on-demand", region=REGION, notes=notes,
            extra={"table": "on_demand_gpu_pricing", "vram_gb": vram,
                   "max_pcpus_per_gpu": pcpus, "max_ram_gb_per_gpu": ram},
        )
        obs["memory_gb_label"] = vram
        rows.append(obs)

    reserved = list(_RESERVED_ROW_RE.finditer(slices["reserved"]))
    _tally("reserved", slices["reserved"], reserved, errors)
    for m in reserved:
        price_str = m.group(2)
        rows.append(observation(
            sku_identifier=_label(m), price_per_gpu_hr=float(price_str.replace(",", "")),
            raw_value=f"${price_str}", tier="reserved", region=REGION,
            notes="reservation 'Starting from' rate -- a floor, not a fixed print",
            extra={"table": "reservation_pricing", "pricing_basis": "starting_from"},
        ))

    spot = list(_SPOT_ROW_RE.finditer(slices["spot"]))
    _tally("spot", slices["spot"], spot, errors)
    for m in spot:
        price_str = m.group(2)
        rows.append(observation(
            sku_identifier=_label(m), price_per_gpu_hr=float(price_str.replace(",", "")),
            raw_value=f"${price_str}", tier="spot", region=REGION, notes="Spot VM rate",
            extra={"table": "spot_vm_pricing"},
        ))
    return rows, errors


def collect(timeout: float = DEFAULT_TIMEOUT, options: dict[str, Any] | None = None
            ) -> dict[str, Any]:
    html = fetch(URL, timeout=timeout)
    observations, partial_errors = parse_hyperstack(html)
    # The stock side channel stays fail-open, as in the vendored recipe: a dead or
    # reshaped feed costs the placed rows, never the prices.
    book_stats: dict[str, Any] | None = None
    try:
        book_stats = {"gpu_stock": parse_gpu_stock(fetch(STOCK_URL, timeout=timeout))}
    except Exception as exc:  # noqa: BLE001 — any stock failure is a partial error
        partial_errors.append(f"gpu-stock worker unreachable/reshaped -- price print "
                              f"unaffected: {exc}")
    return result(SOURCE_ID, method="html-regex", url=URL, observations=observations,
                  partial_errors=partial_errors or None, book_stats=book_stats)
