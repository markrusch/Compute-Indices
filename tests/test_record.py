# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mark Rusch
"""The record as batch files: every stored value comes back, and nothing can change one.

data/eucri.db stopped being the record when it reached GitHub's 100 MB file limit a
second time (97.9 MB on 4 December 2026, ten sessions lost the first time). The record is
now data/record/*.jsonl.gz and the database is rebuilt from it, so these tests hold the
rebuild to the standard the database was held to: every value and its type, every rowid,
and no row ever changed or dropped. Each test builds its own tiny database under tmp_path;
none touches data/.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest

from tci import db, record
from tci.record import RecordError

from .conftest import insert_run

OBS_COLS = ("run_id, ts_utc, source, provider, gpu_model, gpu_count, price_usd_per_gpu_hr,"
            " region, country, interconnect, tier, term, raw_json")


def _obs(c: sqlite3.Connection, run_id: str, n: int, price: float = 2.5) -> None:
    c.executemany(
        f"INSERT INTO observations ({OBS_COLS}) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [(run_id, "2026-12-01T11:00:00Z", "vast_ai", f"p{i}", "H100_SXM", 8, price + i / 7,
          None, "NL", None, "list", "on_demand", json.dumps({"i": i})) for i in range(n)],
    )


def _print(c: sqlite3.Connection, run_id: str, date: str, value: float | None) -> None:
    c.execute(
        "INSERT INTO daily_index (date, series, revision, value_usd, value_eur, fx_rate,"
        " fx_date, n_sources, n_executable, flags, methodology_version, computed_at, run_id)"
        " VALUES (?, 'EU-CRI-H100', 1, ?, NULL, 1.09, ?, 7, 2, '', '0.11.1', ?, ?)",
        (date, value, date, f"{date}T11:12:00Z", run_id),
    )
    c.execute(
        "INSERT INTO constituents (date, series, revision, provider, source, tier, price_usd,"
        " weight, included, exclusion_reason, flags)"
        " VALUES (?, 'EU-CRI-H100', 1, 'p0', 'vast_ai', 'list', ?, 1.0, 1, NULL, '')",
        (date, value or 0.0),
    )


def _make_cache(tmp_path: Path) -> Path:
    path = tmp_path / "data" / "eucri.db"
    c = db.connect(path)
    db.migrate(c)
    # Distinctive times, so a rebuild that forgot them would show.
    c.execute("UPDATE schema_migrations SET applied_utc = '2026-07-21T19:02:12Z'")
    insert_run(c, "r1", "2026-12-01", "vast_ai")
    _obs(c, "r1", 5)
    _print(c, "r1", "2026-12-01", 4.41)
    c.execute("INSERT INTO fx (date, eur_usd, source) VALUES ('2026-11-30', 1.0894, 'ECB')")
    c.commit()
    c.close()
    return path


def _session(cache: Path, run_id: str, date: str, n: int = 3) -> None:
    """What a daily run does: new rows, a run marked ok, an FX rate restated in place."""
    c = db.connect(cache)
    db.migrate(c)
    insert_run(c, run_id, date, "vast_ai")
    _obs(c, run_id, n, price=3.0)
    _print(c, run_id, date, 4.2)
    c.execute("UPDATE runs SET notes = 'restated' WHERE run_id = 'r1'")
    c.execute("INSERT INTO fx (date, eur_usd, source) VALUES ('2026-11-30', 1.0907, 'ECB')"
              " ON CONFLICT(date) DO UPDATE SET eur_usd = excluded.eur_usd")
    c.commit()
    c.close()


def _rec(tmp_path: Path) -> Path:
    return tmp_path / "data" / "record"


def _ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


def _same(a: Path, b: Path) -> bool:
    with _ro(a) as x, _ro(b) as y:
        return record.digests(x) == record.digests(y)


def _rebuild(tmp_path: Path, name: str = "rebuilt.db") -> Path:
    out = tmp_path / name
    out.unlink(missing_ok=True)
    record.build(_rec(tmp_path), out)
    return out


def _snapshot(cache: Path) -> tuple[str, str]:
    # An empty -wal is what a read-only connection leaves; it holds nothing (conftest).
    wal = cache.with_name(cache.name + "-wal")
    wal_bytes = wal.read_bytes() if wal.exists() else b""
    return (hashlib.sha256(cache.read_bytes()).hexdigest(),
            hashlib.sha256(wal_bytes).hexdigest() if wal_bytes else "")


def _batches(tmp_path: Path) -> list[Path]:
    return [b.path for b in record.load_chain(_rec(tmp_path))]


# --------------------------------------------------------------------------
# round trip
# --------------------------------------------------------------------------


def test_init_then_build_gives_back_every_table_and_the_migration_times(
    tmp_path: Path,
) -> None:
    cache = _make_cache(tmp_path)
    w = record.init(_rec(tmp_path), cache)
    assert [f.seq for f in w.files] == [1]
    rebuilt = _rebuild(tmp_path)
    assert _same(cache, rebuilt)
    with _ro(cache) as a, _ro(rebuilt) as b:
        q = "SELECT id, name, applied_utc FROM schema_migrations ORDER BY id"
        assert a.execute(q).fetchall() == b.execute(q).fetchall()
        # Explicit rowids: a table without an INTEGER PRIMARY KEY keeps its row numbers.
        q = "SELECT rowid, run_id FROM runs ORDER BY rowid"
        assert a.execute(q).fetchall() == b.execute(q).fetchall()


def test_every_value_comes_back_with_its_type(tmp_path: Path) -> None:
    """Floats are written with repr(), which round-trips; this holds the build to it on
    the values that break careless encoders, plus the two JSON has no form for."""
    cache = _make_cache(tmp_path)
    floats = [0.1 + 0.2, 1 / 3, 5e-324, 1.7976931348623157e308, 2.0 ** -1074,
              123456789.12345679, 1e16, -2.5, float("inf"), float("-inf")]
    c = db.connect(cache)
    insert_run(c, "edge", "2026-12-02", "x")
    for i, f in enumerate(floats):
        c.execute(f"INSERT INTO observations ({OBS_COLS}) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("edge", "t", "x", "é \x00b\U0001F600", "m", 2 ** 63 - 1 - i, f,
                   "", None, '"quoted"\n', "list", "on_demand", f"{{\"i\":{i}}}"))
    # A BLOB in a TEXT column stays a BLOB: TEXT affinity converts numbers, not blobs.
    c.execute(f"INSERT INTO observations ({OBS_COLS}) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
              ("edge", "t", "x", "p", "m", -2 ** 63, 1.0, None, None, None, "list",
               "on_demand", b"\x00\xff{raw}"))
    c.commit()
    c.close()
    record.init(_rec(tmp_path), cache)
    rebuilt = _rebuild(tmp_path)
    q = ("SELECT id, provider, gpu_count, price_usd_per_gpu_hr, region, country,"
         " interconnect, raw_json, typeof(raw_json), typeof(price_usd_per_gpu_hr)"
         " FROM observations WHERE run_id = 'edge' ORDER BY id")
    with _ro(cache) as a, _ro(rebuilt) as b:
        before, after = a.execute(q).fetchall(), b.execute(q).fetchall()
    assert before == after
    assert [r[3].hex() for r in before[:len(floats)]] == [f.hex() for f in floats]
    assert after[-1][7] == b"\x00\xff{raw}" and after[-1][8] == "blob"
    assert _same(cache, rebuilt)


def test_init_is_byte_deterministic(tmp_path: Path) -> None:
    cache = _make_cache(tmp_path)
    one, two = tmp_path / "one", tmp_path / "two"
    a = record.init(one, cache)
    b = record.init(two, cache)
    assert [f.path.relative_to(one) for f in a.files] == \
        [f.path.relative_to(two) for f in b.files]
    assert [f.path.read_bytes() for f in a.files] == [f.path.read_bytes() for f in b.files]
    data = a.files[0].path.read_bytes()
    assert data[:10] == bytes.fromhex("1f8b08000000000002ff")  # no name, mtime 0
    # Any gzip reader can open it; the header is line 1 and dated by the newest run.
    lines = gzip.decompress(data).decode("ascii").splitlines()
    header = json.loads(lines[0])
    assert header["created_utc"] == "2026-12-01T11:00:00Z" or header["created_utc"] >= \
        "2026-12-01"
    assert header["prev_sha256"] is None and header["seq"] == 1
    assert "schema_migrations" not in header["tables"]


def test_a_large_export_is_split_into_a_chain(tmp_path: Path) -> None:
    cache = _make_cache(tmp_path)
    c = db.connect(cache)
    _obs(c, "r1", 3000)
    c.commit()
    c.close()
    w = record.init(_rec(tmp_path), cache, split_bytes=4_000)
    assert len(w.files) > 2
    chain = record.load_chain(_rec(tmp_path))
    assert [b.seq for b in chain] == list(range(1, len(w.files) + 1))
    assert sum(b.header["tables"]["observations"]["inserted"] for b in chain) == 3005
    assert _same(cache, _rebuild(tmp_path))


# --------------------------------------------------------------------------
# commit
# --------------------------------------------------------------------------


def test_commit_writes_the_session_and_nothing_when_there_is_nothing(tmp_path: Path) -> None:
    cache = _make_cache(tmp_path)
    record.init(_rec(tmp_path), cache)
    _session(cache, "r2", "2026-12-02")
    w = record.commit(_rec(tmp_path), cache, "daily")
    assert len(w.files) == 1
    tables = w.files[0].header["tables"]
    assert tables["observations"] == {**tables["observations"], "inserted": 3, "updated": 0}
    assert (tables["runs"]["inserted"], tables["runs"]["updated"]) == (1, 1)
    assert (tables["fx"]["inserted"], tables["fx"]["updated"]) == (0, 1)
    assert w.files[0].header["prev_sha256"] == record.load_chain(_rec(tmp_path))[0].sha256
    assert _same(cache, _rebuild(tmp_path))
    again = record.commit(_rec(tmp_path), cache, "daily")
    assert again.files == []
    assert len(_batches(tmp_path)) == 2


def test_the_overwritten_fx_rate_is_still_in_the_record(tmp_path: Path) -> None:
    """The database kept only the restated rate; the record keeps both, in order."""
    cache = _make_cache(tmp_path)
    record.init(_rec(tmp_path), cache)
    _session(cache, "r2", "2026-12-02")
    record.commit(_rec(tmp_path), cache, "daily")
    seen = []
    for path in _batches(tmp_path):
        _, rows = record.read_rows(path)
        seen += [(r["op"], r["v"][1]) for r in rows if r["t"] == "fx"]
    assert seen == [("i", 1.0894), ("u", 1.0907)]


def test_commit_refuses_a_row_deleted_from_the_cache(tmp_path: Path) -> None:
    cache = _make_cache(tmp_path)
    record.init(_rec(tmp_path), cache)
    _session(cache, "r2", "2026-12-02")
    c = db.connect(cache)
    c.execute("DELETE FROM constituents WHERE date = '2026-12-01'")  # no trigger guards it
    c.commit()
    c.close()
    with pytest.raises(RecordError, match="lacks 1 row.*never deleted"):
        record.commit(_rec(tmp_path), cache, "daily")
    assert len(_batches(tmp_path)) == 1


def test_commit_refuses_an_edit_to_an_append_only_table(tmp_path: Path) -> None:
    cache = _make_cache(tmp_path)
    record.init(_rec(tmp_path), cache)
    c = db.connect(cache)
    c.execute("DROP TRIGGER obs_no_update")
    c.execute("UPDATE observations SET price_usd_per_gpu_hr = 9.99 WHERE id = 1")
    c.commit()
    c.close()
    with pytest.raises(RecordError, match="observations rowid 1.*append-only"):
        record.commit(_rec(tmp_path), cache, "daily")
    assert len(_batches(tmp_path)) == 1


def test_commit_refuses_when_the_record_moved_since_the_cache_was_built(
    tmp_path: Path,
) -> None:
    cache = _make_cache(tmp_path)
    record.init(_rec(tmp_path), cache)
    other = tmp_path / "other" / "eucri.db"
    other.parent.mkdir()
    record.build(_rec(tmp_path), other)
    record.write_state(other, [b.sha256 for b in record.load_chain(_rec(tmp_path))])
    _session(other, "elsewhere", "2026-12-02")
    record.commit(_rec(tmp_path), other, "daily")
    _session(cache, "r2", "2026-12-02")
    with pytest.raises(RecordError, match="record sync"):
        record.commit(_rec(tmp_path), cache, "daily")


# --------------------------------------------------------------------------
# tampering
# --------------------------------------------------------------------------


def _three(tmp_path: Path) -> tuple[Path, list[Path]]:
    cache = _make_cache(tmp_path)
    record.init(_rec(tmp_path), cache)
    for i, day in enumerate(("2026-12-02", "2026-12-03"), start=2):
        _session(cache, f"r{i}", day)
        record.commit(_rec(tmp_path), cache, "daily", created_utc=f"{day}T11:15:00Z")
    files = _batches(tmp_path)
    assert len(files) == 3
    return cache, files


def _flip(path: Path, offset: int) -> None:
    data = bytearray(path.read_bytes())
    data[offset] ^= 0x01
    path.write_bytes(bytes(data))


def test_an_altered_byte_in_an_earlier_batch_breaks_the_next_link(tmp_path: Path) -> None:
    _, files = _three(tmp_path)
    _flip(files[0], len(files[0].read_bytes()) // 2)
    # A small batch fails its own CRC when its header is read; a large one is caught by
    # the next batch's link. Either way the error names the batch.
    with pytest.raises(RecordError, match=r"000001.*damaged|000002.*prev_sha256.*altered"):
        record.load_chain(_rec(tmp_path))


@pytest.mark.parametrize("where", ["data", "mtime", "os", "crc"])
def test_an_altered_byte_in_the_last_batch_is_caught(tmp_path: Path, where: str) -> None:
    """No later link covers the last batch, so the file must prove itself: a canonical
    header (gzip's CRC does not cover it), and a stream that inflates and checks."""
    _, files = _three(tmp_path)
    size = len(files[-1].read_bytes())
    _flip(files[-1], {"data": size // 2, "mtime": 4, "os": 9, "crc": size - 6}[where])
    with pytest.raises(RecordError, match="gzip header|damaged|parse|not a row"):
        _rebuild(tmp_path)


@pytest.mark.parametrize("tail", [b"\x00", b"junk", "member"])
def test_bytes_after_the_stream_are_refused(tmp_path: Path, tail: bytes | str) -> None:
    """Python's gzip quietly accepts trailing NULs and reads a second member as more rows."""
    _, files = _three(tmp_path)
    data = files[-1].read_bytes()
    extra = gzip.compress(b'{"t":"fx"}\n', mtime=0) if tail == "member" else tail
    files[-1].write_bytes(data + extra)  # type: ignore[operator]
    with pytest.raises(RecordError, match="after the end"):
        _rebuild(tmp_path)


def test_a_removed_batch_is_named(tmp_path: Path) -> None:
    _, files = _three(tmp_path)
    files[1].unlink()
    with pytest.raises(RecordError, match="batch 2 is missing"):
        record.load_chain(_rec(tmp_path))


def test_reordered_batches_are_refused(tmp_path: Path) -> None:
    _, files = _three(tmp_path)
    a, b = files[1], files[2]
    tmp = a.with_name("swap")
    a.rename(tmp)
    b.rename(b.with_name(a.name.replace("000002", "000003", 1)))
    tmp.rename(tmp.with_name(b.name.replace("000003", "000002", 1)))
    with pytest.raises(RecordError, match="seq|created_utc|prev_sha256"):
        record.load_chain(_rec(tmp_path))


def test_a_stray_file_name_is_refused(tmp_path: Path) -> None:
    _, files = _three(tmp_path)
    shutil.copy(files[1], files[1].with_name("000002-copy.jsonl.gz"))
    with pytest.raises(RecordError, match="not a batch name"):
        record.load_chain(_rec(tmp_path))


def _forge(tmp_path: Path, rows: list[record.Row], counts: dict[str, tuple[int, int]],
           cache: Path) -> None:
    """Append a batch that chains correctly but carries the given rows."""
    chain = record.load_chain(_rec(tmp_path))
    with _ro(cache) as c:
        tables = record._tables(c)
        migrations = record._migrations(c)
    files = record._write_batches(_rec(tmp_path), chain[-1], tables, migrations, rows,
                                  "forged", "2026-12-09T11:00:00Z", record.SPLIT_BYTES)
    # The writer counts what it writes; a forger can claim other counts.
    if counts:
        path = files[0].path
        header, body = record.read_rows(path)
        for t, (i, u) in counts.items():
            header["tables"][t].update(inserted=i, updated=u)
        with open(path, "wb") as fh:
            out = record._Writer(fh)
            out.write(json.dumps(header, separators=(",", ":")).encode() + b"\n")
            for r in body:
                out.write(record._encode_row(r["t"], r["op"], r["rowid"], r["v"]))
            out.close()


def test_an_update_to_observations_in_the_record_is_corrupt(tmp_path: Path) -> None:
    cache, _ = _three(tmp_path)
    with _ro(cache) as c:
        row = c.execute("SELECT * FROM observations WHERE id = 1").fetchone()
    forged = ("observations", "u", 1, (*row[:7], 0.01, *row[8:]))
    _forge(tmp_path, [forged], {}, cache)
    with pytest.raises(RecordError, match="observations, which is append-only"):
        _rebuild(tmp_path)


def test_an_insert_over_an_existing_rowid_is_refused(tmp_path: Path) -> None:
    cache, _ = _three(tmp_path)
    with _ro(cache) as c:
        row = c.execute("SELECT * FROM fx WHERE rowid = 1").fetchone()
    _forge(tmp_path, [("fx", "i", 1, ("2026-12-09", *row[1:]))], {}, cache)
    with pytest.raises(RecordError, match="fx refused a row"):
        _rebuild(tmp_path)


def test_a_value_json_has_but_sqlite_does_not_is_refused(tmp_path: Path) -> None:
    """A forged `true` would otherwise load as the integer 1."""
    cache, _ = _three(tmp_path)
    _forge(tmp_path, [("fx", "i", 99, ("2026-12-09", True, "ECB"))], {}, cache)
    with pytest.raises(RecordError, match="True is not a SQLite value"):
        _rebuild(tmp_path)


def test_header_counts_must_match_the_rows(tmp_path: Path) -> None:
    cache, _ = _three(tmp_path)
    _forge(tmp_path, [("fx", "i", 99, ("2026-12-09", 1.1, "ECB"))], {"fx": (2, 0)}, cache)
    with pytest.raises(RecordError, match="header says fx inserted 2"):
        _rebuild(tmp_path)


def test_a_row_pointing_at_a_missing_run_fails_the_build(tmp_path: Path) -> None:
    cache, _ = _three(tmp_path)
    with _ro(cache) as c:
        row = c.execute("SELECT * FROM observations WHERE id = 1").fetchone()
    _forge(tmp_path, [("observations", "i", 999, (999, "no-such-run", *row[2:]))], {}, cache)
    with pytest.raises(RecordError, match="missing parent"):
        _rebuild(tmp_path)


def test_a_table_no_migration_creates_cannot_enter_the_record(tmp_path: Path) -> None:
    cache = _make_cache(tmp_path)
    c = db.connect(cache)
    c.execute("CREATE TABLE scratch (x TEXT)")
    c.execute("INSERT INTO scratch VALUES ('kept by hand')")
    c.commit()
    c.close()
    with pytest.raises(RecordError, match="scratch"):
        record.init(_rec(tmp_path), cache)
    assert _batches(tmp_path) == []


# --------------------------------------------------------------------------
# migrations
# --------------------------------------------------------------------------


def test_a_migration_after_the_bootstrap_is_replayed_where_it_happened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Another workstream adds 0014 while the record exists; nothing here names it."""
    cache = _make_cache(tmp_path)
    record.init(_rec(tmp_path), cache)
    original = db._migration_files
    extra = (9999, "9999_test_extra.sql",
             "ALTER TABLE constituents ADD COLUMN note TEXT;\n"
             "CREATE TABLE extra (id INTEGER PRIMARY KEY, blob BLOB, x REAL);")
    monkeypatch.setattr(db, "_migration_files", lambda: [*original(), extra])
    _session(cache, "r2", "2026-12-02")
    c = db.connect(cache)
    c.execute("UPDATE constituents SET note = 'new column' WHERE date = '2026-12-02'")
    c.execute("INSERT INTO extra (blob, x) VALUES (?, ?)", (b"\x01\x02", float("inf")))
    c.commit()
    c.close()
    w = record.commit(_rec(tmp_path), cache, "daily")
    header = w.files[0].header
    assert "9999_test_extra.sql" in header["migrations"]
    assert "9999_test_extra.sql" not in record.load_chain(_rec(tmp_path))[0].header["migrations"]
    assert header["tables"]["constituents"]["columns"][-1] == "note"
    assert _same(cache, _rebuild(tmp_path))

    monkeypatch.setattr(db, "_migration_files", original)
    with pytest.raises(RecordError, match="9999_test_extra.sql.*does not have"):
        _rebuild(tmp_path, "without.db")


# --------------------------------------------------------------------------
# sync
# --------------------------------------------------------------------------


def test_sync_builds_a_missing_cache(tmp_path: Path) -> None:
    cache = _make_cache(tmp_path)
    record.init(_rec(tmp_path), cache)
    keep = tmp_path / "kept.db"
    shutil.copy(cache, keep)
    cache.unlink()
    s = record.sync(_rec(tmp_path), cache)
    assert s.action == "built" and _same(cache, keep)
    assert record.read_state(cache) == [b.sha256 for b in record.load_chain(_rec(tmp_path))]
    assert record.sync(_rec(tmp_path), cache).action == "current"


def test_sync_keeps_a_session_not_yet_committed(tmp_path: Path) -> None:
    cache = _make_cache(tmp_path)
    record.init(_rec(tmp_path), cache)
    _session(cache, "r2", "2026-12-02")
    before = _snapshot(cache)
    s = record.sync(_rec(tmp_path), cache)
    assert s.action == "kept" and "+3" in s.message
    assert _snapshot(cache) == before


def test_sync_brings_a_clean_cache_up_to_a_record_that_moved(tmp_path: Path) -> None:
    cache = _make_cache(tmp_path)
    record.init(_rec(tmp_path), cache)
    other = tmp_path / "other" / "eucri.db"
    other.parent.mkdir()
    record.sync(_rec(tmp_path), other)
    _session(other, "elsewhere", "2026-12-02")
    record.commit(_rec(tmp_path), other, "daily")
    s = record.sync(_rec(tmp_path), cache)
    assert s.action == "rebuilt"
    assert _same(cache, other)


def test_sync_refuses_to_drop_a_session_when_the_record_moved(tmp_path: Path) -> None:
    """A stale local database after `git pull`: both sides have rows the other lacks."""
    cache = _make_cache(tmp_path)
    record.init(_rec(tmp_path), cache)
    other = tmp_path / "other" / "eucri.db"
    other.parent.mkdir()
    record.sync(_rec(tmp_path), other)
    _session(other, "elsewhere", "2026-12-02")
    record.commit(_rec(tmp_path), other, "daily")
    _session(cache, "mine", "2026-12-02")
    before = _snapshot(cache)
    with pytest.raises(RecordError, match="refused.*batch.*not built from.*lose those rows"):
        record.sync(_rec(tmp_path), cache)
    assert _snapshot(cache) == before


def test_sync_refuses_a_changed_cache_it_knows_nothing_about(tmp_path: Path) -> None:
    """Without the state file a row the cache changed cannot be told from one a newer
    batch changed, so a cache that differs from the record is left alone and refused."""
    cache = _make_cache(tmp_path)
    record.init(_rec(tmp_path), cache)
    (cache.parent / record.STATE_NAME).unlink()
    assert record.sync(_rec(tmp_path), cache).action == "current"
    (cache.parent / record.STATE_NAME).unlink()
    _session(cache, "r2", "2026-12-02")
    before = _snapshot(cache)
    with pytest.raises(RecordError, match=r"refused.*no \.record-cache\.json"):
        record.sync(_rec(tmp_path), cache)
    assert _snapshot(cache) == before


def test_sync_replaces_a_cache_older_than_the_record(tmp_path: Path) -> None:
    """At the cutover a `git reset` puts the old tracked database back over the cache.
    It holds nothing the record does not, so replacing it loses nothing."""
    cache = _make_cache(tmp_path)
    old = tmp_path / "old.db"
    shutil.copy(cache, old)
    record.init(_rec(tmp_path), cache)
    _session(cache, "r2", "2026-12-02")
    record.commit(_rec(tmp_path), cache, "daily")
    good = tmp_path / "good.db"
    shutil.copy(cache, good)
    shutil.copy(old, cache)
    s = record.sync(_rec(tmp_path), cache)
    assert s.action == "rebuilt" and "batch 1 of 2" in s.message
    assert _same(cache, good)

    # One edit to the old copy and it is no longer the record at any point: refused.
    shutil.copy(old, cache)
    c = db.connect(cache)
    c.execute("UPDATE runs SET notes = 'edited' WHERE run_id = 'r1'")
    c.commit()
    c.close()
    with pytest.raises(RecordError, match="refused"):
        record.sync(_rec(tmp_path), cache)


def test_a_batch_lost_to_a_reset_is_kept_and_written_again(tmp_path: Path) -> None:
    """The push-race retry resets to main, which deletes the batch just written. The cache
    still holds those rows; sync keeps them and the next commit writes them again."""
    cache = _make_cache(tmp_path)
    record.init(_rec(tmp_path), cache)
    _session(cache, "r2", "2026-12-02")
    lost = record.commit(_rec(tmp_path), cache, "daily").files[0]
    lost.path.unlink()
    assert record.sync(_rec(tmp_path), cache).action == "kept"
    again = record.commit(_rec(tmp_path), cache, "daily").files[0]
    _, a = record.read_rows(again.path)
    assert lost.header["tables"] == again.header["tables"]
    assert len(list(a)) == sum(t["inserted"] + t["updated"] for t in lost.header["tables"].values())
    assert _same(cache, _rebuild(tmp_path))


def test_sync_starts_the_record_from_a_database_outside_git(tmp_path: Path) -> None:
    cache = _make_cache(tmp_path)
    s = record.sync(_rec(tmp_path), cache)
    assert s.action == "initialised" and len(_batches(tmp_path)) == 1


def test_sync_will_not_start_a_record_from_an_untracked_database(tmp_path: Path) -> None:
    if shutil.which("git") is None:
        pytest.skip("no git")
    cache = _make_cache(tmp_path)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    with pytest.raises(RecordError, match="not tracked by git"):
        record.sync(_rec(tmp_path), cache)
    subprocess.run(["git", "-C", str(tmp_path), "add", "data/eucri.db"], check=True)
    assert record.sync(_rec(tmp_path), cache).action == "initialised"


# --------------------------------------------------------------------------
# restore and extract
# --------------------------------------------------------------------------


def test_restore_puts_back_only_an_extension_of_the_record(tmp_path: Path) -> None:
    cache, files = _three(tmp_path)
    saved = tmp_path / "saved"
    shutil.copytree(_rec(tmp_path), saved)
    files[-1].unlink()
    put = record.restore(saved, _rec(tmp_path))
    assert put == [files[-1]] and len(_batches(tmp_path)) == 3

    # main moved on: its batch 3 is not this run's batch 3.
    files[-1].unlink()
    other = tmp_path / "other" / "eucri.db"
    other.parent.mkdir()
    record.sync(_rec(tmp_path), other)
    _session(other, "elsewhere", "2026-12-04")
    theirs = record.commit(_rec(tmp_path), other, "daily",
                           created_utc="2026-12-04T11:16:00Z").files[0]
    with pytest.raises(RecordError, match="2 batches claim seq 3"):
        record.restore(saved, _rec(tmp_path))
    assert _batches(tmp_path)[-1] == theirs.path and len(_batches(tmp_path)) == 3


def test_restore_refuses_a_file_that_differs(tmp_path: Path) -> None:
    _, files = _three(tmp_path)
    saved = tmp_path / "saved"
    shutil.copytree(_rec(tmp_path), saved)
    _flip(saved / files[0].relative_to(_rec(tmp_path)), 20)
    with pytest.raises(RecordError, match="differs from the saved copy"):
        record.restore(saved, _rec(tmp_path))


def test_extract_writes_an_unchained_file_of_one_session(tmp_path: Path) -> None:
    cache = _make_cache(tmp_path)
    base = tmp_path / "base.db"
    shutil.copy(cache, base)
    _session(cache, "lost", "2026-12-02", n=4)
    out = tmp_path / "recovered" / "lost.jsonl.gz"
    w = record.extract(cache, base, out, "recovered, not applied: test")
    header, rows = record.read_rows(out)
    assert header["status"] == "recovered, not applied" and header["seq"] is None
    got = list(rows)
    assert sum(1 for r in got if r["t"] == "observations") == 4
    assert {r["op"] for r in got if r["t"] == "fx"} == {"u"}
    assert w.diff is not None and w.diff.pending == len(got)
    stray = _rec(tmp_path) / "2026" / out.name
    stray.parent.mkdir(parents=True)
    shutil.copy(out, stray)
    with pytest.raises(RecordError):
        record.load_chain(_rec(tmp_path))


def test_the_cli_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from tci import run

    cache = _make_cache(tmp_path)
    args = ["--db", str(cache), "--record", str(_rec(tmp_path))]
    assert run.main(["record", "init", *args]) == 0
    assert run.main(["record", "verify", *args]) == 0
    _session(cache, "r2", "2026-12-02")
    assert run.main(["record", "verify", *args]) == 1
    assert "+3" in capsys.readouterr().out
    assert run.main(["record", "commit", "--label", "daily", *args]) == 0
    assert run.main(["record", "verify", *args]) == 0
    _flip(_batches(tmp_path)[0], 200)
    assert run.main(["record", "verify", *args]) == 1
