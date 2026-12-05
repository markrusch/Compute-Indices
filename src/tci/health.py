# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mark Rusch
"""A daily health check that a person will actually see.

Every collector is fail-soft, which is right for the calculation and wrong for the people
running it: a parser that stops matching a page yields nothing, the print loses a
constituent or gaps, and the job still ends green. Between 10 November and 4 December
2026 four sources stopped this way and nobody noticed. Together fed the Global series and
was dark for 24 sessions; CoreWeave's parser broke on 1 December and the US series gapped
from that day at four providers against a gate of five. The instruments that would have
shown it (`tci.run reliability`, `tci.run sources`, the intake ledger's dropout warnings)
all wait for someone to run them or to read a log.

This module turns the stored record into a short list of problems and a fingerprint. The
daily workflow keeps one GitHub issue open while the list is non-empty and closes it when
the list clears, so a problem reaches the owner's inbox the day it starts.

It reads the database and writes nothing. It is an observer and is never in the
calculation path.
"""

from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass

# A source counts as having been reporting if it stored rows on at least this many of the
# previous WINDOW sessions. One good day in a week is noise; four is a source that works.
WINDOW = 7
MIN_RECENT_DAYS = 4

# Published series watched for a gap. A series counts as printing if it printed on at
# least MIN_RECENT_PRINTS of the previous SERIES_WINDOW sessions, so a gap that goes on for
# weeks stays on the issue instead of dropping off once the short window empties. A series
# that has never printed is a coverage fact, published on the reliability page; it is not
# news every morning.
SERIES_WINDOW = 30
MIN_RECENT_PRINTS = 4


@dataclass(frozen=True)
class Problem:
    kind: str  # 'source_silent' | 'series_gap' | 'no_session'
    subject: str
    detail: str

    def line(self) -> str:
        return f"- **{self.subject}** ({self.kind.replace('_', ' ')}): {self.detail}"


def _sessions(conn: sqlite3.Connection, through: str, n: int) -> list[str]:
    rows = conn.execute(
        "SELECT DISTINCT utc_date FROM runs WHERE source = 'index' AND utc_date <= ?"
        " ORDER BY utc_date DESC LIMIT ?",
        (through, n),
    ).fetchall()
    return sorted(r[0] for r in rows)


def _rows_by_source(conn: sqlite3.Connection, dates: list[str]) -> dict[str, set[str]]:
    """source -> the dates on which it stored at least one observation."""
    if not dates:
        return {}
    marks = ",".join("?" for _ in dates)
    out: dict[str, set[str]] = {}
    for source, utc_date in conn.execute(
        "SELECT DISTINCT r.source, r.utc_date FROM runs r"
        " JOIN observations o ON o.run_id = r.run_id"
        f" WHERE r.utc_date IN ({marks})",
        dates,
    ):
        out.setdefault(source, set()).add(utc_date)
    return out


def _last_failure(conn: sqlite3.Connection, source: str, utc_date: str) -> str:
    row = conn.execute(
        "SELECT status, notes FROM runs WHERE source = ? AND utc_date = ?"
        " ORDER BY started_utc DESC LIMIT 1",
        (source, utc_date),
    ).fetchone()
    if row is None:
        return "no run recorded today"
    status, notes = row[0], (row[1] or "").strip()
    first_line = notes.splitlines()[0] if notes else ""
    return f"{status}: {first_line[:160]}" if first_line else status


def _last_rows_date(conn: sqlite3.Connection, source: str, before: str) -> str | None:
    row = conn.execute(
        "SELECT MAX(r.utc_date) FROM runs r WHERE r.source = ? AND r.utc_date < ?"
        " AND EXISTS (SELECT 1 FROM observations o WHERE o.run_id = r.run_id)",
        (source, before),
    ).fetchone()
    return row[0] if row else None


def _latest_rows(conn: sqlite3.Connection, utc_date: str) -> list[sqlite3.Row]:
    conn.row_factory = sqlite3.Row
    return conn.execute(
        "SELECT d.series, d.value_usd, d.flags, d.n_sources FROM daily_index d"
        " JOIN (SELECT series, MAX(revision) AS rev FROM daily_index WHERE date = ?"
        "       GROUP BY series) m ON d.series = m.series AND d.revision = m.rev"
        " WHERE d.date = ?",
        (utc_date, utc_date),
    ).fetchall()


