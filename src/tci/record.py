# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mark Rusch
"""The record is a log of batch files in data/record/; data/eucri.db is built from it.

WHY. GitHub refuses any file of 104,857,600 bytes or more, and the record used to be one
SQLite file that every daily run rewrote whole. From 27 October to 5 November 2026 that
file was over the limit, every daily push was refused, and ten sessions were lost: a
collector reports today's price, so a past day cannot be collected again. Migration 0013
bought five weeks by moving the intraday tables out. On 4 December the file was 97.9 MB
again and growing 1.2 to 1.5 MB a session. Each commit also stored a fresh 94 MB blob in
history to record about 28 KB of new prices.

So the record is now a sequence of files, `data/record/<YYYY>/<seq>-<stamp>.jsonl.gz`,
each holding the rows one commit added or changed, never rewritten. A session adds one
file of a few hundred kilobytes. data/eucri.db is gitignored and rebuilt from the files,
the way data/intraday.db is rebuilt from data/intraday/: the log is the record.

WHAT A BATCH HOLDS. Line 1 is the header:

  {"format":"tci-record/1","seq":n,"created_utc":T,"prev_sha256":H|null,"label":L,
   "git_sha":G,"migrations":[...],"migrations_utc":{name:T},
   "tables":{table:{"columns":[...],"inserted":n,"updated":n}}}

`prev_sha256` is the sha256 of the previous file's bytes, so changing, dropping or
reordering any batch breaks every link after it. `migrations` are those applied in the
database when the batch was written; a build applies them before the batch's rows, so a
row is always loaded into the schema it was written from. `migrations_utc` keeps the
times `schema_migrations` recorded, which the build would otherwise replace with its own.
Then one row per line, tables in name order and rowids ascending:

  {"t":table,"op":"i"|"u","rowid":n,"v":[values in the header's column order]}

`i` inserts a row at that rowid; `u` replaces every column of an existing row (runs,
fx and overlay_power are updated in place by the code that writes them). A BLOB is
written {"b64":...} and a non-finite float {"float":"inf"}; JSON has neither. Python's
json writes a float with repr(), which round-trips exactly, and every commit proves it by
digest. The gzip stream is written by hand with a fixed header (no name, mtime 0), so the
same rows always give the same bytes, and a reader refuses any other header, a second
gzip member or trailing bytes, all of which Python's gzip module would quietly accept.

WHAT NOTHING MAY DO. Change or lose a stored row. `commit` replays the record into a
scratch database and diffs the cache against it by rowid: a rowid the record holds and the
cache lacks is a deletion and is refused; a changed row in a table whose triggers refuse
UPDATE (observations, daily_index, weight_sets and the rest) is a corrupt cache and is
refused. After writing, it applies the new file, read back from disk, to the replay and
requires every table's digest to equal the cache's, or removes the file. `build` refuses a
`u` aimed at such a table for the same reason. `sync` never replaces a cache that holds a
row the record does not.

`schema_migrations` and sqlite's own tables are not in the record: the build runs the
migrations itself. Nothing here names a table or a column, so a migration that adds one
needs no change here; a table no migration creates cannot be rebuilt and is refused.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import struct
import subprocess
import tempfile
import time
import zlib
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any

from tci import db

log = logging.getLogger("tci.record")

FORMAT = "tci-record/1"
REPO_ROOT = Path(__file__).resolve().parents[2]
RECORD_DIR = REPO_ROOT / "data" / "record"
STATE_NAME = ".record-cache.json"
STATE_FORMAT = "tci-record-cache/1"

# `init` starts a new file past this many compressed bytes. GitHub warns at 50 MB and
# refuses at 100 MB; the daily workflow fails any batch over 50 MB as a backstop.
SPLIT_BYTES = 40_000_000

# gzip magic, deflate, no flags, mtime 0, "maximum compression", OS unknown: exactly what
# Python's gzip writes at level 9 with mtime=0 and no name. Fixed, so equal rows give
# equal bytes, and checked on read: gzip does not cover these ten bytes with its CRC.
_GZIP_HEADER = b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x02\xff"
_NAME_RE = re.compile(r"^(\d{6})-(\d{8}T\d{6}Z)\.jsonl\.gz$")
_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
_CHUNK = 1 << 20
_FLUSH_ROWS = 5000

# The DDL db.migrate uses, so a rebuilt sqlite_master is identical to the cache's.
_SCHEMA_MIGRATIONS_DDL = (
    "CREATE TABLE IF NOT EXISTS schema_migrations "
    "(id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, applied_utc TEXT NOT NULL)"
)

Row = tuple[str, str, int, Sequence[Any]]  # (table, op, rowid, values)


class RecordError(RuntimeError):
    """The record or the cache is not what it must be. Never repaired, always reported."""


# ==========================================================================
# encoding
# ==========================================================================


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _special(value: Any) -> Any:
    if isinstance(value, bytes):
        return {"b64": base64.b64encode(value).decode("ascii")}
    if isinstance(value, float) and value != value:  # pragma: no cover - sqlite stores NaN as NULL
        raise RecordError("a NaN reached the record; SQLite cannot store one")
    if isinstance(value, float) and value in (float("inf"), float("-inf")):
        return {"float": "inf" if value > 0 else "-inf"}
    return value


def _encode_row(table: str, op: str, rowid: int, values: Sequence[Any]) -> bytes:
    obj = {"t": table, "op": op, "rowid": rowid, "v": list(values)}
    try:
        text = json.dumps(obj, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError):
        obj["v"] = [_special(v) for v in values]
        text = json.dumps(obj, separators=(",", ":"), allow_nan=False)
    return text.encode("ascii") + b"\n"


def _decode_value(value: Any, where: str) -> Any:
    if isinstance(value, dict):
        if set(value) == {"b64"} and isinstance(value["b64"], str):
            return base64.b64decode(value["b64"], validate=True)
        if set(value) == {"float"} and value["float"] in ("inf", "-inf"):
            return float(value["float"])
        raise RecordError(f"{where}: unknown encoded value {value!r}")
    if isinstance(value, list | bool):
        # The writer never emits either; true would otherwise load as the integer 1.
        raise RecordError(f"{where}: {value!r} is not a SQLite value")
    return value


def _refuse_constant(name: str) -> Any:
    raise ValueError(f"non-standard JSON constant {name}")


def _digest_default(value: Any) -> Any:
    if isinstance(value, bytes):
        return {"b64": base64.b64encode(value).decode("ascii")}
    raise TypeError(f"unexpected value of type {type(value).__name__}")


def _canonical(row: Sequence[Any]) -> str:
    # Injective over SQLite values: repr() for floats (exact), ints without a point, so
    # 1 and 1.0 differ, strings quoted and escaped to ASCII. Stable across Python versions,
    # unlike repr() of a string, whose escaping follows the Unicode tables.
    return json.dumps(list(row), separators=(",", ":"), default=_digest_default)


# ==========================================================================
# the files
# ==========================================================================


@dataclass(frozen=True)
class BatchFile:
    path: Path
    seq: int
    sha256: str
    header: dict[str, Any]

    @property
    def name(self) -> str:
        return f"{self.path.parent.name}/{self.path.name}"


def _compact(utc: str) -> str:
    return utc.replace("-", "").replace(":", "")


def _now_utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _lines(data: bytes, where: str) -> Iterator[bytes]:
    """Every line of one batch file, refusing anything but one canonical gzip member."""
    if data[:10] != _GZIP_HEADER:
        raise RecordError(f"{where}: not a batch file this code wrote (gzip header "
                          f"{data[:10].hex()}, expected {_GZIP_HEADER.hex()})")
    inflate = zlib.decompressobj(wbits=31)
    pending = b""
    for start in range(0, len(data), _CHUNK):
        try:
            out = inflate.decompress(data[start:start + _CHUNK])
        except zlib.error as exc:
            raise RecordError(f"{where}: damaged ({exc})") from exc
        if inflate.unused_data:
            raise RecordError(f"{where}: {len(inflate.unused_data)} bytes after the end of "
                              "the compressed stream")
        pending += out
        *complete, pending = pending.split(b"\n")
        yield from complete
    if not inflate.eof:
        raise RecordError(f"{where}: truncated (the compressed stream does not end)")
    if pending:
        raise RecordError(f"{where}: the last line has no newline")


def _header(data: bytes, where: str) -> dict[str, Any]:
    if data[:10] != _GZIP_HEADER:
        raise RecordError(f"{where}: not a batch file this code wrote (gzip header "
                          f"{data[:10].hex()})")
    inflate = zlib.decompressobj(wbits=31)
    out = b""
    for start in range(0, len(data), 1 << 16):
        try:
            out += inflate.decompress(data[start:start + (1 << 16)])
        except zlib.error as exc:
            raise RecordError(f"{where}: damaged ({exc})") from exc
        if b"\n" in out or inflate.eof:
            break
    first = out.split(b"\n", 1)[0]
    try:
        header = json.loads(first, parse_constant=_refuse_constant)
    except ValueError as exc:
        raise RecordError(f"{where}: the header does not parse ({exc})") from exc
    if not isinstance(header, dict):
        raise RecordError(f"{where}: the header is not an object")
    return header


def load_chain(record_dir: Path) -> list[BatchFile]:
    """Every batch in seq order, after checking names, headers and the sha256 links.

    Reads each file's bytes and its header line, not its rows; `build` checks the rows.
    """
    if not record_dir.exists():
        return []
    found: dict[int, list[Path]] = {}
    for path in sorted(record_dir.rglob("*.jsonl.gz")):
        m = _NAME_RE.match(path.name)
        rel = path.relative_to(record_dir)
        if (m is None or path.parent.parent != record_dir
                or path.parent.name != m.group(2)[:4]):
            raise RecordError(f"{rel}: not a batch name (expected YYYY/NNNNNN-"
                              "YYYYMMDDTHHMMSSZ.jsonl.gz, the year matching the stamp)")
        found.setdefault(int(m.group(1)), []).append(path)
    for seq, paths in found.items():
        if len(paths) > 1:
            names = ", ".join(str(p.relative_to(record_dir)) for p in paths)
            raise RecordError(f"{len(paths)} batches claim seq {seq}: {names}")
    chain: list[BatchFile] = []
    prev: BatchFile | None = None
    for position, seq in enumerate(sorted(found), start=1):
        path = found[seq][0]
        where = str(path.relative_to(record_dir))
        if seq != position:
            raise RecordError(
                f"batch {position} is missing: the record goes from "
                f"{prev.name if prev else 'nothing'} to {where}")
        data = path.read_bytes()
        header = _header(data, where)
        stamp = _NAME_RE.match(path.name).group(2)  # type: ignore[union-attr]
        if header.get("format") != FORMAT:
            raise RecordError(f"{where}: format {header.get('format')!r}, expected {FORMAT}")
        if header.get("seq") != seq:
            raise RecordError(f"{where}: the header says seq {header.get('seq')!r}, "
                              f"the name says {seq}")
        created = header.get("created_utc")
        if not isinstance(created, str) or not _UTC_RE.match(created) \
                or _compact(created) != stamp:
            raise RecordError(f"{where}: created_utc {created!r} does not match the name")
        expected = prev.sha256 if prev else None
        if header.get("prev_sha256") != expected:
            raise RecordError(
                f"{where}: prev_sha256 is {header.get('prev_sha256')!r} but "
                + (f"{prev.name} hashes to {expected}: that batch, or one before it, was "
                   "altered or replaced" if prev else "it is the first batch (null)"))
        for key in ("migrations", "tables"):
            if key not in header:
                raise RecordError(f"{where}: the header has no {key!r}")
        prev = BatchFile(path, seq, hashlib.sha256(data).hexdigest(), header)
        chain.append(prev)
    return chain


class _Writer:
    """One gzip member written by hand: the fixed header, raw deflate, CRC32 and size."""

    def __init__(self, fh: IO[bytes]) -> None:
        self.fh = fh
        self.sha = hashlib.sha256()
        self.deflate = zlib.compressobj(9, zlib.DEFLATED, -zlib.MAX_WBITS, zlib.DEF_MEM_LEVEL, 0)
        self.crc = 0
        self.size = 0
        self._put(_GZIP_HEADER)

    def _put(self, data: bytes) -> None:
        if data:
            self.fh.write(data)
            self.sha.update(data)

    def write(self, data: bytes) -> None:
        self.crc = zlib.crc32(data, self.crc)
        self.size += len(data)
        self._put(self.deflate.compress(data))

    def close(self) -> str:
        self._put(self.deflate.flush())
        self._put(struct.pack("<II", self.crc & 0xFFFFFFFF, self.size & 0xFFFFFFFF))
        return self.sha.hexdigest()


# ==========================================================================
# schema
# ==========================================================================


@dataclass(frozen=True)
class _Table:
    name: str
    columns: tuple[str, ...]
    alias: int | None  # index of the INTEGER PRIMARY KEY that is the rowid, if any
    protected: bool  # a trigger refuses UPDATE

    @property
    def insert_sql(self) -> str:
        cols = ", ".join(_q(c) for c in self.columns)
        marks = ", ".join("?" for _ in self.columns)
        if self.alias is not None:
            return f"INSERT INTO {_q(self.name)} ({cols}) VALUES ({marks})"
        return f"INSERT INTO {_q(self.name)} (rowid, {cols}) VALUES (?, {marks})"

    @property
    def update_sql(self) -> str:
        sets = ", ".join(f"{_q(c)} = ?" for c in self.columns)
        return f"UPDATE {_q(self.name)} SET {sets} WHERE rowid = ?"

    @property
    def select_sql(self) -> str:
        cols = ", ".join(_q(c) for c in self.columns)
        return f"SELECT rowid, {cols} FROM {_q(self.name)} ORDER BY rowid"


def _tables(conn: sqlite3.Connection) -> dict[str, _Table]:
    """The tables the record holds, read from the schema rather than named here."""
    rows = conn.execute(
        "SELECT name, sql FROM sqlite_master WHERE type = 'table'"
        " AND name NOT LIKE 'sqlite\\_%' ESCAPE '\\' ORDER BY name"
    ).fetchall()
    protected = set()
    for tbl, sql in conn.execute(
        "SELECT tbl_name, sql FROM sqlite_master WHERE type = 'trigger'"
    ):
        text = re.sub(r"\s+", " ", (sql or "").upper())
        if "BEFORE UPDATE" in text and "RAISE(ABORT" in text.replace("RAISE (", "RAISE("):
            protected.add(tbl)
    out: dict[str, _Table] = {}
    for name, sql in rows:
        if name == "schema_migrations":
            continue
        text = (sql or "").upper()
        if text.startswith("CREATE VIRTUAL") or re.search(r"\bWITHOUT\s+ROWID\b", text):
            raise RecordError(f"table {name} has no rowid; the record addresses rows by "
                              "rowid and cannot hold it")
        cols = tuple(r[1] for r in conn.execute(f"PRAGMA table_xinfo({_q(name)})")
                     if r[6] == 0)  # generated and hidden columns are derived, not stored
        if any(c.lower() in ("rowid", "_rowid_", "oid") for c in cols):
            raise RecordError(f"table {name} has a column named like the rowid")
        rid = conn.execute(f"SELECT rowid FROM {_q(name)} LIMIT 0").description[0][0]
        out[name] = _Table(name, cols, cols.index(rid) if rid in cols else None,
                           name in protected)
    return out


def _migrations(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    """(name, applied_utc) in the order applied; empty for a database never migrated."""
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table'"
                    " AND name = 'schema_migrations'").fetchone() is None:
        return []
    return [(r[0], r[1]) for r in
            conn.execute("SELECT name, applied_utc FROM schema_migrations ORDER BY id")]


def _code_migrations() -> dict[str, tuple[int, str]]:
    # db.py applies a migration and records it in one transaction; the record must apply
    # it exactly the same way, so it uses the same function rather than a copy of it.
    return {name: (number, sql) for number, name, sql in db._migration_files()}


def digests(conn: sqlite3.Connection) -> dict[str, tuple[int, str]]:
    """Per-table content digests: (rows, sha256) over rowid and every value with its type.

    `(schema)` covers sqlite_master's text and `(migrations)` the names applied. The time
    a migration was applied is left out on purpose: a build applies the migrations no
    batch has recorded yet at its own time.
    """
    out: dict[str, tuple[int, str]] = {}
    h = hashlib.sha256()
    n = 0
    for row in conn.execute("SELECT type, name, tbl_name, sql FROM sqlite_master"
                            " WHERE name NOT LIKE 'sqlite\\_stat%' ESCAPE '\\'"
                            " ORDER BY type, name"):
        h.update(_canonical(row).encode("ascii") + b"\n")
        n += 1
    out["(schema)"] = (n, h.hexdigest())
    names = [m for m, _ in _migrations(conn)]
    out["(migrations)"] = (len(names), hashlib.sha256(
        json.dumps(names).encode("ascii")).hexdigest())
    for table in _tables(conn).values():
        h = hashlib.sha256(json.dumps([table.name, table.columns]).encode("ascii") + b"\n")
        n = 0
        for row in conn.execute(table.select_sql):
            h.update(_canonical(row).encode("ascii") + b"\n")
            n += 1
        out[table.name] = (n, h.hexdigest())
    return out


def _connect_ro(path: Path) -> sqlite3.Connection:
    if not path.exists():
        raise RecordError(f"{path} does not exist")
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


@contextmanager
def _reading(path: Path) -> Iterator[sqlite3.Connection]:
    # sqlite3's own context manager ends a transaction and leaves the file open.
    conn = _connect_ro(path)
    try:
        yield conn
    finally:
        conn.close()


# ==========================================================================
# replay
# ==========================================================================


class _Replay:
    """A scratch database the record is applied to, batch by batch."""

    def __init__(self, path: Path) -> None:
        for p in (path, path.with_name(path.name + "-journal")):
            p.unlink(missing_ok=True)
        self.path = path
        self.conn = sqlite3.connect(path, isolation_level=None)
        self.conn.execute("PRAGMA foreign_keys = OFF")
        self.conn.execute("PRAGMA journal_mode = MEMORY")
        self.conn.execute("PRAGMA synchronous = OFF")
        self.conn.execute(_SCHEMA_MIGRATIONS_DDL)
        self.code = _code_migrations()
        self.applied: dict[str, str] = {}

    def migrate(self, names: Iterable[str], when: dict[str, str] | None = None,
                where: str = "") -> None:
        wanted = [n for n in set(names) if n not in self.applied]
        unknown = sorted(n for n in wanted if n not in self.code)
        if unknown:
            raise RecordError(f"{where or 'the record'} was written after migration(s) "
                              f"{', '.join(unknown)}, which this code does not have")
        for name in sorted(wanted, key=lambda n: self.code[n][0]):
            number, sql = self.code[name]
            db._apply_migration(self.conn, number, name, sql)
            stamp = (when or {}).get(name)
            if isinstance(stamp, str) and _UTC_RE.match(stamp):
                self.conn.execute("UPDATE schema_migrations SET applied_utc = ? WHERE name = ?",
                                  (stamp, name))
            self.applied[name] = self.conn.execute(
                "SELECT applied_utc FROM schema_migrations WHERE name = ?", (name,)
            ).fetchone()[0]

    def apply(self, batch: BatchFile) -> dict[str, dict[str, int]]:
        header, where = batch.header, batch.name
        if not isinstance(header.get("migrations"), list) \
                or not isinstance(header.get("tables"), dict):
            raise RecordError(f"{where}: malformed header")
        self.migrate(header["migrations"], header.get("migrations_utc"), where)
        tables = _tables(self.conn)
        declared: dict[str, Any] = header["tables"]
        if set(declared) != set(tables):
            raise RecordError(
                f"{where}: the header lists tables {sorted(declared)}, the rebuilt schema "
                f"has {sorted(tables)}")
        for name, spec in declared.items():
            if not isinstance(spec, dict) or tuple(spec.get("columns", ())) \
                    != tables[name].columns:
                raise RecordError(
                    f"{where}: {name} was written with columns "
                    f"{spec.get('columns') if isinstance(spec, dict) else spec}, the "
                    f"rebuilt schema has {list(tables[name].columns)}")
        counts = {name: {"inserted": 0, "updated": 0} for name in tables}
        data = batch.path.read_bytes()
        if hashlib.sha256(data).hexdigest() != batch.sha256:
            raise RecordError(f"{where}: changed on disk while the record was being read")
        lines = _lines(data, where)
        next(lines, None)  # the header, already parsed
        self.conn.execute("BEGIN")
        try:
            self._rows(lines, tables, counts, where)
            for name, spec in declared.items():
                got = counts[name]
                if got["inserted"] != spec.get("inserted") or \
                        got["updated"] != spec.get("updated"):
                    raise RecordError(
                        f"{where}: the header says {name} inserted {spec.get('inserted')} and "
                        f"updated {spec.get('updated')}; the file holds {got['inserted']} "
                        f"and {got['updated']}")
            self.conn.execute("COMMIT")
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        return counts

    def _rows(self, lines: Iterator[bytes], tables: dict[str, _Table],
              counts: dict[str, dict[str, int]], where: str) -> None:
        last: tuple[str, int] | None = None
        group: tuple[str, str] | None = None
        params: list[Sequence[Any]] = []

        def flush() -> None:
            if not params or group is None:
                return
            table = tables[group[0]]
            try:
                if group[1] == "i":
                    self.conn.executemany(table.insert_sql, params)
                else:
                    cur = self.conn.executemany(table.update_sql, params)
                    if cur.rowcount != len(params):
                        raise RecordError(
                            f"{where}: {len(params) - cur.rowcount} update(s) to {table.name} "
                            "name a rowid the record never inserted")
            except sqlite3.IntegrityError as exc:
                raise RecordError(f"{where}: {table.name} refused a row ({exc}); an insert "
                                  "names a rowid the record already holds, or breaks a "
                                  "constraint") from exc
            params.clear()

        for lineno, line in enumerate(lines, start=2):
            at = f"{where} line {lineno}"
            try:
                obj = json.loads(line, parse_constant=_refuse_constant)
            except ValueError as exc:
                raise RecordError(f"{at}: does not parse ({exc})") from exc
            if not isinstance(obj, dict) or set(obj) != {"t", "op", "rowid", "v"}:
                raise RecordError(f"{at}: not a row")
            name, op, rowid, values = obj["t"], obj["op"], obj["rowid"], obj["v"]
            table = tables.get(name) if isinstance(name, str) else None
            if table is None:
                raise RecordError(f"{at}: table {name!r} is not in the header")
            if op not in ("i", "u") or type(rowid) is not int or not isinstance(values, list):
                raise RecordError(f"{at}: not a row")
            if len(values) != len(table.columns):
                raise RecordError(f"{at}: {len(values)} values for {len(table.columns)} columns")
            key = (name, rowid)
            if last is not None and key <= last:
                raise RecordError(f"{at}: out of order ({name} rowid {rowid} after "
                                  f"{last[0]} rowid {last[1]})")
            last = key
            if any(isinstance(v, dict | list | bool) for v in values):
                values = [_decode_value(v, at) for v in values]
            if op == "u" and table.protected:
                raise RecordError(
                    f"{at}: updates rowid {rowid} of {name}, which is append-only (its "
                    "triggers refuse UPDATE); the record is corrupt")
            if table.alias is not None and (type(values[table.alias]) is not int
                                            or values[table.alias] != rowid):
                raise RecordError(f"{at}: rowid {rowid} but {table.columns[table.alias]} "
                                  f"{values[table.alias]!r}")
            counts[name]["inserted" if op == "i" else "updated"] += 1
            if group != (name, op) or len(params) >= _FLUSH_ROWS:
                flush()
                group = (name, op)
            if op == "u":
                params.append((*values, rowid))
            elif table.alias is not None:
                params.append(values)
            else:
                params.append((rowid, *values))
        flush()

    def check_foreign_keys(self) -> None:
        broken = self.conn.execute("PRAGMA foreign_key_check").fetchall()
        if broken:
            first = broken[0]
            raise RecordError(f"{len(broken)} row(s) reference a missing parent; the first "
                              f"is {first[0]} rowid {first[1]} -> {first[2]}")

    def close(self) -> None:
        self.conn.execute("PRAGMA journal_mode = DELETE")
        self.conn.close()


def _fsync(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


# ==========================================================================
# build, diff, write
# ==========================================================================


@dataclass
class Built:
    batches: int
    rows: int
    seconds: float


def build(record_dir: Path, target: Path) -> Built:
    """A database at `target` (which must not exist) from every batch, then the code's
    remaining migrations. Written beside the target and renamed into place at the end."""
    if target.exists():
        raise RecordError(f"{target} exists; `record build` writes only a new file "
                          "(`record sync` updates a cache)")
    t0 = time.monotonic()
    chain = load_chain(record_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".building")
    rp = _Replay(tmp)
    try:
        rows = _replay_all(rp, chain)
        rp.migrate(rp.code)
        rp.check_foreign_keys()
        rp.close()
        _fsync(tmp)
        os.replace(tmp, target)
    except BaseException:
        rp.conn.close()
        tmp.unlink(missing_ok=True)
        raise
    return Built(len(chain), rows, time.monotonic() - t0)


def _replay_all(rp: _Replay, chain: Sequence[BatchFile]) -> int:
    rows = 0
    for batch in chain:
        counts = rp.apply(batch)
        rows += sum(c["inserted"] + c["updated"] for c in counts.values())
    return rows


@dataclass
class Diff:
    """The cache against a replay of the record, by rowid."""

    rows: list[Row] = field(default_factory=list)  # i and u, in record order
    inserted: dict[str, int] = field(default_factory=dict)
    updated: dict[str, int] = field(default_factory=dict)
    missing: dict[str, list[int]] = field(default_factory=dict)  # in the record, not the cache
    protected_updates: dict[str, list[int]] = field(default_factory=dict)

    @property
    def pending(self) -> int:
        return sum(self.inserted.values()) + sum(self.updated.values())

    @property
    def n_missing(self) -> int:
        return sum(len(v) for v in self.missing.values())

    def summary(self) -> str:
        parts = []
        for name in sorted(set(self.inserted) | set(self.updated) | set(self.missing)):
            bits = []
            if self.inserted.get(name):
                bits.append(f"+{self.inserted[name]:,}")
            if self.updated.get(name):
                bits.append(f"~{self.updated[name]:,}")
            if self.missing.get(name):
                bits.append(f"-{len(self.missing[name]):,} missing")
            parts.append(f"{name} {' '.join(bits)}")
        return "; ".join(parts) or "no differences"


def diff(cache: sqlite3.Connection, replay: sqlite3.Connection) -> Diff:
    """What the cache holds that the replay does not, and the reverse. Exact: 1 and 1.0
    are different values, so a value that changed only its type is a change."""
    tc, tr = _tables(cache), _tables(replay)
    out = Diff()
    for name in sorted(set(tc) | set(tr)):
        if name not in tr:
            raise RecordError(f"table {name} is in the cache but no migration creates it; the "
                              "record could not rebuild it")
        if name not in tc:
            raise RecordError(f"table {name} is missing from the cache; it is behind the "
                              "record's migrations")
        if tc[name].columns != tr[name].columns:
            raise RecordError(f"{name} has columns {list(tc[name].columns)} in the cache and "
                              f"{list(tr[name].columns)} in the record")
        table = tc[name]
        # Protected if either side says so: a cache whose trigger was dropped to make an
        # edit is exactly the cache this must catch.
        protected = table.protected or tr[name].protected
        ci = iter(cache.execute(table.select_sql))
        ri = iter(replay.execute(table.select_sql))
        a, b = next(ci, None), next(ri, None)
        ins = upd = 0
        while a is not None or b is not None:
            if b is None or (a is not None and a[0] < b[0]):
                out.rows.append((name, "i", a[0], a[1:]))  # type: ignore[index]
                ins += 1
                a = next(ci, None)
            elif a is None or b[0] < a[0]:
                out.missing.setdefault(name, []).append(b[0])
                b = next(ri, None)
            else:
                if a != b or any(type(x) is not type(y) for x, y in zip(a, b, strict=True)):
                    out.rows.append((name, "u", a[0], a[1:]))
                    upd += 1
                    if protected:
                        out.protected_updates.setdefault(name, []).append(a[0])
                a, b = next(ci, None), next(ri, None)
        if ins:
            out.inserted[name] = ins
        if upd:
            out.updated[name] = upd
    return out


@dataclass
class Written:
    files: list[BatchFile]
    seconds: dict[str, float]
    diff: Diff | None = None

    @property
    def size(self) -> int:
        return sum(f.path.stat().st_size for f in self.files)


def _write_batches(
    record_dir: Path,
    prev: BatchFile | None,
    tables: dict[str, _Table],
    migrations: list[tuple[str, str]],
    rows: Iterable[Row],
    label: str,
    created_utc: str,
    split_bytes: int,
) -> list[BatchFile]:
    """Write `rows` as one or more consecutive batches, splitting past `split_bytes`.

    The header is the first line but its counts are only known at the end, so each
    batch's rows are spooled uncompressed first. Where to split is judged with a fast
    level-1 deflate, which compresses worse than the level-9 file, so a batch ends up
    smaller than the limit rather than over it.
    """
    segments: list[tuple[Any, dict[str, dict[str, int]]]] = []

    def new_segment() -> tuple[Any, dict[str, dict[str, int]], Any]:
        spool = tempfile.SpooledTemporaryFile(max_size=64 << 20)  # noqa: SIM115
        counts = {n: {"inserted": 0, "updated": 0} for n in tables}
        segments.append((spool, counts))
        return spool, counts, zlib.compressobj(1, zlib.DEFLATED, -zlib.MAX_WBITS)

    # deflate holds its output back until a block fills, so the estimate is flushed
    # every so often; at 1 MB of input that costs nothing measurable.
    every = max(4096, min(_CHUNK, split_bytes // 4))
    spool, counts, estimate = new_segment()
    estimated = n_rows = since = 0
    for table, op, rowid, values in rows:
        line = _encode_row(table, op, rowid, values)
        if n_rows and estimated > split_bytes:
            spool, counts, estimate = new_segment()
            estimated = n_rows = since = 0
        spool.write(line)
        estimated += len(estimate.compress(line))
        since += len(line)
        if since >= every:
            estimated += len(estimate.flush(zlib.Z_SYNC_FLUSH))
            since = 0
        counts[table]["inserted" if op == "i" else "updated"] += 1
        n_rows += 1

    written: list[BatchFile] = []
    year = created_utc[:4]
    (record_dir / year).mkdir(parents=True, exist_ok=True)
    try:
        for spool, counts in segments:
            seq = (prev.seq if prev else 0) + 1
            path = record_dir / year / f"{seq:06d}-{_compact(created_utc)}.jsonl.gz"
            header = {
                "format": FORMAT,
                "seq": seq,
                "created_utc": created_utc,
                "prev_sha256": prev.sha256 if prev else None,
                "label": label,
                "git_sha": db.code_sha(),
                "migrations": [name for name, _ in migrations],
                "migrations_utc": dict(migrations),
                "tables": {n: {"columns": list(tables[n].columns), **counts[n]}
                           for n in sorted(tables)},
            }
            tmp = path.with_name(path.name + ".tmp")
            with open(tmp, "wb") as fh:
                out = _Writer(fh)
                out.write(json.dumps(header, separators=(",", ":")).encode("ascii") + b"\n")
                spool.seek(0)
                while chunk := spool.read(_CHUNK):
                    out.write(chunk)
                sha = out.close()
                fh.flush()
                os.fsync(fh.fileno())
            if path.exists():
                tmp.unlink()
                raise RecordError(f"{path} already exists")
            os.replace(tmp, path)
            prev = BatchFile(path, seq, sha, header)
            written.append(prev)
    except BaseException:
        for f in written:
            f.path.unlink(missing_ok=True)
        raise
    finally:
        for spool, _ in segments:
            spool.close()
    return written


def _all_rows(conn: sqlite3.Connection, tables: dict[str, _Table]) -> Iterator[Row]:
    for name in sorted(tables):
        for row in conn.execute(tables[name].select_sql):
            yield name, "i", row[0], row[1:]


def _verify_written(rp: _Replay, files: Sequence[BatchFile], cache: sqlite3.Connection,
                    record_dir: Path, want_chain: Sequence[str]) -> None:
    """Apply the new files, read back from disk, and require the cache's digests."""
    chain = load_chain(record_dir)
    if [b.sha256 for b in chain] != list(want_chain):
        raise RecordError("the record on disk is not the chain just written")
    for f in files:
        rp.apply(next(b for b in chain if b.sha256 == f.sha256))
    rp.check_foreign_keys()
    mine, theirs = digests(rp.conn), digests(cache)
    bad = sorted(k for k in set(mine) | set(theirs) if mine.get(k) != theirs.get(k))
    if bad:
        raise RecordError("a replay of the record including the new batch does not equal "
                          f"the cache in: {', '.join(bad)}")


