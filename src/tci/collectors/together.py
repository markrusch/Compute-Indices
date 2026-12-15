# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mark Rusch
"""Together AI's GPU Clusters rates from its public pricing page.

WHAT IS READ. https://www.together.ai/pricing, one GET a day. The GPU Clusters table is
headed "On-demand hourly rates and reserved capacity" and states "All prices are per GPU
per hour"; its columns are a preemptible rate, ON-Demand and a group of Reserved tenors.
The ON-Demand column is stored as tier `list`, and from 27 September the preemptible
column as tier `spot`, which the spot series read from v0.11.0 (notice 2026-N8). On 27
September the table read HGX H100 $3.99 on-demand and $1.99 preemptible, H200 $5.99 and
$2.99, B200 $8.19 and $4.09 per GPU-hour. That day a second, hidden copy of the on-demand
table also sat inside a `<div class="hide">`; it was never read (a price a visitor cannot
see is not a public price), it agreed with the visible one on every figure, and it was
gone from the page by 4 December.

The column is found by its header text rather than by position, and the table by its
heading, so a reordered page is read correctly and a reshaped one raises. A collector
that cannot find the ON-Demand column fails the day rather than reading a neighbouring
column's number: the preemptible rate beside it is half the on-demand one.

THE 10 NOVEMBER RESHAPE. Between the 17:08 and 23:08 UTC intraday reads on 10 November
2026 Together redrew the table, and every session from 11 November to 4 December failed
with "no HGX H100 on-demand price in the table". Three things changed. Each priced cell
gained a live-capacity badge (a JavaScript widget polling www.together.ai/gpu-capacity;
the served HTML says "Checking…"), so the cell's whole text was no longer a bare "$3.99"
and nothing matched. "Preemptible Compute" was renamed "Preemptible". And the Reserved
group went from four tenors (7-30, 31-90, 91-180, 181+ days) to three (3-30, 31-90, 91+
days), which this collector does not read. On 4 December HGX H100 was still $3.99
on-demand and H200 $5.99, as on 10 November; B200 read $9.29 (from $8.19) and B300 $11.49
(from $9.99), and preemptible H100 $2.00 (from $1.99). When in those 24 days these
prices moved cannot be recovered. So the price is now read from the cell's own price
paragraph, the `<p data-batch>` element that carried it in both shapes, and a cell that
holds a dollar figure anywhere else, or two price paragraphs, raises instead of being
read: a crossed-out list price beside a promotional one is exactly the case where picking
one would be a guess.

NODE SIZE. The page gives no GPU count. "HGX" is NVIDIA's multi-GPU baseboard, and
Together's GPU Clusters documentation sells capacity in 8xH100 steps ("reserve 8xH100
for 30 days ... scale to 16xH100 temporarily", docs.together.ai/docs/gpu-clusters-overview,
read 2026-09-27). Rows are recorded at 8 GPUs, the smallest unit that documentation names.
If Together starts selling single GPUs under this table, that is the fact to recheck.

NO COUNTRY. Nothing on the page, its documentation or its terms says where the clusters
are. Rows are stored with country=None, which keeps them out of every regional block.
From v0.10.0 (notice 2026-N7) the Global block admits country-less rows from the
providers `factors.yaml:unplaced` names, and Together is one of them: a single price
Together charges wherever it runs the cluster is still a price for an H100 hour somewhere.

PERMISSION. robots.txt allows every path to every crawler except Google-Extended, and
the terms of service (read 2026-09-27) contain no clause on automated access.
"""

from __future__ import annotations

import html as html_lib
import json
import logging
import re

import requests

from tci.collectors.base import TIMEOUT_SECONDS
from tci.db import utc_now_iso
from tci.models import Observation

log = logging.getLogger("tci.collectors.together")

URL = "https://www.together.ai/pricing"
PROVIDER = "together"
NODE_GPUS = 8
TABLE_HEADING = "On-demand hourly rates and reserved capacity"
PER_GPU_STATEMENT = "All prices are per GPU per hour"
ON_DEMAND_HEADER = "on-demand"
# "Preemptible Compute" until 10 November 2026, "Preemptible" since. Either names the same
# column: the sub-header under both reads "Pay as you go".
PREEMPTIBLE_HEADERS = ("preemptible", "preemptible compute")

# The page's hardware label -> TCI variant. Only HGX boards; the NVL72 racks are a
# different product and carry no hourly price.
VARIANTS = {"HGX H100": "H100_SXM", "HGX H200": "H200_SXM", "HGX B200": "B200_SXM",
            "HGX B300": "B300_SXM"}

_TABLE_RE = re.compile(r"<table\b.*?</table>", re.S)
_ROW_RE = re.compile(r"<tr\b.*?</tr>", re.S)
_CELL_RE = re.compile(r"<t([hd])\b([^>]*)>(.*?)</t[hd]>", re.S)
_PRICE_RE = re.compile(r"^\$(\d+(?:\.\d+)?)$")
_PRICE_P_RE = re.compile(r"<p\b[^>]*\bdata-batch\b[^>]*>(.*?)</p>", re.S)


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def _table(page: str) -> str:
    at = page.find(TABLE_HEADING)
    if at < 0:
        raise RuntimeError(f"together: heading {TABLE_HEADING!r} not found — page shape changed")
    near = _text(page[at:at + 2000])
    if PER_GPU_STATEMENT not in near:
        raise RuntimeError("together: the per-GPU statement under the heading is gone — "
                           "the unit of these prices can no longer be read from the page")
    table = _TABLE_RE.search(page, at)
    if table is None:
        raise RuntimeError("together: no table after the on-demand heading")
    return table.group(0)