def _recent_print_count(conn: sqlite3.Connection, series: str, dates: list[str]) -> int:
    if not dates:
        return 0
    marks = ",".join("?" for _ in dates)
    row = conn.execute(
        "SELECT COUNT(*) FROM daily_index d JOIN ("
        "  SELECT date, MAX(revision) AS rev FROM daily_index WHERE series = ?"
        f"  AND date IN ({marks}) GROUP BY date) m"
        " ON d.date = m.date AND d.revision = m.rev"
        " WHERE d.series = ? AND d.value_usd IS NOT NULL",
        (series, *dates, series),
    ).fetchone()
    return int(row[0])


def check(conn: sqlite3.Connection, utc_date: str) -> list[Problem]:
    """Every problem visible in the record for one session, most serious first."""
    problems: list[Problem] = []
    sessions = _sessions(conn, utc_date, SERIES_WINDOW + 1)
    if utc_date not in sessions:
        last = sessions[-1] if sessions else "never"
        problems.append(Problem(
            "no_session", utc_date,
            f"no index run is stored for this date; the last one is {last}",
        ))
        return problems
    long_history = [d for d in sessions if d < utc_date][-SERIES_WINDOW:]
    history = long_history[-WINDOW:]

    # Published series that were printing and gapped today.
    for row in sorted(_latest_rows(conn, utc_date), key=lambda r: r["series"]):
        if row["value_usd"] is not None:
            continue
        recent = _recent_print_count(conn, row["series"], long_history)
        if recent >= MIN_RECENT_PRINTS:
            problems.append(Problem(
                "series_gap", row["series"],
                f"gapped today ({row['flags'] or 'no reason stored'}, "
                f"{row['n_sources']} providers) after {recent} prints in the previous "
                f"{len(long_history)} sessions",
            ))

    # Sources that had been reporting and stored nothing today.
    seen = _rows_by_source(conn, [*history, utc_date])
    for source in sorted(seen):
        days = seen[source]
        recent = len(days & set(history))
        if utc_date in days or recent < MIN_RECENT_DAYS:
            continue
        last_rows = _last_rows_date(conn, source, utc_date)
        problems.append(Problem(
            "source_silent", source,
            f"stored no rows today after {recent} of the previous {len(history)} sessions; "
            f"last rows {last_rows}; today's run: {_last_failure(conn, source, utc_date)}",
        ))
    # A source silent for longer than the window has dropped out of `seen` above. Keep
    # reporting it until it recovers, or a two-week outage would quietly stop alerting.
    for source, last in conn.execute(
        "SELECT r.source, MAX(r.utc_date) FROM runs r"
        " WHERE r.source != 'index' AND EXISTS"
        " (SELECT 1 FROM observations o WHERE o.run_id = r.run_id)"
        " GROUP BY r.source"
    ).fetchall():
        if source in seen or last is None or not history or last >= history[0]:
            continue
        ran_today = conn.execute(
            "SELECT status FROM runs WHERE source = ? AND utc_date = ?"
            " ORDER BY started_utc DESC LIMIT 1",
            (source, utc_date),
        ).fetchone()
        # Not run today: retired from the daily set. Ran cleanly with nothing to report:
        # empty by design, as static_yaml has been since its last entry was retired in
        # v0.5.0. Only a run that fails is a long outage worth repeating every morning.
        if ran_today is None or ran_today[0] != "failed":
            continue
        problems.append(Problem(
            "source_silent", source,
            f"no rows since {last}; today's run: {_last_failure(conn, source, utc_date)}",
        ))

    order = {"no_session": 0, "series_gap": 1, "source_silent": 2}
    return sorted(problems, key=lambda p: (order[p.kind], p.subject))


def fingerprint(problems: list[Problem]) -> str:
    """Stable across days while the same things are broken, so the issue is not spammed."""
    key = "\n".join(sorted(f"{p.kind}:{p.subject}" for p in problems))
    return hashlib.sha256(key.encode()).hexdigest()[:12]


def report(problems: list[Problem], utc_date: str) -> str:
    if not problems:
        return f"Pipeline health {utc_date}: nothing wrong in the stored record.\n"
    lines = [
        f"Pipeline health {utc_date}: {len(problems)} problem(s).",
        "",
        *(p.line() for p in problems),
        "",
        "Fail-soft collectors never fail the job, so this list is the only place a broken "
        "source shows up. `python -m tci.run canary --source <id>` reproduces one against "
        "the live page without touching the record.",
        "",
        f"<!-- health-fingerprint:{fingerprint(problems)} -->",
    ]
    return "\n".join(lines) + "\n"