def _bootstrap_time(conn: sqlite3.Connection) -> str:
    """When the bootstrap is dated: the newest run it holds, so one database always gives
    the same bytes. Falls back to the last migration, then to the epoch."""
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    candidates: list[str] = []
    if "runs" in names:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(runs)")}
        for col in ("started_utc", "finished_utc"):
            if col in cols:
                v = conn.execute(f"SELECT MAX({col}) FROM runs").fetchone()[0]
                if isinstance(v, str) and _UTC_RE.match(v):
                    candidates.append(v)
    if not candidates:
        candidates = [t for _, t in _migrations(conn) if _UTC_RE.match(t)]
    return max(candidates) if candidates else "1970-01-01T00:00:00Z"


# ==========================================================================
# the cache's state
# ==========================================================================


def _state_path(cache: Path) -> Path:
    return cache.parent / STATE_NAME


def read_state(cache: Path) -> list[str] | None:
    """The chain of batch sha256s the cache was last known to contain, or None."""
    path = _state_path(cache)
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(obj, dict) or obj.get("format") != STATE_FORMAT \
            or obj.get("db") != cache.name or not isinstance(obj.get("chain"), list):
        return None
    return [str(s) for s in obj["chain"]]


def write_state(cache: Path, chain: Sequence[str]) -> None:
    path = _state_path(cache)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({
        "format": STATE_FORMAT,
        "db": cache.name,
        "last_sha256": chain[-1] if chain else None,
        "batches": len(chain),
        "chain": list(chain),
        "written_utc": _now_utc(),
    }, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _is_prefix(short: Sequence[str], long: Sequence[str]) -> bool:
    return len(short) <= len(long) and list(long[:len(short)]) == list(short)


def _replace_cache(new: Path, cache: Path) -> None:
    # A -wal file left beside the old cache would be replayed into the new one by the
    # next connection, so the sidecars go first. Callers only get here once the old
    # cache is known to hold nothing the record does not.
    for suffix in ("-wal", "-shm"):
        cache.with_name(cache.name + suffix).unlink(missing_ok=True)
    _fsync(new)
    os.replace(new, cache)


# ==========================================================================
# commands
# ==========================================================================


def _comparable(chain: Sequence[BatchFile], cache: Path, work: Path) -> tuple[_Replay, Path]:
    """Replay the record, and bring the replay and (a copy of) the cache to the same
    migrations, so they can be compared table by table."""
    with _reading(cache) as conn:
        have = [m for m, _ in _migrations(conn)]
    code = _code_migrations()
    unknown = [m for m in have if m not in code]
    if unknown:
        raise RecordError(f"the cache was migrated by code this checkout does not have "
                          f"({', '.join(unknown)})")
    rp = _Replay(work / "replay.db")
    _replay_all(rp, chain)
    target = set(have) | set(rp.applied)
    rp.migrate(target)
    view = cache
    behind = sorted(target - set(have), key=lambda n: code[n][0])
    if behind:
        view = work / "cache-view.db"
        src = _connect_ro(cache)
        dst = sqlite3.connect(view)
        src.backup(dst)
        src.close()
        dst.execute("PRAGMA foreign_keys = OFF")
        for name in behind:
            db._apply_migration(dst, code[name][0], name, code[name][1])
        dst.close()
    return rp, view


def commit(record_dir: Path, cache: Path, label: str,
           split_bytes: int = SPLIT_BYTES, created_utc: str | None = None) -> Written:
    """Write what the cache holds beyond the record as a new batch. Nothing if equal."""
    t = {"start": time.monotonic()}
    chain = load_chain(record_dir)
    if not chain:
        raise RecordError("the record has no batches; `record init` (or `record sync`, at "
                          "the cutover) starts it")
    shas = [b.sha256 for b in chain]
    state = read_state(cache)
    if state is None or not _is_prefix(shas, state):
        raise RecordError(
            "the record is not the one the cache was built from (or there is no "
            f"{STATE_NAME}); run `record sync` first, which refuses rather than lose a row")
    with tempfile.TemporaryDirectory(prefix="tci-record-") as tmp:
        rp, view = _comparable(chain, cache, Path(tmp))
        try:
            if view != cache:
                raise RecordError("the record has migrations the cache does not; run "
                                  "`record sync` first")
            t["replay"] = time.monotonic()
            with _reading(cache) as conn:
                d = diff(conn, rp.conn)
                t["diff"] = time.monotonic()
                if d.missing:
                    first = next(iter(d.missing.items()))
                    raise RecordError(
                        f"the cache lacks {d.n_missing} row(s) the record holds (first: "
                        f"{first[0]} rowid {first[1][0]}); a row is never deleted, so "
                        "nothing was written")
                if d.protected_updates:
                    first = next(iter(d.protected_updates.items()))
                    raise RecordError(
                        f"the cache changed {first[0]} rowid {first[1][0]}, which its "
                        "triggers make append-only; the cache is corrupt and nothing was "
                        "written")
                if not d.rows:
                    write_state(cache, shas)
                    return Written([], _seconds(t), d)
                tables = _tables(conn)
                files = _write_batches(record_dir, chain[-1], tables, _migrations(conn),
                                       d.rows, label, created_utc or _now_utc(), split_bytes)
                t["write"] = time.monotonic()
                try:
                    _verify_written(rp, files, conn, record_dir,
                                    shas + [f.sha256 for f in files])
                except BaseException:
                    for f in files:
                        f.path.unlink(missing_ok=True)
                    raise
                t["verify"] = time.monotonic()
        finally:
            rp.conn.close()
    write_state(cache, shas + [f.sha256 for f in files])
    return Written(files, _seconds(t), d)


def init(record_dir: Path, cache: Path, label: str = "init",
         split_bytes: int = SPLIT_BYTES) -> Written:
    """Export the whole cache as the first batch (or batches). Only into an empty record."""
    t = {"start": time.monotonic()}
    if load_chain(record_dir):
        raise RecordError("the record already has batches; `record init` only starts one")
    with _reading(cache) as conn:
        migrations = _migrations(conn)
        unknown = [m for m, _ in migrations if m not in _code_migrations()]
        if unknown:
            raise RecordError(f"the database was migrated by code this checkout does not have "
                              f"({', '.join(unknown)})")
        tables = _tables(conn)
        files = _write_batches(record_dir, None, tables, migrations, _all_rows(conn, tables),
                               label, _bootstrap_time(conn), split_bytes)
        t["write"] = time.monotonic()
        try:
            with tempfile.TemporaryDirectory(prefix="tci-record-") as tmp:
                rp = _Replay(Path(tmp) / "replay.db")
                try:
                    _verify_written(rp, files, conn, record_dir, [f.sha256 for f in files])
                finally:
                    rp.conn.close()
        except BaseException:
            for f in files:
                f.path.unlink(missing_ok=True)
            raise
        t["verify"] = time.monotonic()
    write_state(cache, [f.sha256 for f in files])
    return Written(files, _seconds(t))


def _seconds(t: dict[str, float]) -> dict[str, float]:
    keys = list(t)
    out = {k: t[k] - t[p] for p, k in zip(keys, keys[1:], strict=False)}
    out["total"] = time.monotonic() - t["start"]
    return out


def _git_tracked(path: Path) -> bool | None:
    """True/False if git can say whether `path` is tracked; None outside a checkout."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(path.parent), "ls-files", "--error-unmatch", "--", path.name],
            capture_output=True, text=True, timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode == 0:
        return True
    return None if "not a git repository" in proc.stderr else False


@dataclass
class Synced:
    action: str  # built | rebuilt | current | kept | initialised | empty
    message: str
    written: Written | None = None


def sync(record_dir: Path, cache: Path) -> Synced:
    """Make the cache hold the record, never at the cost of a row only the cache holds.

    The cache is compared with the record as it stood when the cache was last built or
    committed from (the state file names those batches), not with the record as it is
    now: against a record that moved on, a row a newer batch updated looks exactly like
    a row the cache changed.

    - no batches yet, and data/eucri.db is tracked by git: this is the cutover; `init`.
    - no cache: build one.
    - the cache holds nothing beyond that base: rebuild it if the record has moved on or
      the cache lacks rows (an older copy put back), otherwise leave it alone.
    - the cache holds rows beyond its base and the record has not moved: a session not
      yet committed (or a batch a `git reset` removed). Keep it; `commit` writes it.
    - anything else: refuse. Replacing the cache would lose its rows, and the two cannot
      be merged by rowid, because the record's new rows took the same rowids.
    """
    chain = load_chain(record_dir)
    if not chain:
        if not cache.exists():
            return Synced("empty", "the record is empty and there is no database to start "
                          "it from")
        tracked = _git_tracked(cache)
        if tracked is False:
            raise RecordError(
                f"{record_dir} has no batches and {cache.name} is not tracked by git; "
                "starting a record from an untracked file is not done implicitly. "
                "`record init` does it on purpose.")
        w = init(record_dir, cache)
        return Synced("initialised", f"started the record from {cache.name}: "
                      f"{len(w.files)} batch(es), {w.size:,} bytes", w)
    shas = [b.sha256 for b in chain]
    if not cache.exists():
        built = build(record_dir, cache)
        write_state(cache, shas)
        return Synced("built", f"built {cache.name} from {built.batches} batch(es), "
                      f"{built.rows:,} rows, in {built.seconds:.1f}s")
    state = read_state(cache)
    # Without a state file, assume the cache was built from the whole record: then a
    # row it changed is indistinguishable from one the record changed, and it is refused.
    base = len(shas) if state is None else _common(state, shas)
    with tempfile.TemporaryDirectory(prefix="tci-record-", dir=cache.parent) as tmp:
        rp, view = _comparable(chain[:base], cache, Path(tmp))
        try:
            with _reading(view) as conn:
                d = diff(conn, rp.conn)
        finally:
            rp.conn.close()
        if d.protected_updates:
            name, rowids = next(iter(d.protected_updates.items()))
            raise RecordError(f"refused: {cache.name} changed {name} rowid {rowids[0]}, which "
                              "is append-only; the cache is corrupt. Move it aside and sync "
                              "again.")
        older = _older_copy(chain[:base], cache, Path(tmp)) \
            if d.pending and d.n_missing else None
        if older is not None or (d.pending == 0 and (d.n_missing or base < len(chain))):
            fresh = Path(tmp) / "fresh.db"
            built = build(record_dir, fresh)
            _replace_cache(fresh, cache)
            write_state(cache, shas)
            if older is not None:
                why = (f"it was exactly the record as of batch {older} of {len(chain)}, an "
                       "older copy")
            else:
                why = f"{len(chain) - base} batch(es) were new to it" + (
                    f", and it lacked {d.n_missing:,} row(s) of its own base"
                    if d.n_missing else "")
            return Synced("rebuilt", f"rebuilt {cache.name} from {built.batches} batch(es) in "
                          f"{built.seconds:.1f}s: {why}; it held nothing the record does not")
    if d.pending == 0:
        write_state(cache, shas)
        return Synced("current", f"{cache.name} holds the record ({len(chain)} batch(es))")
    if d.n_missing == 0 and state is not None and base == len(chain):
        write_state(cache, shas)
        return Synced("kept", f"kept {cache.name}: it holds {d.pending:,} row(s) not yet in "
                      f"the record ({d.summary()}); `record commit` writes them")
    why = (f"there is no {STATE_NAME} to say what it was built from" if state is None
           else f"the record has {len(chain) - base} batch(es) it was not built from"
           if base < len(chain) else f"it lacks {d.n_missing:,} row(s) the record holds")
    raise RecordError(
        f"refused: {cache.name} holds {d.pending:,} row(s) the record does not, and {why} "
        f"({d.summary()}). Replacing it would lose those rows. Keep a copy, then either "
        "commit them from the checkout they belong to or move the file aside and sync again.")


def _older_copy(chain: Sequence[BatchFile], cache: Path, work: Path) -> int | None:
    """j if the cache is exactly the record as of batch j, else None.

    At the cutover, the daily job's push-race retry runs `git reset --hard` onto a main
    that still tracks data/eucri.db, which puts the morning's database back over the
    cache. Against the record that copy both lacks the session's rows and holds older
    values of the rows the session updated, which is also what a cache with its own
    edits looks like. Only an exact match with an earlier state of the record tells them
    apart. Tables only grow, so the row counts in the batch headers find the candidate.
    """
    with _reading(cache) as conn:
        have = {n: conn.execute(f"SELECT COUNT(*) FROM {_q(n)}").fetchone()[0]
                for n in _tables(conn)}
    totals: dict[str, int] = {}
    candidates = []
    for j, batch in enumerate(chain, start=1):
        for name, spec in batch.header["tables"].items():
            totals[name] = totals.get(name, 0) + int(spec.get("inserted", 0))
        if {n: c for n, c in totals.items() if c} == {n: c for n, c in have.items() if c}:
            candidates.append(j)
    for j in reversed(candidates[-3:]):
        sub = work / f"older-{j}"
        sub.mkdir()
        rp, view = _comparable(chain[:j], cache, sub)
        try:
            with _reading(view) as conn:
                d = diff(conn, rp.conn)
        finally:
            rp.conn.close()
        if d.pending == 0 and d.n_missing == 0:
            return j
    return None


def _common(a: Sequence[str], b: Sequence[str]) -> int:
    n = 0
    for x, y in zip(a, b, strict=False):
        if x != y:
            break
        n += 1
    return n


@dataclass
class Verified:
    batches: int
    rebuilt: dict[str, tuple[int, str]]
    cache: dict[str, tuple[int, str]] | None
    diff: Diff | None
    seconds: float

    @property
    def ok(self) -> bool:
        return self.cache is None or self.cache == self.rebuilt


def verify(record_dir: Path, cache: Path | None) -> Verified:
    """Check the chain, rebuild from scratch, and compare with the cache if there is one."""
    t0 = time.monotonic()
    chain = load_chain(record_dir)
    with tempfile.TemporaryDirectory(prefix="tci-record-") as tmp:
        if cache is None or not cache.exists():
            target = Path(tmp) / "rebuilt.db"
            build(record_dir, target)
            with _reading(target) as conn:
                return Verified(len(chain), digests(conn), None, None, time.monotonic() - t0)
        rp, view = _comparable(chain, cache, Path(tmp))
        try:
            rp.check_foreign_keys()
            rebuilt = digests(rp.conn)
            with _reading(view) as conn:
                theirs = digests(conn)
                d = diff(conn, rp.conn) if theirs != rebuilt else None
        finally:
            rp.conn.close()
    return Verified(len(chain), rebuilt, theirs, d, time.monotonic() - t0)


def restore(saved: Path, record_dir: Path) -> list[Path]:
    """Put back batch files saved before `git reset`, refusing anything but an extension.

    The daily job's push can lose a race to the hourly job, and the retry resets to the
    new main, which removes the batch this run just wrote. Every file main already has
    must be byte-identical to the saved one, and the result must verify as one chain;
    otherwise main's record moved on underneath this run, and nothing is put back.
    """
    put: list[Path] = []
    for src in sorted(saved.rglob("*.jsonl.gz")):
        dest = record_dir / src.relative_to(saved)
        if dest.exists():
            if dest.read_bytes() != src.read_bytes():
                raise RecordError(f"{dest} differs from the saved copy; refusing to overwrite")
            continue
        put.append(dest)
    copied: list[Path] = []
    try:
        for dest in put:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(saved / dest.relative_to(record_dir), dest)
            copied.append(dest)
        load_chain(record_dir)
    except BaseException:
        for dest in copied:
            dest.unlink(missing_ok=True)
        raise
    return put


def extract(source: Path, base: Path, out: Path, note: str) -> Written:
    """The rows `source` holds beyond `base`, as one batch that is never chained.

    For a session that was computed and never committed (the 2 December run): `source` is
    the database the run left as an artifact, `base` the committed database it started
    from. The file goes outside data/record/ and its header says it was not applied: its
    rowids are the artifact's, which the record may since have given to other rows.
    """
    with _reading(source) as a, _reading(base) as b:
        if [m for m, _ in _migrations(a)] != [m for m, _ in _migrations(b)]:
            raise RecordError("the two databases are not at the same migrations")
        d = diff(a, b)
        if d.missing:
            raise RecordError(f"{source.name} lacks {d.n_missing} row(s) {base.name} holds; "
                              "it does not descend from it")
        tables = _tables(a)
        counts = {n: {"inserted": d.inserted.get(n, 0), "updated": d.updated.get(n, 0)}
                  for n in sorted(tables)}
        # Dated by the newest run the extracted rows hold, as `init` dates a bootstrap.
        runs = tables.get("runs")
        stamps = [v[i] for t, _, _, v in d.rows if t == "runs" and runs is not None
                  for i, c in enumerate(runs.columns)
                  if c in ("started_utc", "finished_utc")
                  and isinstance(v[i], str) and _UTC_RE.match(v[i])]
        header = {
            "format": FORMAT,
            "status": "recovered, not applied",
            "seq": None,
            "created_utc": max(stamps) if stamps else _bootstrap_time(a),
            "prev_sha256": None,
            "label": note,
            "git_sha": db.code_sha(),
            "migrations": [m for m, _ in _migrations(a)],
            "migrations_utc": dict(_migrations(a)),
            "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "base_sha256": hashlib.sha256(base.read_bytes()).hexdigest(),
            "tables": {n: {"columns": list(tables[n].columns), **counts[n]}
                       for n in sorted(tables)},
        }
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    with open(tmp, "wb") as fh:
        w = _Writer(fh)
        w.write(json.dumps(header, separators=(",", ":")).encode("ascii") + b"\n")
        for row in d.rows:
            w.write(_encode_row(*row))
        sha = w.close()
    os.replace(tmp, out)
    return Written([BatchFile(out, 0, sha, header)], {}, d)


def read_rows(path: Path) -> tuple[dict[str, Any], Iterator[dict[str, Any]]]:
    """A batch file's header and its rows, decoded. For reading, never for applying."""
    data = path.read_bytes()
    lines = _lines(data, path.name)
    header = json.loads(next(lines), parse_constant=_refuse_constant)

    def rows() -> Iterator[dict[str, Any]]:
        for line in lines:
            obj = json.loads(line, parse_constant=_refuse_constant)
            obj["v"] = [_decode_value(v, path.name) for v in obj["v"]]
            yield obj

    return header, rows()


# ==========================================================================
# CLI
# ==========================================================================


def _print_written(w: Written, record_dir: Path, what: str) -> None:
    for f in w.files:
        counts = f.header["tables"]
        moved = {n: c for n, c in counts.items() if c["inserted"] or c["updated"]}
        print(f"{what}: batch {f.seq:06d} -> {f.path.relative_to(record_dir.parent)} "
              f"({f.path.stat().st_size:,} bytes)")
        for name, c in sorted(moved.items()):
            upd = f"  ~{c['updated']:,}" if c["updated"] else ""
            print(f"  {name:<20} +{c['inserted']:,}{upd}")
    secs = ", ".join(f"{k} {v:.1f}s" for k, v in w.seconds.items())
    if secs:
        print(f"  timings: {secs}")


def cli(args: argparse.Namespace) -> int:
    """`tci.run record ...`. Exit 0 done, 1 refused or not verified, 2 could not run."""
    record_dir = Path(args.record) if args.record else RECORD_DIR
    cache = Path(args.db) if args.db else db.DEFAULT_DB_PATH
    try:
        if args.action == "build":
            built = build(record_dir, cache)
            if cache.resolve() == db.DEFAULT_DB_PATH.resolve():
                write_state(cache, [b.sha256 for b in load_chain(record_dir)])
            print(f"built {cache} from {built.batches} batch(es), {built.rows:,} rows, "
                  f"in {built.seconds:.1f}s")
            return 0
        if args.action == "init":
            w = init(record_dir, cache, label=args.label or "init")
            _print_written(w, record_dir, "init")
            return 0
        if args.action == "commit":
            w = commit(record_dir, cache, label=args.label or "commit")
            if not w.files:
                print(f"commit: {cache.name} holds the record; nothing written "
                      f"({w.seconds['total']:.1f}s)")
            else:
                _print_written(w, record_dir, "commit")
            return 0
        if args.action == "sync":
            s = sync(record_dir, cache)
            print(f"sync: {s.message}")
            if s.written:
                _print_written(s.written, record_dir, "init")
            return 0
        if args.action == "verify":
            v = verify(record_dir, cache)
            print(f"chain: {v.batches} batch(es); names, headers and sha256 links verify")
            print(f"rebuilt and compared in {v.seconds:.1f}s")
            for name, (n, sha) in sorted(v.rebuilt.items()):
                state = ""
                if v.cache is not None:
                    state = "MATCH" if v.cache.get(name) == (n, sha) else (
                        f"DIFFERS (cache {v.cache[name][0]:,} rows)" if name in v.cache
                        else "MISSING from cache")
                print(f"  {name:<20} {n:>9,}  {sha[:16]}  {state}")
            if v.cache is None:
                print(f"no {cache.name} to compare with")
            elif not v.ok:
                print(f"{cache.name} differs from the record: "
                      f"{v.diff.summary() if v.diff else 'schema or migrations differ'}")
            return 0 if v.ok else 1
        if args.action == "restore":
            if not args.saved:
                print("restore needs --from DIR")
                return 2
            put = restore(Path(args.saved), record_dir)
            print(f"restored {len(put)} batch file(s)")
            for p in put:
                print(f"  {p.relative_to(record_dir.parent)}")
            return 0
        if args.action == "extract":
            if not (args.base and args.out):
                print("extract needs --db SOURCE --base BASE --out FILE")
                return 2
            w = extract(cache, Path(args.base), Path(args.out), args.note or "")
            assert w.diff is not None
            print(f"extract: {w.diff.pending:,} row(s) -> {args.out} "
                  f"({Path(args.out).stat().st_size:,} bytes): {w.diff.summary()}")
            return 0
    except RecordError as exc:
        print(f"record {args.action}: {exc}")
        return 1
    except Exception as exc:  # noqa: BLE001 - any failure to run is exit 2, never a pass
        print(f"record {args.action} could not run: {type(exc).__name__}: {exc}")
        return 2
    return 2
