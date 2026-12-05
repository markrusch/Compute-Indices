# SPDX-License-Identifier: Apache-2.0
"""Collector recipes vendored from the Computable GPU Index (Apache-2.0).

Source: https://github.com/getcomputable/gpu-index at commit 698f2e0 (2026-09-08).
Copyright 2026 Computable. Each file keeps its original header. Changes made here:
import paths rewritten to this package, the SKU catalog path pointed at the copy beside
catalog.py, and lambda.py renamed lambda_.py (a Python keyword). One parsing change was
made here: on 2026-09-12 sources/coreweave.py's two section anchors were changed to match
the h2 heading tag instead of bare text (CoreWeave had added a schema.org block repeating
the text). Every other recipe, and the live-captured fixtures (tests/fixtures/computable/),
are exactly as published, so a divergence from upstream is visible in a diff.

Upstream checked again 2026-12-04 at 528b639 (2026-09-24): no recipe changed. From that
date CoreWeave, Hyperstack and Crusoe are read by TCI's own parsers in tci.collectors
(their pages had reshaped); the vendored files for them are kept as they were.

Why vendor rather than depend: TCI's collectors must be pinned, reviewable and
reproducible from this repository alone, and the upstream package is not published to
PyPI. TCI identifies itself with its own User-Agent on every request made through
these recipes (see tci.collectors.computable_sources).
"""
