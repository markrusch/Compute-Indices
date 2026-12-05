# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mark Rusch
"""v0.12.0 against the record: the tie rule, the version boundary, and the price index's
glue (seeding from the replay, chaining from stored prints, reproduce, outputs).

Tests that read the committed database open it and only read it; everything that writes
works on the `conn` fixture or an in-memory copy.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from tci import chain, commands, config, db, methodology, reproduce, series_read
from tci.commands import HEADLINE, compute_all_series
from tci.index import compute_print, weighted_median
from tci.normalise import normalise_observations

from .conftest import insert_run

PI = "EU-CRI-H100-PI"
E = "2026-12-09"


# --- the tie rule -----------------------------------------------------------------------


def _nine_november_book() -> list[tuple[float, float]]:
    """The EU H100 book of 9 November 2026 (RunPod out of stock): six equal shares.

    Everything up to Lambda's 2-GPU offer holds exactly half the weight, which a left fold
    reaches as 50.0 while the total sums to 100.00000000000001.
    """
    s = 100 / 6
    book = {
        "digitalocean": [(4.41, 8)], "lambdalabs": [(4.19, 2), (4.09, 4), (3.99, 8)],
        "nebius": [(4.5, 8)], "scaleway": [(3.6954, 2), (3.5647, 4), (3.5352, 8)],
        "seeweb": [(2.1102, 8)], "verda": [(4.9875, g) for g in (2, 4, 8) for _ in range(3)],
    }
    pairs = []
    for offers in book.values():
        cap = float(sum(g for _, g in offers))
        pairs += [(p, s * (g / cap)) for p, g in offers]
    return sorted(pairs)


def test_an_exact_tie_goes_to_the_lower_price_from_0_12_0() -> None:
    pairs = _nine_november_book()
    assert weighted_median(pairs) == 4.41  # one ulp short of half: the upper price
    tol = config.load_factors(for_date=E).aggregation.tie_tolerance
    assert tol == 1e-9
    assert weighted_median(pairs, tol) == 4.19  # the stated rule


def test_the_tolerance_is_zero_under_every_earlier_version() -> None:
    for entry in config.load_succession():
        f = config.load_factors(config_dir=entry.params_dir)
        if entry.version == "0.12.0":
            break
        assert f.aggregation.tie_tolerance == 0.0, entry.version


@pytest.mark.parametrize(
    ("day", "published", "lower"),
    [
        ("2026-09-12", 3.49, 3.25),       # CHANGELOG 0.11.1, found not fixed
        ("2026-09-28", 3.640693, 3.555),
        ("2026-10-10", 3.99, 3.928),
        ("2026-10-08", 3.699475, 3.699475),  # the book Python 3.12's sum() flipped
    ],
)
def test_the_stored_tie_books_take_the_lower_price_under_0_12_0(
        day: str, published: float, lower: float) -> None:
    real = db.connect()
    f = config.load_factors(for_date=day)
    fx = series_read.recorded_fx(real, day)
    obs = normalise_observations(commands._observations_for_date(real, day), f,
                                 fx_eur_usd=fx[0] if fx else None)
    subset = [o for o in obs if o.model_class == f.headline_class]
    pop = f.population_for("headline")
    assert series_read.head_value(real, HEADLINE, day) == published
    assert compute_print(day, HEADLINE, subset, f, fx, population=pop).value_usd == published
    tol = config.load_factors(for_date=E).aggregation.tie_tolerance
    f12 = replace(f, aggregation=replace(f.aggregation, tie_tolerance=tol))
    assert compute_print(day, HEADLINE, subset, f12, fx, population=pop).value_usd == lower


# --- the version boundary ---------------------------------------------------------------


def test_0_12_0_takes_effect_on_9_december_and_nothing_earlier_has_a_chain() -> None:
    assert config.version_for("2026-12-08").version == "0.11.1"
    assert config.version_for(E).version == "0.12.0"
    for entry in config.load_succession()[:-1]:
        assert config.load_factors(config_dir=entry.params_dir).chain is None
    entry = commands.price_index_entry()
    assert entry is not None and entry.version == "0.12.0" and entry.effective_from == E


def test_the_basis_is_retired_in_0_12_0_and_only_there() -> None:
    assert "EU-CRI-H100-BASIS-US" in config.load_factors(for_date="2026-12-08").basis_series
    head = config.load_factors(for_date=E)
    assert "EU-CRI-H100-BASIS-US" not in head.basis_series
    assert set(head.basis_series) == {
        "EU-CRI-H100-SPOTSPREAD", "EU-CRI-H100-SPOTSPREAD-US", "EU-CRI-H100-SPOTSPREAD-GLOBAL"}
    assert "EU-CRI-H100-US" in head.regional_series


def test_the_lock_covers_the_chain_module() -> None:
    assert "src/tci/chain.py" in methodology.HASHED_FILES


def test_the_price_index_is_published_under_its_tci_name() -> None:
    from tci.outputs import site, webdata

    assert site.display_series(PI) == "TCI-CRI-H100-PI"
    assert PI in webdata.ALL_SERIES and PI in site.SERIES_LABEL


def test_0_11_1_sessions_are_untouched_by_the_0_12_0_code() -> None:
    """A date before the effective date computes exactly what it published, and no price
    index print: the 0.12.0 path is selected by date and by nothing else."""
    real = db.connect()
    mem = reproduce._memory_copy(real)
    try:
        day = "2026-12-04"
        compute_all_series(mem, day, correction=True, fx_override=reproduce._recorded_fx(real, day))
        assert series_read.head_print(mem, PI, day) is None
        for series in (HEADLINE, "EU-CRI-H100-7D", "EU-CRI-H100-BASIS-US"):
            assert series_read.head_print(mem, series, day)["methodology_version"] == "0.11.1"
            assert series_read.head_value(mem, series, day) == series_read.head_value(
                real, series, day)
    finally:
        mem.close()
    report = reproduce.reproduce_prints(real, "2026-11-24", "2026-11-28")
    assert report.results and not report.mismatches  # the tie dates keep $4.41


# --- the chain through its effective date, on an invented record ------------------------

SELLERS = {  # provider: (source, tier, [(gpus, native price)], currency)
    "digitalocean": ("digitalocean", "list", [(8, 4.41)], "USD"),
    "lambdalabs": ("gpuhunt", "list", [(2, 4.79), (4, 4.69), (8, 4.59)], "USD"),
    "nebius": ("gpuhunt", "list", [(8, 4.50)], "USD"),
    "runpod": ("runpod", "executable", [(8, 4.39)], "USD"),
    "scaleway": ("scaleway", "list", [(2, 3.3099), (4, 3.19275), (8, 3.16635)], "EUR"),
    "seeweb": ("seeweb", "list", [(8, 1.89)], "EUR"),
    "verda": ("gpuhunt", "list", [(2, 5.56), (4, 5.56), (8, 5.56)], "USD"),
    "vast.ai": ("vast_ai", "executable", [(2, 4.20)], "USD"),
}


def _session(conn: sqlite3.Connection, day: str, fx: float = 1.08,
             changes: dict[str, list[tuple[int, float]]] | None = None,
             absent: tuple[str, ...] = ()) -> None:
    run = insert_run(conn, run_id=f"r-{day}", utc_date=day)
    for provider, (source, tier, products, currency) in SELLERS.items():
        if provider in absent:
            continue
        for gpus, price in (changes or {}).get(provider, products):
            raw = ({"currency": "EUR", "price_native_per_gpu_hr": price}
                   if currency == "EUR" else {})
            usd = price * fx if currency == "EUR" else price
            conn.execute(
                "INSERT INTO observations (run_id, ts_utc, source, provider, gpu_model,"
                " gpu_count, price_usd_per_gpu_hr, region, country, interconnect, tier,"
                " term, raw_json) VALUES (?, ?, ?, ?, 'H100_SXM', ?, ?, NULL, 'NL', NULL,"
                " ?, 'on_demand', ?)",
                (run, f"{day}T11:00:00Z", source, provider, gpus, usd, tier, json.dumps(raw)),
            )
    prev = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
    conn.execute("INSERT OR REPLACE INTO fx (date, eur_usd, source) VALUES (?, ?, 't')",
                 (prev, fx))
    conn.commit()
    compute_all_series(conn, day)


def _value(conn: sqlite3.Connection, series: str, day: str) -> float | None:
    return series_read.head_value(conn, series, day)


def _record(conn: sqlite3.Connection) -> None:
    """Four sessions under 0.11.1, then three under 0.12.0.

    RunPod is out of stock on 8 December and back on the 10th at a new price; Lambda moves
    on the 9th; the euro weakens on the 9th.
    """
    _session(conn, "2026-12-05")
    _session(conn, "2026-12-06")
    _session(conn, "2026-12-07", changes={"verda": [(2, 5.62), (4, 5.62), (8, 5.62)]})
    _session(conn, "2026-12-08", absent=("runpod",))
    _session(conn, "2026-12-09", fx=1.02,
             changes={"lambdalabs": [(2, 4.99), (4, 4.89), (8, 4.79)]}, absent=("runpod",))
    _session(conn, "2026-12-10", fx=1.02, changes={
        "lambdalabs": [(2, 4.99), (4, 4.89), (8, 4.79)], "runpod": [(2, 4.59)]})
    _session(conn, "2026-12-11", fx=1.02, changes={
        "lambdalabs": [(2, 4.99), (4, 4.89), (8, 4.79)], "runpod": [(4, 4.59)]})


def _cons(conn: sqlite3.Connection, day: str) -> dict[str, sqlite3.Row]:
    return {r["provider"]: r for r in series_read.constituents_for(conn, PI, day)}


def test_no_price_index_print_before_the_effective_date(conn: sqlite3.Connection) -> None:
    _record(conn)
    assert [d for d in ("2026-12-05", "2026-12-06", "2026-12-07", "2026-12-08")
            if series_read.head_print(conn, PI, d) is not None] == []


def test_the_first_print_chains_from_the_replayed_sessions(conn: sqlite3.Connection) -> None:
    _record(conn)
    indicative, seed = commands.price_index_replay(conn, E)
    assert [p.date for p in indicative] == ["2026-12-05", "2026-12-06", "2026-12-07",
                                            "2026-12-08"]
    assert indicative[0].value_usd == 100.0 and indicative[0].flags == "base"
    first = series_read.head_print(conn, PI, E)
    assert first["methodology_version"] == "0.12.0" and first["flags"] == ""
    rel = (4.99 / 4.79 * 4.89 / 4.69 * 4.79 / 4.59) ** (1 / 3)
    expected = round(seed.level * rel ** (1 / 6), 6)  # six matched: RunPod is out
    assert first["value_usd"] == pytest.approx(expected, abs=1e-6)
    assert first["n_sources"] == 6 and first["value_eur"] is None


def test_runpods_absence_is_spanned_and_its_change_counted_once(
        conn: sqlite3.Connection) -> None:
    _record(conn)
    rp = _cons(conn, "2026-12-10")["runpod"]
    # Last a constituent on 7 December (indicative); out on the 8th and 9th; back on the
    # 10th at $4.59 on a 2-GPU node against $4.39 on an 8-GPU node: one price, any size.
    assert rp["included"] == 1 and rp["ref_date"] == "2026-12-07"
    assert rp["ref_price_native"] == 4.39 and rp["price_native"] == 4.59
    assert rp["relative"] == pytest.approx(4.59 / 4.39, abs=1e-15)
    assert "single_price" in rp["flags"]
    level_10 = _value(conn, PI, "2026-12-10")
    assert level_10 == round(_value(conn, PI, E) * (4.59 / 4.39) ** (1 / 7), 6)
    assert _value(conn, PI, "2026-12-11") == level_10  # 4-GPU at $4.59: not counted again


def test_eur_sellers_are_compared_in_euros(conn: sqlite3.Connection) -> None:
    _record(conn)
    sc = _cons(conn, E)["scaleway"]
    assert sc["currency"] == "EUR" and sc["relative"] == 1.0
    assert sc["products"] == "2:3.309900/3.309900;4:3.192750/3.192750;8:3.166350/3.166350"
    assert sc["price_usd"] == round(3.19275 * 1.02, 6)  # the USD price fell with the euro
    vast = _cons(conn, E)["vast.ai"]
    assert vast["exclusion_reason"] == "offer_book" and vast["included"] == 0


def test_every_price_index_print_reproduces(conn: sqlite3.Connection) -> None:
    _record(conn)
    report = reproduce.reproduce_prints(conn)
    pi = [r for r in report.results if r.series == PI]
    assert len(pi) == 3 and all(r.status == "MATCH" for r in pi)
    assert not report.mismatches


def test_reproduce_sees_a_changed_audit_column(conn: sqlite3.Connection) -> None:
    """The digest covers the new columns: a stored reference price that differs from the
    recomputation is a mismatch even when the level agrees."""
    _record(conn)
    canon = reproduce.canonical_print(
        series_read.head_print(conn, PI, E), series_read.constituents_for(conn, PI, E))
    rows = [dict(r) for r in series_read.constituents_for(conn, PI, E)]
    rows[0]["ref_price_native"] = (rows[0]["ref_price_native"] or 0) + 0.01
    tampered = reproduce.canonical_print(series_read.head_print(conn, PI, E), rows)
    assert reproduce.digest(canon) != reproduce.digest(tampered)


def test_the_seed_reproduce_passes_is_the_state_the_print_computes(
        conn: sqlite3.Connection) -> None:
    _record(conn)
    _, seed = commands.price_index_replay(conn, E)
    for day in ("2026-12-09", "2026-12-10", "2026-12-11"):
        assert commands.price_index_state(conn, day) == commands.price_index_state(
            conn, day, seed)


def test_later_prints_chain_from_the_record_including_a_correction(
        conn: sqlite3.Connection) -> None:
    _record(conn)
    corrected = series_read.head_print(conn, PI, "2026-12-10")
    stored = commands._stored_chain_print(conn, corrected)
    insert_run(conn, run_id="r-correction", utc_date="2026-12-10")
    commands._store_print(conn, replace(stored, value_usd=200.0), "0.12.0", "r-correction",
                          "correction")
    state = commands.price_index_state(conn, "2026-12-11")
    assert state.level == 200.0 and state.level_date == "2026-12-10"
    compute_all_series(conn, "2026-12-11", correction=True)
    assert _value(conn, PI, "2026-12-11") == 200.0  # nothing moved on the 11th


def test_a_failure_in_the_price_index_costs_that_series_alone(
        conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    _record(conn)

    def broken(*a: object, **k: object) -> None:
        raise ValueError("a malformed session")

    monkeypatch.setattr(chain, "compute_link", broken)
    compute_all_series(conn, "2026-12-11", correction=True)
    head = series_read.head_print(conn, PI, "2026-12-11")
    assert head["value_usd"] is None and "computation_failed" in head["flags"]
    assert _value(conn, HEADLINE, "2026-12-11") is not None
    assert series_read.head_print(conn, "EU-CRI-H100-7D", "2026-12-11") is not None


def test_a_database_without_migration_0014_costs_the_price_index_alone(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    files = db._migration_files()
    monkeypatch.setattr(db, "_migration_files",
                        lambda: [m for m in files if not m[1].startswith("0014")])
    old = db.connect(tmp_path / "old.db")
    db.migrate(old)
    _session(old, "2026-12-08")
    _session(old, E)
    head = series_read.head_print(old, PI, E)
    assert head["value_usd"] is None and "computation_failed" in head["flags"]
    assert _value(old, HEADLINE, E) is not None


def test_effect_prices_an_earlier_date_from_the_replay(conn: sqlite3.Connection) -> None:
    """`effect` forces one version for the date it measures; the replay behind the price
    index still normalises each earlier session under the version live on it."""
    from tci import version_effect

    _record(conn)
    indicative, _ = commands.price_index_replay(conn, E)
    effects = {e.series: e for e in version_effect.compare(conn, "2026-12-08", "0.11.1",
                                                           "0.12.0")}
    assert effects[PI].introduced
    assert effects[PI].after == indicative[-1].value_usd
    assert effects["EU-CRI-H100-BASIS-US"].after_flags == version_effect.Effect.NOT_COMPUTED


# --- outputs --------------------------------------------------------------------------


def test_the_catalogue_carries_definition_base_and_indicative_values(
        conn: sqlite3.Connection, tmp_path: Path) -> None:
    from tci.outputs import webdata

    _record(conn)
    meta = webdata.price_index_meta(conn)
    assert meta is not None
    assert meta["base"] == {"date": "2026-09-22", "value": 100.0}
    assert [p["date"] for p in meta["indicative"]][-1] == "2026-12-08"
    assert all(p["indicative"] is True for p in meta["indicative"])
    webdata.write_series_api(conn, tmp_path, price_index=meta)
    body = json.loads((tmp_path / "series" / f"{PI}.json").read_text())
    assert body["unit"] == "index, base 100 on 2026-09-22"
    assert [p["date"] for p in body["points"]] == ["2026-12-09", "2026-12-10", "2026-12-11"]
    assert all(p["digest"] for p in body["points"])
    assert body["indicative"] == meta["indicative"]
    index = json.loads((tmp_path / "index.json").read_text())
    entry = next(s for s in index["series"] if s["series"] == PI)
    assert entry["base"]["date"] == "2026-09-22" and entry["n_printed"] == 3

    webdata.write_prints(conn, tmp_path / "prints")
    report = reproduce.check_published(conn, prints_dir=tmp_path / "prints",
                                       latest_path=tmp_path / "none.json",
                                       api_series_dir=tmp_path / "series")
    assert report.results and not report.mismatches


def test_the_catalogue_lists_the_price_index_before_its_first_print(
        conn: sqlite3.Connection, tmp_path: Path) -> None:
    from tci.outputs import webdata

    _session(conn, "2026-12-07")
    _session(conn, "2026-12-08")
    meta = webdata.price_index_meta(conn)
    assert meta is not None
    webdata.write_series_api(conn, tmp_path, price_index=meta)
    body = json.loads((tmp_path / "series" / f"{PI}.json").read_text())
    assert body["points"] == [] and len(body["indicative"]) == 2


def test_the_basis_page_says_retired_from_9_december(conn: sqlite3.Connection) -> None:
    from tci.outputs import site

    retired = site._basis_retirement()
    assert retired is not None and retired.effective_from == E
    _record(conn)
    ctx = SimpleNamespace(conn=conn, date="2026-12-11")
    tile = site._basis_tile(ctx, site.BASIS_SERIES, "EU minus US", retired=retired)  # type: ignore[arg-type]
    assert "Retired from" in tile and "Not yet computed" not in tile
    assert series_read.current_print(conn, site.BASIS_SERIES, "2026-12-11") is None
    assert series_read.current_print(conn, site.BASIS_SERIES, "2026-12-08") is not None


def test_a_constituent_cannot_be_edited_or_deleted(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """From 0014 the price index chains from `products` and `currency` in stored rows, so
    an edit would move every later print without a revision. The review of 5 December 2026
    found `constituents` was the one table in that chain with no triggers."""
    import sqlite3 as _sqlite3

    import pytest as _pytest

    from tci import db as _db

    c = _db.connect(tmp_path / "t.db")
    _db.migrate(c)
    c.execute("INSERT INTO runs (run_id, utc_date, source, started_utc, status)"
              " VALUES ('r', '2026-12-09', 'index', '2026-12-09T11:00:00Z', 'ok')")
    c.execute("INSERT INTO daily_index (date, series, revision, value_usd, n_sources,"
              " n_executable, flags, methodology_version, computed_at, run_id) VALUES"
              " ('2026-12-09', 'EU-CRI-H100-PI', 1, 100.0, 5, 0, '', '0.12.0', 'now', 'r')")
    c.execute("INSERT INTO constituents (date, series, revision, provider, source, tier,"
              " price_usd, weight, included, products) VALUES ('2026-12-09',"
              " 'EU-CRI-H100-PI', 1, 'a', 'a', 'list', 4.0, 20.0, 1, '8:4.000000')")
    c.commit()
    with _pytest.raises(_sqlite3.IntegrityError, match="immutable"):
        c.execute("UPDATE constituents SET products = '8:5.000000'")
    with _pytest.raises(_sqlite3.IntegrityError, match="immutable"):
        c.execute("DELETE FROM constituents")
