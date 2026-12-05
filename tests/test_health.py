# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mark Rusch
"""The daily health check: what it reports, what it leaves alone, and that it only reads.

Written after four collectors stopped reporting between 22 October and 1 December 2026
(Together for 24 sessions, which fed the Global series) and nobody saw it, because every
collector is fail-soft and the job stays green.
"""

from __future__ import annotations

import sqlite3

from tci import db, health

DAYS = [f"2026-11-{d:02d}" for d in range(20, 29)]  # 20..28 November


def _run(c: sqlite3.Connection, run_id: str, day: str, source: str, status: str = "ok",
         notes: str | None = None) -> None:
    c.execute(
        "INSERT INTO runs (run_id, utc_date, source, started_utc, status, notes)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (run_id, day, source, f"{day}T11:00:00Z", status, notes),
    )


def _obs(c: sqlite3.Connection, run_id: str, day: str, source: str) -> None:
    c.execute(
        "INSERT INTO observations (run_id, ts_utc, source, provider, gpu_model, gpu_count,"
        " price_usd_per_gpu_hr, region, country, interconnect, tier, raw_json)"
        " VALUES (?, ?, ?, 'p', 'H100_SXM', 8, 3.0, NULL, 'DE', NULL, 'list', '{}')",
        (run_id, f"{day}T11:00:00Z", source),
    )


def _print(c: sqlite3.Connection, day: str, series: str, value: float | None,
           run_id: str, flags: str = "") -> None:
    c.execute(
        "INSERT INTO daily_index (date, series, revision, value_usd, value_eur, fx_rate,"
        " fx_date, n_sources, n_executable, flags, methodology_version, computed_at, run_id)"
        " VALUES (?, ?, 1, ?, NULL, NULL, NULL, 5, 1, ?, '0.11.1', ?, ?)",
        (day, series, value, flags, f"{day}T11:05:00Z", run_id),
    )


def _session(c: sqlite3.Connection, day: str, *, good: bool, us_value: float | None) -> None:
    idx = f"idx-{day}"
    _run(c, idx, day, "index")
    _print(c, day, "EU-CRI-H100", 4.0, idx)
    _print(c, day, "EU-CRI-H100-US", us_value, idx,
           "" if us_value is not None else "insufficient_sources")
    _print(c, day, "EU-CRI-H200", None, idx, "insufficient_sources")  # never printed
    for source in ("alpha", "beta"):
        rid = f"{source}-{day}"
        if source == "beta" and not good:
            _run(c, rid, day, source, "failed", "RuntimeError: page reshaped\ntraceback")
        else:
            _run(c, rid, day, source)
            _obs(c, rid, day, source)


def test_a_source_that_stops_and_the_series_it_fed_are_reported(
    conn: sqlite3.Connection,
) -> None:
    for day in DAYS[:-1]:
        _session(conn, day, good=True, us_value=4.4)
    _session(conn, DAYS[-1], good=False, us_value=None)
    conn.commit()

    problems = health.check(conn, DAYS[-1])
    kinds = [(p.kind, p.subject) for p in problems]
    assert kinds == [("series_gap", "EU-CRI-H100-US"), ("source_silent", "beta")]
    assert "page reshaped" in problems[1].detail  # first line of the run's notes only
    assert "traceback" not in problems[1].detail


def test_a_healthy_session_reports_nothing_and_never_printed_series_are_not_news(
    conn: sqlite3.Connection,
) -> None:
    for day in DAYS:
        _session(conn, day, good=True, us_value=4.4)
    conn.commit()
    assert health.check(conn, DAYS[-1]) == []
    assert "nothing wrong" in health.report([], DAYS[-1])


def test_a_long_outage_keeps_alerting_but_an_empty_by_design_source_does_not(
    conn: sqlite3.Connection,
) -> None:
    # beta last reported on the first day, long before the window; it fails every day.
    _session(conn, DAYS[0], good=True, us_value=4.4)
    for day in DAYS[1:]:
        _session(conn, day, good=False, us_value=4.4)
    # gamma reported once, long ago, and now runs cleanly with nothing to say.
    _run(conn, "gamma-old", DAYS[0], "gamma")
    _obs(conn, "gamma-old", DAYS[0], "gamma")
    for day in DAYS[1:]:
        _run(conn, f"gamma-{day}", day, "gamma")
    conn.commit()

    subjects = [p.subject for p in health.check(conn, DAYS[-1])]
    assert subjects == ["beta"]


def test_a_missing_session_is_reported_on_its_own(conn: sqlite3.Connection) -> None:
    for day in DAYS[:-1]:
        _session(conn, day, good=True, us_value=4.4)
    conn.commit()
    problems = health.check(conn, DAYS[-1])
    assert [p.kind for p in problems] == ["no_session"]
    assert DAYS[-2] in problems[0].detail


def test_the_fingerprint_ignores_wording_and_order() -> None:
    a = [health.Problem("source_silent", "x", "one"), health.Problem("series_gap", "y", "a")]
    b = [health.Problem("series_gap", "y", "b"), health.Problem("source_silent", "x", "two")]
    assert health.fingerprint(a) == health.fingerprint(b)
    assert health.fingerprint(a[:1]) != health.fingerprint(a)
    assert f"health-fingerprint:{health.fingerprint(a)}" in health.report(a, DAYS[-1])


def test_it_runs_on_a_read_only_connection(tmp_path) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "ro.db"
    c = db.connect(path)
    db.migrate(c)
    for day in DAYS:
        _session(c, day, good=True, us_value=4.4)
    c.commit()
    c.close()
    ro = db.connect_readonly(path)
    assert health.check(ro, DAYS[-1]) == []


def test_a_gap_that_goes_on_stays_on_the_issue(conn: sqlite3.Connection) -> None:
    """A series that printed for weeks and then gapped for six sessions running is still
    reported: the seven-session window alone would have dropped it after four, and closed
    the issue while the series was still dark."""
    days = [f"2026-10-{d:02d}" for d in range(1, 32)] + DAYS
    for day in days[:-6]:
        _session(conn, day, good=True, us_value=4.4)
    for day in days[-6:]:
        _session(conn, day, good=True, us_value=None)
    conn.commit()
    assert [(p.kind, p.subject) for p in health.check(conn, days[-1])] == [
        ("series_gap", "EU-CRI-H100-US")
    ]
