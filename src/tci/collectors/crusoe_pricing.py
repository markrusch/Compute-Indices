# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mark Rusch
"""Crusoe Cloud's GPU instance prices, read by TCI's own parser since December 2026.

WHY THIS EXISTS. Between the 17:12 and 23:13 UTC intraday reads on 22 October 2026
Crusoe rebuilt the GPU table on www.crusoe.ai/cloud/pricing, and the vendored Computable
recipe (tci/vendor/computable/sources/crusoe.py) has raised on every read since, first
"zero GPU rows in the GPU-instances section", later "identity pin ... found 0x".
Upstream (getcomputable/gpu-index, main at 528b639, 24 September 2026, checked
4 December) has not changed its recipe. Crusoe is a shadow source: no panel admits it.

WHAT THE PAGE IS NOW. One row per GPU used to hold its heading, its tags and two price
cells (On-demand, Current spot). Now the table is two separate Webflow lists side by
side: a list of GPU headings and a list of price cells, which the page lines up by
position and nothing else. "Current spot" is gone; only "On-demand" is left.

Pairing by position is the one thing the old recipe was built never to do, so it is
checked rather than trusted. Both lists are rendered from the same CMS collection.
Every heading carries its CMS item id; every "Contact sales" price cell carries the id
of the item it was rendered from (the link inside it does), and priced cells carry
none. A pairing is accepted only if the lists are the same length, the headings are in
their own sort order, at least two price cells carry an id, and every id a price cell
carries equals the heading's id at the same position. On 4 December four cells carried
one (Vera Rubin, GB300, GB200, MI355X, positions 1, 2, 4 and 11 of 12), all matched,
and the eight priced rows in between read B300 $9.90, B200 $8.50, H200 $5.40, H100
$4.50, A100 SXM $2.30, A100 PCIe $2.00, L40S $1.50 and MI300X $3.45 per GPU-hour. Five
of those equal the 22 October rows exactly; H100 was $3.90 and H200 $4.29 then, and B200
was not priced. The pairing was also checked by eye in a browser the same day: each
price sits level with its heading.

Cell honesty is the vendored recipe's: a cell prints only if its whole text, spaces
removed, is exactly "$D.DD/GPU-hr"; a cell with no digit ("Contact sales") is unpriced
and counted; any other text with a digit raises.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from typing import Any

from tci.vendor.computable.http import fetch
from tci.vendor.computable.observation import DEFAULT_TIMEOUT, observation, result

SOURCE_ID = "crusoe"

URL = "https://www.crusoe.ai/cloud/pricing"

REGION = "unspecified"

_SECTION_START = "GPU instances pricing"
_SECTION_END = "CPU instances pricing"
# The column header, closed: exactly these two columns. A third column (spot coming
# back, say) changes what the price list means, so it raises rather than being ignored.
_HEADER_PIN = (
    '<div class="pricing-heading is-d">GPU model</div>'
    '<div class="pricing-heading is-d">On-demand</div></div>'
)
_HEADING_ITEM_RE = re.compile(
    r'<div data-sort-name="([^"]*)" data-sort-order="(\d+)" role="listitem" '
    r'class="w-dyn-item">(.*?)(?=<div data-sort-name="|</div></div><div class="w-dyn-list">)',
    re.S,
)
_PRICE_ITEM_SPLIT = '<div role="listitem" class="gpu-row w-dyn-item">'
_HEADING_RE = re.compile(r'<h4 class="pricing-item-heading">([^<]+)</h4>')
_TAG_RE = re.compile(r'<div class="pricing-tag[^"]*">([^<]*)</div>')
_CMS_RE = re.compile(r'data-wf-cms-context="([^"]+)"')
_CELL_RE = re.compile(r'<div class="pricing-rich[^"]*">(.*?)</div>', re.S)
_MARKUP_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_PRICE_RE = re.compile(r"^\$(\d+\.\d{2})/GPU-hr$")
_HAS_DIGIT_RE = re.compile(r"\d")
_VENDOR_RE = re.compile(r"^(NVIDIA|AMD)\s")
_MEMORY_TAG_RE = re.compile(r"^(\d+)GB$")

_MIN_PRICED = 4
_MIN_ANCHORS = 2


def _text(fragment: str) -> str:
    return _WS_RE.sub(" ", _MARKUP_RE.sub(" ", fragment)).strip()


def _cms_item(fragment: str) -> str | None:
    """The CMS item id a fragment was rendered from, or None if it carries none."""
    ids = set()
    for raw in _CMS_RE.findall(fragment):
        for ctx in _json_list(urllib.parse.unquote(raw)):
            ids.add(str(ctx.get("itemId")))
    if len(ids) > 1:
        raise RuntimeError(f"crusoe: one list item carries several CMS ids {sorted(ids)}")
    return next(iter(ids), None)


def _json_list(text: str) -> list[dict[str, Any]]:
    value = json.loads(text)
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        raise RuntimeError(f"crusoe: CMS context {text[:80]!r} is not a list of objects")
    return value


def gpu_section(html: str) -> str:
    for pin in (_SECTION_START, _SECTION_END, _HEADER_PIN):
        count = html.count(pin)
        if count != 1:
            raise RuntimeError(f"crusoe: identity pin {pin[:60]!r} found {count}x page-wide "
                               "(need exactly 1) -- page restructured; refusing to extract")
    start, end = html.index(_SECTION_START), html.index(_SECTION_END)
    if end <= start or _HEADER_PIN not in html[start:end]:
        raise RuntimeError("crusoe: the GPU model | On-demand header is not inside the GPU "
                           "section -- layout reshaped; refusing to pair by position")
    return html[start:end]


def parse_crusoe_pricing(html: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Pure parse: (observations, partial_errors) from the page body."""
    section = gpu_section(html)
    headings = _HEADING_ITEM_RE.findall(section)
    cells = section.split(_PRICE_ITEM_SPLIT)[1:]
    if not headings or len(headings) != len(cells):
        raise RuntimeError(f"crusoe: {len(headings)} GPU headings but {len(cells)} price "
                           "cells -- the two lists no longer line up; refusing to pair")
    orders = [int(order) for _name, order, _body in headings]
    if orders != sorted(orders):
        raise RuntimeError("crusoe: the GPU headings are not in their own sort order -- "
                           "refusing to pair by position")

    heading_ids = [_cms_item(body) for _n, _o, body in headings]
    anchors = 0
    for i, cell in enumerate(cells):
        cell_id = _cms_item(cell)
        if cell_id is None:
            continue
        anchors += 1
        if cell_id != heading_ids[i]:
            raise RuntimeError(
                f"crusoe: price cell {i + 1} was rendered from CMS item {cell_id} but sits "
                f"beside heading {headings[i][0]!r} ({heading_ids[i]}) -- the lists are "
                "misaligned; refusing to pair"
            )
    if anchors < _MIN_ANCHORS:
        raise RuntimeError(f"crusoe: only {anchors} price cells carry a CMS id (need "
                           f"{_MIN_ANCHORS}) -- the pairing cannot be checked; refusing")

    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    for (_name, _order, body), cell, item_id in zip(headings, cells, heading_ids, strict=True):
        titles = _HEADING_RE.findall(body)
        if len(titles) != 1:
            raise RuntimeError(f"crusoe: GPU heading item with {len(titles)} headings -- "
                               "markup reshaped; refusing to extract")
        heading = titles[0].strip()
        if not _VENDOR_RE.match(heading):
            errors.append(f"row {heading!r}: no NVIDIA/AMD vendor prefix -- skipped")
            continue
        tags = [_text(t) for t in _TAG_RE.findall(body)]
        if len(tags) != 2:
            raise RuntimeError(f"crusoe: row {heading!r}: {len(tags)} spec tags, expected "
                               "2 (memory, form factor) -- A100 SXM vs PCIe rides on them")
        memory_tag, form_tag = tags
        identifier = " ".join(t for t in (heading, memory_tag, form_tag) if t)
        bodies = _CELL_RE.findall(cell)
        if len(bodies) != 1 or "<div" in bodies[0]:
            raise RuntimeError(f"crusoe: row {identifier!r}: price cell markup reshaped")
        text = _text(bodies[0])
        compact = text.replace(" ", "")
        price = _PRICE_RE.match(compact)
        if price is None:
            if _HAS_DIGIT_RE.search(text):
                raise RuntimeError(f"crusoe: row {identifier!r}: cell {text!r} looks priced "
                                   "but misses the exact $D.DD/GPU-hr pin; refusing to guess")
            errors.append(f"row {identifier!r}, On-demand column: unpriced cell {text!r} "
                          "-- skipped")
            continue
        mem = _MEMORY_TAG_RE.match(memory_tag)
        obs = observation(
            sku_identifier=identifier,
            price_per_gpu_hr=float(price.group(1)),
            raw_value=compact,
            tier="on-demand",
            region=REGION,
            notes=("GPU instances table, On-demand column, per GPU per hour by the pinned "
                   "/GPU-hr suffix; paired by position, checked against "
                   f"{anchors} CMS item ids; Self-Serve Deployments rows excluded by section"),
            extra={"column": "On-demand", "memory_tag": memory_tag,
                   "form_factor_tag": form_tag or None, "cms_item_id": item_id},
        )
        if mem:
            obs["memory_gb_label"] = int(mem.group(1))
        rows.append(obs)
    if len(rows) < _MIN_PRICED:
        raise RuntimeError(f"crusoe: only {len(rows)} priced GPU rows (expect >= "
                           f"{_MIN_PRICED}) -- page reshaped or listings pulled")
    return rows, errors


def collect(timeout: float = DEFAULT_TIMEOUT, options: dict[str, Any] | None = None
            ) -> dict[str, Any]:
    body = fetch(URL, timeout=timeout)
    observations, partial_errors = parse_crusoe_pricing(body)
    return result(SOURCE_ID, method="html", url=URL, observations=observations,
                  partial_errors=partial_errors or None)
