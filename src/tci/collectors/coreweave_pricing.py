# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mark Rusch
"""CoreWeave's GPU instance price list, read by TCI's own parser since December 2026.

WHY THIS EXISTS. Between the 17:09 and 23:09 UTC intraday reads on 30 November 2026
CoreWeave redesigned www.coreweave.com/pricing, and the vendored Computable recipe
(tci/vendor/computable/sources/coreweave.py) has raised on every read since: "section
heading ... On-demand GPU instances ... appears 0x". Upstream (getcomputable/gpu-index,
main at 528b639, 24 September 2026, checked 4 December) has not changed its recipe, so
this module reads the new page and returns the same Computable-shaped rows; the
adapter in `computable_sources` turns them into observations exactly as before.

WHAT CHANGED ON THE PAGE, measured against the 30 November rows:

- The heading is now `<h2>GPU instances</h2>`, not "On-demand GPU instances". The
  schema.org block at the top of the page still says "On-demand GPU instances", and its
  text contains "GPU instances", so the section is still found by the h2 TAG, never by
  bare text (the trap that broke the recipe on 12 September).
- The two region tables are gone. Until 30 November the page carried one table under
  "REGION: NORTH AMERICA" and one under "REGION: EUROPE" (same on-demand prices, spot a
  few cents apart). It now carries one table and names no region anywhere. Rows are
  stored with region "unspecified"; where they are deliverable is decided in the
  adapter from CoreWeave's own availability documentation (`COREWEAVE_PLACEMENT`).
  A page that splits the table by region again is refused, because this parser would
  otherwise attribute two regions' prices to one table.
- The inference-only price beside each row lost its `item-value` class. It is still
  excluded; the span accounting below now accepts it either way.
- The prices moved. HGX H100 is $64.56 per 8-GPU instance on demand ($8.07/GPU-hr),
  against $49.24 ($6.155) on 30 November; spot is $22.24 ($2.78), against $19.71 and
  $19.51. H200 went from $50.44 to $65.12, B200 from $68.80 to $115.04, A100 from $21.60
  to $33.92. Checked the same day in a browser: the rendered page shows these figures.

Everything else is the vendored recipe's discipline, kept: prices come only from the
row's self-labelled spans ("On-Demand Price:" / "Spot Price:"), never from the desktop
grid's unlabelled duplicates; every item-value span in a row must be accounted for, so a
new tier or a renamed label skips the row loudly; prices are per instance and divided by
the row's labelled "GPU Count" cell; "N/A" or an empty span is the page's own
not-offered encoding; a row with no price on either tier is skipped and counted.
"""

from __future__ import annotations

import re
from typing import Any

from tci.vendor.computable.http import fetch
from tci.vendor.computable.observation import DEFAULT_TIMEOUT, observation, result

SOURCE_ID = "coreweave"

URL = "https://www.coreweave.com/pricing"

REGION = "unspecified"

# The section is bounded by two h2 headings, each required exactly once. Matched as the
# tag with its whole text, so "On-demand GPU instances" in the JSON-LD block (and in the
# pre-December heading) does not count.
_GPU_SECTION_START_RE = re.compile(r"<h2\b[^>]*>\s*GPU instances\s*</h2>")
_GPU_SECTION_END_RE = re.compile(r"<h2\b[^>]*>\s*CPU instances\s*</h2>")
_REGION_RE = re.compile(r"REGION:\s*[A-Z ]+")
_ROW_SPLIT = '<div role="listitem" class="table-row-v2 w-dyn-item'
_H3_RE = re.compile(r'<h3 data-product="([^"]+)" class="table-model-name">([^<]+)</h3>')
_META_VALUE_TMPL = r'<div class="table-meta-value">([^<]*)</div>\s*<div>{label}</div>'
_COUNT_CELL_RE = re.compile(r"^(\d+)(?:\^\d+)?$")
_PRICE_SPAN_TMPL = (
    r'<span class="{cls}">{label}\s*'
    r'<span class="item-value">([^<]*)</span>\s*/\s*Hour'
)
_TIER_SPANS = (
    ("on-demand", re.compile(_PRICE_SPAN_TMPL.format(
        cls="instance-price", label="On-Demand Price:"))),
    ("spot", re.compile(_PRICE_SPAN_TMPL.format(cls="spot-price", label="Spot Price:"))),
)
# The excluded inference price. Its inner span carried class="item-value" before
# December and carries no class now; either way it is accounted for, never read.
_INFERENCE_SPAN_RE = re.compile(
    r'<span class="inference-price">[^<]*<span( class="item-value")?>[^<]*</span>'
)
_USD_RE = re.compile(r"^\$([\d,]+(?:\.\d+)?)$")
_ITEM_VALUE_MARK = 'class="item-value"'
_MODEL_NAME_MARK = "table-model-name"

_SPEC_META = (
    ("VRAM", "vram_gb"),
    ("vCPUs", "vcpus"),
    ("System RAM", "system_ram_gb"),
    ("Local Storage (TB)", "local_storage_tb"),
)


def gpu_section(html: str) -> str:
    """The slice between the GPU and CPU instance headings, fail-closed."""
    bounds = []
    for pattern in (_GPU_SECTION_START_RE, _GPU_SECTION_END_RE):
        matches = list(pattern.finditer(html))
        if len(matches) != 1:
            raise RuntimeError(
                f"coreweave: section heading {pattern.pattern!r} appears {len(matches)}x "
                "(need exactly 1) -- page reshaped; refusing to guess section bounds (the "
                "CPU table below reuses the same row markup)"
            )
        bounds.append(matches[0])
    if bounds[1].start() <= bounds[0].end():
        raise RuntimeError("coreweave: CPU heading precedes GPU heading -- page reshaped")
    section = html[bounds[0].end():bounds[1].start()]
    regions = _REGION_RE.findall(section)
    if regions:
        raise RuntimeError(
            f"coreweave: the GPU section is split by region again ({regions}) -- this "
            "parser reads one region-less table; refusing to merge regions"
        )
    return section