def _column(header_row: str, headers: tuple[str, ...]) -> tuple[int, str]:
    """(index among the data cells of a body row, header as printed) of the column whose
    header is one of `headers`.

    The first header row spans the hardware column over two rows and the Reserved group
    over several, so the data index of each header is the running sum of colspans.
    """
    col = 0
    for _kind, attrs, inner in _CELL_RE.findall(header_row):
        span = re.search(r'colspan="(\d+)"', attrs)
        if _text(inner).lower() in headers:
            return col, _text(inner)
        col += int(span.group(1)) if span else 1
    raise RuntimeError(f"together: no {headers[0]!r} column in the table header — "
                       "page shape changed")


def _cell_price(cell: str, where: str) -> float | None:
    """The USD figure in one table cell, None for a cell that states no price ("—",
    "Contact us"), and an error for a cell that cannot be read without choosing.

    The price is the text of the cell's single `<p data-batch>` paragraph. Anything else
    in the cell (since 10 November, the capacity badge) is ignored unless it carries a
    dollar sign: a second figure in the cell means the cell no longer says one thing.
    """
    paragraphs = _PRICE_P_RE.findall(cell)
    if len(paragraphs) > 1 or "$" in _text(_PRICE_P_RE.sub(" ", cell)):
        raise RuntimeError(f"together: {where} cell carries more than one figure — "
                           "page shape changed")
    if not paragraphs:
        return None
    text = _text(paragraphs[0])
    price = _PRICE_RE.match(text)
    if price is None and "$" in text:
        raise RuntimeError(f"together: {where} cell reads {text!r}, not a bare $ figure — "
                           "page shape changed")
    return float(price.group(1)) if price else None


def parse_column(page: str, headers: tuple[str, ...]) -> tuple[str, list[tuple[str, str, float]]]:
    """(header as printed, [(label, variant, USD per GPU-hour)]) for every HGX row with a
    price in the column headed by one of `headers`."""
    table = _table(page)
    rows = _ROW_RE.findall(table)
    if not rows:
        raise RuntimeError("together: the on-demand table has no rows")
    col, printed = _column(rows[0], headers)
    out = []
    for row in rows[1:]:
        cells = [inner for kind, _a, inner in _CELL_RE.findall(row) if kind == "d"]
        if len(cells) <= col:
            continue  # the second header row, or a malformed row
        label = re.sub(r"^NVIDIA\s+", "", _text(cells[0]))
        if label not in VARIANTS:
            continue
        price = _cell_price(cells[col], f"{label} {printed}")
        if price is not None:
            out.append((label, VARIANTS[label], price))
    if headers == (ON_DEMAND_HEADER,) and not any(v == "H100_SXM" for _l, v, _p in out):
        raise RuntimeError("together: no HGX H100 on-demand price in the table")
    return printed, out


def parse(page: str, header: str = ON_DEMAND_HEADER) -> list[tuple[str, str, float]]:
    """(label, variant, USD per GPU-hour) for every HGX row with a price in the column
    headed `header`: on-demand by default, or "preemptible" for the preemptible column
    under either of its names."""
    headers = PREEMPTIBLE_HEADERS if header in PREEMPTIBLE_HEADERS else (header,)
    return parse_column(page, headers)[1]


class TogetherCollector:
    name = "together"

    def collect(self, session: requests.Session) -> list[Observation]:
        resp = session.get(URL, timeout=TIMEOUT_SECONDS)
        resp.raise_for_status()
        return self.observations(resp.text)

    def observations(self, page: str) -> list[Observation]:
        ts = utc_now_iso()
        on_demand_header, on_demand = parse_column(page, (ON_DEMAND_HEADER,))
        # The preemptible column is read second and on its own: a page that drops it costs
        # the spot rows, never the on-demand ones.
        try:
            preemptible_header, preemptible = parse_column(page, PREEMPTIBLE_HEADERS)
        except RuntimeError as exc:
            log.warning("together: preemptible column unreadable today (%s); "
                        "on-demand rows only", exc)
            preemptible_header, preemptible = "", []
        out = [
            Observation(
                ts_utc=ts, source=self.name, provider=PROVIDER, gpu_model=variant,
                gpu_count=NODE_GPUS, price_usd_per_gpu_hr=price, region="unspecified",
                country=None, interconnect=None, tier=tier, term="on_demand",
                # `column` is the header as the page printed it that day.
                raw_json=json.dumps({"url": URL, "label": label, "column": column,
                                     "unit": "usd_per_gpu_hr", "node_gpus_basis":
                                     "docs.together.ai gpu-clusters-overview, 8xH100 steps"}),
            )
            for rows, tier, column in ((on_demand, "list", on_demand_header),
                                       (preemptible, "spot", preemptible_header))
            for label, variant, price in rows
        ]
        log.info("together: %d rows (%s)", len(out),
                 ", ".join(f"{o.gpu_model} {o.tier} ${o.price_usd_per_gpu_hr:.2f}" for o in out))
        return out
