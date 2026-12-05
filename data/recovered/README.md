# Recovered sessions

Sessions that were collected and computed on a runner, never reached `main`, and survive
only because the daily job uploads its database when a commit does not land. Nothing in
this folder is part of the record. `record build` reads `data/record/` only, and a file
here cannot be moved there: it has no sequence number and no link to the previous batch,
so the chain check refuses it.

## 2026-12-02-run-46868457537.jsonl.gz

The 2 December 2026 daily session: 2,631 rows, all inserts. The headline would have
printed **$4.41/GPU-hr from 7 providers** (EU-CRI-H100, revision 1, methodology 0.11.1).

**Why it was never published.** The run collected and computed normally. Its push was
refused with `cannot lock ref 'refs/heads/main': is at X but expected Y`, because the
hourly intraday job pushed at the same moment. The retry loop treated only `fetch first`
and `non-fast-forward` as a race, so it stopped, and the session was kept as the run's
artifact. The 3 December run started from `main`, which did not have it.

**Where it came from.**

| | |
|---|---|
| GitHub Actions run | 46868457537 (`daily.yml`, 2 December 2026) |
| artifact | `eucri-db-46868457537`, id 15598175628, expires 2 March 2027 |
| artifact zip sha256 | `4a62f3fea14b804c51b8d48c00501bbc4722fad67f01070408be65ec95b5bdeb` |
| `eucri.db` in it, sha256 | `fc9c422df8b85944a5a174385a3338626a16e85781331352fa2dc49e36a58937` |
| the database it started from | `data/eucri.db` at `13ed8a4f` (daily: 2026-12-01), sha256 `da5b08c2b7cf1764514c67808fdfb3aefa6a8c4379ff08d18deceea49a154a1e` |
| this file, sha256 | `1a1c46ac284f16ef0028f3e8ad951431ae572093efa5fdc723db2fa6e141f5f1` |

**What is in it.** Every row the artifact holds that its starting database does not,
compared by rowid and value (`tci.run record extract`). That set is the same, table by
table, as selecting by the run: the 19 `runs` with `utc_date = '2026-12-02'`, their
`observations`, `market_offers` and `term_quotes` (none), `daily_index` and `intake` by
`run_id`, the `constituents` of those prints by `(date, series, revision)`, the
`forward_estimates` computed that day, and the FX and rate rows fetched that day. The run
changed no existing row.

| table | rows |
|---|---:|
| observations | 2,128 |
| market_offers | 202 |
| constituents | 121 |
| intake | 120 |
| daily_index | 21 |
| runs | 19 |
| forward_estimates | 12 |
| overlay_rates | 7 |
| fx | 1 |

Five collectors failed that day and are recorded as failed runs: together, coreweave,
hyperstack, crusoe and vast_reserved. The headline's seven: digitalocean $4.41, lambdalabs
$4.59, nebius $4.50, runpod $4.39 and verda $5.51, with scaleway $3.45 and seeweb $2.06
trimmed; one executable.

**Not applied, and why it cannot simply be loaded.** The rowids are the artifact's own.
The record gave the same numbers to later rows (observations 150,944 to 152,996 are 3
December's and 152,997 to 153,071 are 4 December's), so loading these needs new rowids. Of the 2,631 rows, the 7
`overlay_rates` rows are already in the record: the 3 December run fetched the same
rates again. The ECB rate for 1 December (1.0907) is not in the record at all.

**Restoring it is a correction-policy decision** (GOVERNANCE.md §2), not a data load. It
adds a print for a date the record has no print for, and the 7-day series for 3 and 4
December were computed without it, from six sessions:

| date | EU-CRI-H100-7D as published | with 2 December |
|---|---:|---:|
| 2026-12-03 | 4.403333 (n=6) | 4.404286 (n=7) |
| 2026-12-04 | 4.400000 (n=6) | 4.401429 (n=7) |

Both still round to $4.40/GPU-hr. Any print recomputed after the rows went in would
differ from what was published, so the published values have to stay as they are, with
a revision if one is issued.

**Reading it.** Line 1 is the header; every other line is one row, its values in the
header's column order for that table.

```bash
zcat data/recovered/2026-12-02-run-46868457537.jsonl.gz | head -1
python -c "from pathlib import Path; from tci import record; h, rows = record.read_rows(Path('data/recovered/2026-12-02-run-46868457537.jsonl.gz')); c = h['tables']['daily_index']['columns']; print([dict(zip(c, r['v'])) for r in rows if r['t'] == 'daily_index' and r['v'][1] == 'EU-CRI-H100'])"
```

**Reproducing it** from the artifact and the commit it started from:

```bash
git show 13ed8a4f:data/eucri.db > base.db
# eucri.db: the database in the artifact zip
python -m tci.run record extract --db eucri.db --base base.db --out recovered.jsonl.gz --note "..."
```

The rows come out identical; the header differs only in the note and in the commit of
the code that wrote it.

**Decide before 9 December 2026.** From that date the price index EU-CRI-H100-PI (v0.12.0)
prints, and its first print chains from a replay of every stored headline session before
it. A headline print added afterwards for any earlier date, this one included, changes
that replay, and every stored price index print would stop reproducing. Restoring this
session after 9 December therefore needs a methodology version that sets a new base for
the price index.