def _meta_cells(seg: str, label: str) -> list[str]:
    return [m.strip() for m in re.findall(_META_VALUE_TMPL.format(label=re.escape(label)), seg)]


def _clean_number(text: str) -> Any:
    try:
        value = float(text.replace(",", ""))
    except ValueError:
        return None
    return int(value) if value.is_integer() else value


def _parse_segment(seg: str, rows: list[dict[str, Any]], errors: list[str]) -> None:
    labels = set(_H3_RE.findall(seg))
    if not labels:
        return  # table preamble before the first row
    if len(labels) > 1:
        raise RuntimeError(
            "coreweave: one row segment carries several model labels "
            f"({sorted(n for _, n in labels)}) -- the row split no longer isolates rows"
        )
    data_product, name = next(iter(labels))

    tier_matches = [(tier, [v.strip() for v in rx.findall(seg)]) for tier, rx in _TIER_SPANS]
    inference = _INFERENCE_SPAN_RE.findall(seg)
    n_item_values = seg.count(_ITEM_VALUE_MARK)
    n_accounted = sum(len(v) for _, v in tier_matches) + sum(1 for cls in inference if cls)
    if n_item_values != n_accounted or len(inference) > 1:
        errors.append(
            f"{name}: {n_item_values} item-value spans, {n_accounted} accounted for by the "
            "labelled tier pins and the excluded inference span -- an unattributable "
            "price span; row skipped, not guessed"
        )
        return

    count_cells = _meta_cells(seg, "GPU Count")
    if len(count_cells) != 1:
        errors.append(f"{name}: {len(count_cells)} labelled 'GPU Count' cells -- row skipped")
        return
    count_match = _COUNT_CELL_RE.match(count_cells[0])
    if not count_match or int(count_match.group(1)) < 1:
        errors.append(f"{name}: GPU Count cell {count_cells[0]!r} unreadable -- row skipped")
        return
    gpu_count = int(count_match.group(1))

    extra_base: dict[str, Any] = {"data_product": data_product,
                                  "gpu_count_cell": count_cells[0]}
    memory_gb: Any = None
    for label, key in _SPEC_META:
        cells = _meta_cells(seg, label)
        value = _clean_number(cells[0]) if len(cells) == 1 else None
        if value is not None:
            extra_base[key] = value
            if key == "vram_gb":
                memory_gb = value

    priced_any = False
    for tier, spans in tier_matches:
        if len(spans) > 1:
            errors.append(f"{name}: {len(spans)} labelled {tier} spans -- tier skipped")
            continue
        if not spans or spans[0] in ("", "N/A"):
            continue  # the page's own not-offered encoding
        value = spans[0]
        usd = _USD_RE.match(value)
        if not usd:
            errors.append(f"{name}: {tier} value {value!r} is not a plain $ figure -- tier "
                          "skipped (never assumed USD)")
            continue
        instance_price = float(usd.group(1).replace(",", ""))
        vram_note = f", {memory_gb:g}GB VRAM" if memory_gb is not None else ""
        obs = observation(
            sku_identifier=name,
            price_per_gpu_hr=instance_price / gpu_count,
            raw_value=value,
            raw_unit="usd_per_instance_hr",
            gpu_count_basis=gpu_count,
            tier=tier,
            region=REGION,
            notes=(f"{name} {gpu_count}-GPU instance {value}/hr {tier} (labelled span, "
                   f"single region-less table{vram_note}; inference tier is a separate "
                   "product, excluded)"),
            extra=dict(extra_base),
        )
        if memory_gb is not None:
            obs["memory_gb_label"] = memory_gb
        rows.append(obs)
        priced_any = True
    if not priced_any:
        reason = "contact-sales row" if "Contact sales" in seg else "no priced tier"
        errors.append(f"{name}: unpriced on both recorded tiers ({reason}) -- skipped")


def parse_coreweave(html: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Pure parse: (observations, partial_errors) from the page body."""
    section = gpu_section(html)
    n_strict = len(_H3_RE.findall(section))
    n_marks = section.count(_MODEL_NAME_MARK)
    if n_strict != n_marks:
        raise RuntimeError(
            f"coreweave: {n_marks} '{_MODEL_NAME_MARK}' markers but {n_strict} strict h3 "
            "matches -- a reshaped model heading would drop its row silently"
        )
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    segments = []
    for i, seg in enumerate(section.split(_ROW_SPLIT)):
        if _H3_RE.search(seg):
            segments.append(seg)
        elif i > 0 and (_ITEM_VALUE_MARK in seg or "$" in seg):
            raise RuntimeError(
                "coreweave: a price-bearing row with no readable model heading -- "
                "identity unpinnable; refusing to record a silent hole"
            )
    if not segments:
        raise RuntimeError("coreweave: GPU section has zero row segments -- table reshaped")
    for seg in segments:
        _parse_segment(seg, rows, errors)
    if not rows:
        raise RuntimeError(f"coreweave: zero priced rows across {len(segments)} segments -- "
                           f"{'; '.join(errors) or 'no row-level reasons'}")
    return rows, errors


def collect(timeout: float = DEFAULT_TIMEOUT, options: dict[str, Any] | None = None
            ) -> dict[str, Any]:
    html = fetch(URL, timeout=timeout)
    observations, partial_errors = parse_coreweave(html)
    return result(SOURCE_ID, method="html-regex", url=URL, observations=observations,
                  partial_errors=partial_errors or None)
