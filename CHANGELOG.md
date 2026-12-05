# Changelog

All methodology-affecting changes require an entry here **before** the lock regenerates
(see GOVERNANCE.md §1). Format: version, date, what changed, why.

## 0.12.0 — announced 2026-12-08, effective 2026-12-09 (notice 2026-N10)

No stored print changes: all 1,787 live prints recompute to their published values and
all 3,623 published digests match.

- **A price index beside the headline.** The headline equals one seller's posted price
  on every print and moves when the panel does. From 22 September to 4 December it was
  unchanged on 41 of 62 steps. Eight of its nine moves above 2% fell on sessions when
  RunPod or vast.ai entered or left the panel; one, 9 October, was RunPod repricing. Its
  rise over the period, $3.49 to $4.39/GPU-hr (+25.8%), is exactly RunPod's own change.
  `EU-CRI-H100-PI` (published as TCI-CRI-H100-PI, `src/tci/chain.py`, now hash-locked)
  compares each of the headline's sellers with its own prices on the last print it was
  part of, node size by node size, in the currency it quotes, and takes the equal-weight
  geometric mean over matched sellers. vast.ai is left out by name: on the admitted EU
  rows no session listed more than one machine the session before had. Replayed from its
  base of 100 on 22 September it reads 115.94 on 4 December, with three moves above 2%,
  each one seller's price (Nebius 1 October, RunPod 9 October, Lambda 16 November), and a
  path length of 16.6% against the headline's 78.8%. Matched by node size, Scaleway's new
  8-GPU instance on 6 November moves nothing; a seller-level price read it as −0.83%.
  RunPod publishes one price and lists whichever node is in stock, so it is compared on
  that price; matched by size alone, its +14.3% on 9 October would never have entered.
  The sessions before 9 December are published as indicative values (`latest.json`,
  `indicative`), and the first print chains from them. Migration 0014 adds the audit
  columns (`currency`, `price_native`, `ref_date`, `ref_price_native`, `relative`,
  `products`); `reproduce` checks every one.
- **An exact tie goes to the lower price.** `aggregation.tie_tolerance` is 1e-9 (0 under
  every earlier version). Across the 153 stored books that cleared the gate, the nearest
  cumulative weight that was not an exact tie was 0.95% from half, so the tolerance
  decides ties and nothing else.
- **EU-CRI-H100-BASIS-US retired.** It printed $0.00 on 35 of its 43 prints to 4
  December: RunPod, Lambda and DigitalOcean charge one price in every region and sat at
  the median of both legs, so it measured how far the two panels overlapped. Its prints
  stay in the record and reproduce under their versions; `basis.html` says it is
  retired.
- **`effect` reported a retired series as unchanged.** It read the stored row of a series
  the later version no longer computes, so 0.11.1 against 0.12.0 showed the basis as
  "0.0 -> 0.0". It now reports "not computed".
- **`constituents` is append-only from migration 0014.** The price index reads each
  seller's references back from `products` and `currency`, so an edited row would move
  every later print without a revision. Nothing updates or deletes a constituent; the
  table now has the same triggers as `observations` and `daily_index`.
- **A backfill that recomputes a price index session must run to its last print.**
  Otherwise every later stored print chains from a state that no longer exists and none
  of them reproduces; `backfill` refuses such a range.
- 0.11.1 frozen under `config/methodology/0.11.1/`. `tci.chain` is type-checked strictly.

Changed after an independent review of this version on 5 December, before any 0.12.0
print exists: a session that gaps for too few matches now gives a reference to the
sellers that had none (an entrant, or one whose reference was stale), because without it
a panel that turned over could never print again; and a level older than 30 days gaps as
`level_stale` instead of resuming. Neither changes the replayed path, which has no such
session.

**Found, not fixed: the tie defect is larger than 0.11.1 recorded.** Recomputed with the
stated rule, 35 stored values took the upper price on an exact tie, not 3: 16 headline
prints (12 and 28 September, 10 October, 9, 10, 12, 13, 18 to 21 and 24 to 28 November)
and 19 EU-CRI-H100-NC prints (16 October to 15 November). On 9 November the headline
published $4.41/GPU-hr where the rule gives $4.19, so its +10.5% move was +5.0% under
the rule; on 24 to 28 November it published $4.41 against $4.39. The 7-day series, the
composite and the EU spot spread inherit the headline's. Whether to correct them is a
decision under the correction policy.

**Found, not fixed: the price index's starting state is the replay of every stored
headline session before 9 December.** A headline print added later for an earlier date,
such as restoring 2 December from `data/recovered/`, changes that replay, and every stored
price index print would stop reproducing. That decision has to be taken before 9 December,
or a later version has to set a new base. After a gap of more than 30 days the index
also needs a new base, by design.

**Found, not fixed: one seller drives half the price index.** Verda's catalogue price
rose by about 1% on most sessions, from $3.37 to $5.56/GPU-hr, and accounts for 49.5% of
the index's log change from 22 September to 4 December. Its price matches Verda's own
page ($5.563/h on 5 December). It is stated on the dashboard beside the index.

## The record becomes a log — 2026-12-05 — no methodology change

`data/eucri.db` was 97,914,880 bytes on 4 December 2026, against the 104,857,600 GitHub
accepts for one file, and grew 1.2 to 1.5 MB a session; the pushes would have stopped
within five sessions, as they did from 27 October, when ten sessions were lost. It is no
longer committed. The record is `data/record/<YYYY>/<seq>-<stamp>.jsonl.gz`: one gzip'd
JSON-lines file per commit, each carrying the sha256 of the one before, never rewritten.
The whole database exports to a 6,156,534-byte bootstrap (195,763 rows), and a session
adds about 90 KB (89,035 bytes for 2,368 rows in a rehearsal on 5 December). `record sync`
builds the database in about 5 s, and every workflow runs it first. No stored value moves:
a database rebuilt from the bootstrap has the same digest over every rowid, value and type
in all 12 tables, and `reproduce --published` gives the same 1,787 MATCH, 14 RETIRED and
3,623 of 3,623 digests, line for line.

- **A batch is kept only if it reproduces the database.** `record commit` replays the
  record, diffs the database against it by rowid, refuses a deleted row or a changed row
  in a table whose triggers make it append-only, and keeps the new file only after
  replaying it from disk matches every table's digest. 8.8 s on today's record.
- **Values the code overwrites are no longer lost.** `fx`, `runs` and `overlay_power` are
  updated in place; the database held only the last value, the record holds each one in
  the batch that wrote it.
- **2 December's push lost a ref-lock race and the loop did not retry it.** The hourly
  job pushed in the same second, GitHub answered "cannot lock ref", and the loop knew only
  "fetch first" and "non-fast-forward". Both ref-lock messages now count as races. A retry
  keeps the session's batch and database across the reset and rebuilds only the published
  files: rerunning the daily job, as the loop used to, stores a second revision of all 21
  series (measured: 21 `daily_index`, 124 `constituents` and 119 `intake` rows).
- The 85/100 MiB gate on the database becomes a 50 MB gate on each batch, and a commit
  that does not land keeps the database and every batch as the run's artifact.
- The cutover happens in the first daily run after the merge: it exports the tracked
  database as the first batch and stops tracking the file. A checkout that pulls that
  commit loses its local `data/eucri.db`; `python -m tci.run record sync` builds it again.

**Found, not fixed: the 2 December session is recovered and not applied.** 2,631 rows
from run 46868457537's artifact are in `data/recovered/`; the headline would have printed
$4.41/GPU-hr from 7 providers. Applying them adds a print for a date the record has none
for and moves the published 7-day values for 3 and 4 December by $0.0010 and $0.0014
(4.403333 to 4.404286, 4.400000 to 4.401429; both $4.40/GPU-hr at two decimals). The
artifact itself expires on 2 March 2027; the file here does not.

## Four collectors read again, and the US series back above its gate — 2026-12-05 — no methodology change

Four collectors had stopped storing rows and nothing said so: a failed collector is
fail-soft by design, and `sources` reports silence only for sources registered `live`,
which three of these were not. No stored print changes: 1,801 recompute (1,787 match, 14
retired) and all 3,623 published digests match.

- **Together AI, since 11 November.** On the evening of 10 November every price cell
  gained a live capacity badge, so no cell read as a bare price. The collector reads the
  cell's price paragraph and refuses a cell holding a second figure. HGX H100 is still
  $3.99/GPU-hr; B200 is $9.29 (was $8.19), B300 $11.49 (was $9.99), preemptible H100
  $2.00 (was $1.99). 23 sessions stored no Together rows.
- **CoreWeave, since 1 December.** The page redesigned on 30 November has one table,
  names no region, and charges more: HGX H100 $64.56 per 8-GPU instance, $8.07/GPU-hr,
  against $6.155 (+31.1%); spot $2.78. Upstream's recipe (getcomputable/gpu-index at
  528b639) cannot read it, so TCI parses it under the same source id and row shape
  (`collectors/coreweave_pricing.py`). Rows are placed by CoreWeave's instance
  availability documentation, as DigitalOcean's are: H100 is offered in ten US zones and
  no general-access European one, so H100 rows are US only. Without CoreWeave the US
  series sat at four providers against a gate of five and gapped on 1, 3 and 4 December.
  Recomputed on the 4 December rows with today's prices, US H100 prints $4.41 from five
  providers, CoreWeave flagged for its move; Global stays $4.20 on twelve providers.
- **Hyperstack, since 2 December.** A restyle, no price change: all 30 page rows equal 1
  December's. The new parser requires the page's two renders of the on-demand table to
  agree row for row.
- **Crusoe, since 23 October.** The GPU table is now two lists paired by position; the
  parser accepts the pairing only where the price cells' own CMS ids agree with the
  headings beside them. H100 is $4.50/GPU-hr (was $3.90). Not in the panel.
- **Every panel source is registered `live`.** Together, CoreWeave, Hyperstack, OVHcloud,
  DigitalOcean, Voltage Park, Seeweb and Civo had been in the panel since v0.5.0 to
  v0.10.0 and stayed `shadow`, so the silence check never looked at them.
- **The static YAML collector leaves the daily and hourly runs.** No panel entry has read
  it since v0.7.0 (2 October); it ran every day, returned nothing by design, and `canary`
  counted it as broken on every pull request that touched a collector. It is registered
  `retired`. Its stored rows are unaffected.

- **A daily health issue.** `tci.run health` lists, for the session, a source that had
  been storing rows and stopped, a published series that had been printing and gapped, and
  a missing session. The daily job keeps one GitHub issue titled "Pipeline health" open
  while that list is not empty, edits it and comments only when the list changes, and
  closes it when it clears. On 4 December it would have listed CoreWeave, Crusoe,
  Hyperstack and Together and the US series' gap; on 12 November it would have listed
  Together, the day after its parser broke and 22 sessions before it was looked at.

**Found, not fixed: RunPod's GraphQL API is deprecated** and "will be retired in early
2027" (docs.runpod.io, page dated 19 August 2026), no day given. RunPod set the EU
headline on 36 of the 63 sessions to 4 December and is its only executable fixed-price
input. The replacement, `GET https://api.runpod.io/v2/catalog/gpus`, carries the same
fields (secure price, availability by node size, datacentres) but returns 401 without
an API key scoped `catalog:read`.

## Dashboard: the price index, the seller at the print, and no wall of gaps — 2026-12-05 — no methodology change

Nothing in the calculation path. Every stored print recomputes unchanged.

- **The dashboard shows what sellers did to their prices.** Beside the reference print,
  a section for TCI-CRI-H100-PI: level, change since base and over 30 days, a chart,
  each seller's own price change and its share of the index's move, and every move of 1%
  or more with the sellers that made it. Before 9 December its values are labelled
  indicative.
- **Every print names the seller it landed on.** The print card's "Set by" is recomputed
  from the session's admitted offers, not matched against the audit table, because the
  audit shows each provider's own median: on 24 September and 5 October the print was
  Scaleway's 2-GPU price while Scaleway's median was its 4-GPU one. Over 22 September to
  4 December the print was RunPod's on 36 sessions (22 tied with Lambda's 8-GPU price),
  DigitalOcean's on 17, Scaleway's on 7, and Verda's, Nebius's and vast.ai's once each.
- **The "Vendor-neutral" card said "no single source sets the price".** On every one of
  those 63 prints one seller's price was the print. The card now says so and points to
  the price index.
- **Series that have not printed in 30 sessions are one line, not a tile each.** The
  dashboard showed eight gaps and seven "never published" tiles above the fold. They are
  still computed every session and listed on the reliability page with their reasons.

## Endpoints, provenance and the Sources panel — 2026-10-10 — no methodology change

Nothing in `index.py`, `normalise.py` or `weights.py` was touched, and no stored print
moves: all 863 prints still recompute to their published values on Python 3.11 and 3.13.

- **`/api/refresh` let anyone choose when the fixing was read.** It took an anonymous GET
  or POST and dispatched `daily.yml`. A collector with an `ok` run for the day is skipped
  at 11:00 (`has_ok_run`), so a dispatch before 11:00 did not add to the fixing; it
  replaced the fixing's observations with prices read whenever the caller asked. After
  11:00 every call stored a new revision of all 21 series and committed the database
  again. It now takes only a POST carrying `Authorization: Bearer <REFRESH_SECRET>`,
  compared in constant time, refuses every request while that variable is unset, refuses
  any request before 11:00 UTC, and no longer returns GitHub's error body to the caller.
  Nothing on the site called it.
- **`/api/contact` had no budget.** A script posting the three real fields passed the
  honeypot, and each post cost two Resend sends, one of them to whatever address was
  typed in. The form now stops sending after 10 messages in an hour or 40 in a day,
  site-wide, counted in Upstash; it stores nothing about the sender to do so, and it
  still sends when Upstash is unset or down. Names over 200 characters, messages over
  10,000 and addresses that do not look like one are refused, and line breaks are taken
  out of the name before it becomes a subject line.
- **No run recorded the code that ran it.** `runs.git_sha` has existed since migration
  0001 and all 791 runs in the record have it null. Collection and index runs now store
  the commit, marked `-dirty` when `src/` or `config/` had uncommitted changes.
- **The Sources panel described a source that had stopped and missed eight that had
  not.** It said "every collector the index reads", listed the hand-kept rate cards as a
  live source eight days after notice 2026-N4 retired them, and left out Scaleway,
  Azure Retail, Seeweb, Together, CoreWeave, Civo, DigitalOcean and Voltage Park, all
  feeding that day's prints. The list now has one entry per collector in the daily run,
  in run order, and `test_sources_panel.py` fails when the two drift apart.
- **The live chip read "8 of 5 providers".** The gate is a minimum, not a total: it now
  reads "8 providers, 5 needed".

**Found, not fixed: three fixings were read before 11:00.** On 16 August (09:04 UTC),
12 September (08:32, a workflow dispatch) and 17 September (06:27) the day's first
revision was computed from collector runs that started before 11:00, and the 11:00 job
recomputed from those rows rather than reading the sources again. The prints are
reproducible from what was stored, but they are not 11:00 observations.

**Found, not fixed: one smoke test depends on the clock.**
`test_intraday_builds_from_the_copy_without_touching_the_record` failed once and passed
on the next two runs with no code change between them; the intraday page reads the
committed log against the wall clock.

## 0.11.1 — announced 2026-10-10, effective 2026-10-11 (notice 2026-N9)

No numeric effect. All 863 stored prints recompute to their published values on Python
3.11 and on Python 3.13, and every published digest matches.

- **The weighted median's total depended on the interpreter.** `weighted_median` summed
  the weights with built-in `sum()`, which Python 3.12 changed to compensated summation.
  On a print whose cumulative weight lands on exactly half the total, the last bit of that
  total decides which of two adjacent prices is returned. Recomputed on 3.13, 30 prints
  from 4 October came out differently; the 8 October headline went from the published
  $3.70/GPU-hr to $3.85/GPU-hr. CI and the daily run use 3.11, so nothing published was
  touched, but the record could only be checked on one interpreter. The total is now a
  plain left fold, which is the arithmetic every published print used.
  `test_weighted_median.py` replays the 8 October book with `sum()` swapped for
  `math.fsum` and fails on the old code.
- **Runners pinned to `ubuntu-24.04`.** Every workflow ran on `ubuntu-latest`, which GitHub
  moves to Ubuntu 26 from 19 October 2026. `test_workflows.py` now refuses a moving image
  label. Not a methodology change; listed here because it ships in the same commit set.

**Found, not fixed: the headline sits on a weight tie most days, and three prints broke
the tie the wrong way.** The panel gives every non-executable provider the same share and
RunPod twice that, so whenever the providers below the middle add up to half the units,
the lower weighted median is simply the lower of two adjacent prices. That held for 21 of
the 31 EU H100 headline prints since 1 September, with the two candidates between 0.6%
and 7.4% apart, and for every one of the 19 neocloud prints. The methodology says a tie
goes to the lower price. In floating point the tie is only exact to the last bit, and on
three dates the arithmetic in CI landed just short of half and returned the upper price:

| date | published | lower median (the stated rule) |
|---|---|---|
| 2026-09-12 | $3.49/GPU-hr | $3.25/GPU-hr |
| 2026-09-28 | $3.64/GPU-hr | $3.56/GPU-hr |
| 2026-10-10 | $3.99/GPU-hr | $3.93/GPU-hr |

The 7-day series and the composite inherit each of these. Whether to correct them is a
decision under the correction policy, not a code change. The remedy for future prints is
a minor version that detects ties exactly rather than to the last bit, for instance by
carrying weights as rationals, since every weight is built from small integers. Whether a
tie should then still go to the lower price or to the midpoint of the pair is a separate
question that version has to answer: on two-thirds of days the lower-median rule is what
sets the level.

## Ten sessions lost to a file-size limit — 2026-11-06 — no methodology change

No print exists for 27 October to 5 November 2026. The daily run collected and computed
each of those sessions, then could not push: `data/eucri.db` had passed the 100 MB
GitHub accepts for one file (115.16 MB on 6 November), and every push was refused. The
commit step's retry loop ended on an `::error::` line and exit 0, so every one of those
runs showed green. The runner's copy of each day went with the runner. A collector
reports today's price, so those sessions cannot be collected again, and they stay gaps.

The 6 November print was not taken at the fixing. Its 11:00 run was refused like the
others; once this fix was on main, a manual run at 20:37 UTC collected and published the
session from prices read then, nine and a half hours late. EU H100 printed $3.99/GPU-hr
from seven providers, the same value as 26 October. Nothing in `daily_index` marks a
print as late: its `computed_at` (2026-11-06T20:37:00Z) is the only trace.

All 1,199 live prints recompute unchanged and all 2,447 published digests match.

- **The intraday tables leave the record.** On 26 October they were 43 MB of a 103.5 MB
  file, growing about 2 MB a day, and every row was a copy of `data/intraday/`, which is
  committed already. Migration 0013 drops them and the file is vacuumed to 58.9 MB.
  `tci.run intraday ingest` now builds `data/intraday.db`, which is not committed, from
  the log. Nothing in the calculation ever read them.
- **The daily job fails when its commit does not land.** It warns at 85 MiB, refuses to
  try past 100 MiB, stops retrying on a refusal that is not a race, and uploads the
  database as a run artifact (kept 90 days) whenever the commit fails, so a session is
  never again discarded with the runner.
- **A session with no row is now a gap on the reliability page.** The log was built from
  stored rows that published null, so a day that left no row never appeared in it, and
  the unbroken run counted straight across one. This also brings 16 September onto the
  page; it was lost to a skipped commit step and never listed.

- **Scaleway had been recorded at $0.00 since 29 October.** Its Instance API began
  reporting `hourly_price: 0.0` for all 50 server types. The price band kept every zero
  out of the prints, so Scaleway dropped out of the panel without an error. The collector
  now reads Scaleway's public Product Catalog, which quotes per minute: converted, H100-2-
  80G is EUR 2.8665/GPU-hr and H100-SXM-4-80G EUR 3.19275, exactly the 26 October values.
  The catalog also lists an 8-GPU H100 SXM instance (EUR 3.1663) the old API did not. A
  non-positive price is now skipped, and a run with no priced GPU fails instead of
  succeeding with zeros. The zero rows already stored stay where they are, as the record.

Found, not fixed: one day's collection adds about 1.5 MB to the vacuumed record (measured
on a copy, 6 November: 0.93 MB of it `observations`). From 58.9 MB that reaches the
85 MiB warning around 25 November 2026 and the limit around 6 December. Keeping it under
the limit for good needs a decision on where the record lives.

## Build and test time — 2026-09-30 — no methodology change

All 688 stored prints recompute unchanged, all 1,388 published digests match, and the
site built from a copy of the record at a fixed clock is byte-identical before and after.
Nothing in `index.py`, `normalise.py` or `weights.py` was touched.

- **`observations` had no index on `run_id`.** Every read of a day's rows joins on it, so
  each was a full scan of 40,244 rows with their `raw_json`, about 50 ms a date and
  growing by some 2,000 rows a session. Migration 0012 adds the index. The queries that
  feed a calculation now say `ORDER BY o.id`: they returned rowid order only because the
  planner scanned, and the new plan would otherwise have handed rows over grouped by run,
  which is enough to move a floating-point sum.
- **factors.yaml was parsed about a hundred times per site build.** Every print computed
  with `for_date` reloads its parameter set, and the intraday replay does that per source
  per read. Parsing is now memoised on the file's text, so an edited file is still read
  afresh; a third of the build was YAML.
- **The intraday log encoded each row three times per book** when loading. Once is enough.
- **The forward estimator fetched each day's observations once per version** (1,241
  fetches of about 75 days). `record_forward` goes from 10.2 s to 3.2 s.
- **The site tests replayed the real intraday log.** The `built` fixture in
  `test_site.py` uses a three-print database, but the intraday page still read the
  committed `data/intraday/` against the wall clock, so each of about 40 tests spent 8 of
  its 9 seconds there and rendered a page that depended on the day the suite ran. It now
  reads an empty store; `test_intraday.py` covers the populated page.

Site generation on the full record: 13.7 s to 5.9 s. `reproduce`: 10.2 s to 2.4 s. The
test suite: 6 min 17 s to 1 min 18 s.

## Four output and storage defects — 2026-09-27 — no methodology change

Every stored print recomputes unchanged and every published digest still matches. All
34,132 stored observations belong to runs marked `ok`, and every series in the feed last
printed on the headline's date, so none of these fixes moves a number already out.

- **The newsletter named a version that was not live.** `post.py` loaded the head of the
  succession, so `site/substack_post.md` read "Methodology v0.8.0" on 27 September with
  0.5.0 in force and 0.10.0 at the head; the gate size it quoted beside a gap came from
  the same place. It now loads the version live on the print's date. The chart footers
  had the same fault and now carry the version live today, as the site does, and the
  constituents card reads the sovereign list in force on the print's date.
- **`latest.json` read `latest_print`.** Each series' newest row whatever its date, so a
  series that stopped printing would have kept its last value in the public feed, which
  is how EU-CRI-H100-CLOUD stayed on the ticker. Only the hand-kept `ALL_SERIES` list
  prevented a repeat. The feed now asks `current_print` for the session's row, as the
  HTML has since that incident; a series with no row that session is left out, and one
  that gapped still appears with a null value and its flags.
- **Prices and the run's `ok` status were two commits.** The offer book was stored in
  between. A process killed after the first commit left observations under a run marked
  `running`; `_observations_for_date` does not read status, so they would have entered
  the print, and the next run would have collected the source again and stored every row
  twice. Both now commit in one transaction; the offer book and term quotes follow and
  add their outcome to the run's notes.
- **Migrations were not atomic.** `executescript` commits before it runs and then runs
  each statement in autocommit, so the `with conn:` around it did nothing. A migration
  that failed partway kept its first statements and had no `schema_migrations` row. 0003
  and 0004 rebuild `observations` by drop and recreate, and a failure between the two
  would have left it without its append-only triggers. Each migration now runs inside an
  explicit transaction, is rolled back on any error and passes `foreign_key_check`
  before it commits. Foreign keys are switched off around that transaction rather than
  inside it, because SQLite ignores the pragma within one. The schema built from empty is
  identical to the one the old runner built.

## 0.11.0 — announced 2026-09-27, effective 2026-10-06 (notice 2026-N8)

- **Spot series.** EU-CRI-H100-SPOT, -SPOT-US and -SPOT-GLOBAL, the headline's
  calculation over rows stored as tier `spot`: AWS, Google Cloud, Azure Spot, CoreWeave,
  Nebius, Verda, and Together's preemptible rate, which its collector now stores as well.
  Population every segment, because the spot market is mostly the hyperscalers'. Azure's
  Low Priority rows and vast.ai's `min_bid` stay out.
- **Spread series.** EU-CRI-H100-SPOTSPREAD, -SPOTSPREAD-US and -SPOTSPREAD-GLOBAL, on-demand
  minus spot per region, through the existing basis mechanism.
- **Mechanism.** A regional series may name the stored `tiers` it reads; the default is
  still `list` and `executable`. `normalise`, `intake`, `reliability` and `regional_print`
  take it. A constituent's recorded tier is now the tier it was priced from rather than
  always `list` when not executable; every existing print records the same tiers as
  before, and all reproduce.
- **Measured** on the stored 24–26 September observations: EU spot $2.15/GPU-hr each day
  (five providers), 44.2%, 43.0% and 38.4% below EU on-demand; Global spot $2.38, $2.38,
  $2.43 (seven); US spot a gap (three). The EU value sits on Nebius's fixed rate on all
  three days, so its day-to-day volatility is near zero until more sellers move.
- 0.10.0 frozen under `config/methodology/0.10.0/`.
- **Every spot input checked against its seller on 29 September.** Azure's retail API
  ($2.6573 and $2.9525 per GPU-hour, Linux meters, all four regions), CoreWeave's page
  ($19.71 and $19.51 per 8-GPU hour), Together's page ($1.99), Verda's page ($1.78) and
  Google's Spot VM page (a3-highgpu-8g $6.62 per GPU-hour) match what is stored. AWS spot
  is EC2's `DescribeSpotPriceHistory` at the catalogue build, the cheapest zone per region;
  AWS's own public spot page still lists p5.48xlarge at $57.76 an hour, above today's
  on-demand $55.04, and is not a usable check. Nebius's rate comes from its own price
  calculator API, the source its pricing page names for current spot prices. For about an
  hour that day notice 2026-N8 said Nebius's spot rows were left out, on the reading that
  the flat $2.15 was not a current price; that reading was wrong, and the notice and the
  parameters are back as announced. No print was ever computed without them.

## 0.10.0 — announced 2026-09-27, effective 2026-10-05 (notice 2026-N7)

- **Three H100 sellers for the US and Global series.** CoreWeave ($6.16/GPU-hr, US and
  Global), Civo ($2.99, Global) and Together AI ($3.99, Global). Together is a new
  collector (`collectors/together.py`) reading the visible per-GPU on-demand table on its
  pricing page. It also runs in the hourly sweep, every six hours like the other rate cards.
- **Country-less rows in GLOBAL.** `unplaced` in factors.yaml names providers whose rows
  with no country count in a block; only GLOBAL uses it, for Civo and Together. A panel
  entry may now also carry `blocks`, the blocks it is priced in. CoreWeave's is US and
  GLOBAL, because its Europe table covers the UK and names no site. With it admitted to
  EU/EEA through the NO placement, the headline would have printed $3.85 instead of $3.77
  on 25 September. `normalise`, `intake` and `reliability` all take the block, so the
  audit ledger and the calculation still agree.
- **Measured** on the stored 24–26 September observations with Together at its 27
  September price: every EU/EEA series unchanged. US: $3.49 on 26 September either way,
  six providers instead of five; still a gap on 24 and 25 September at four. Global: $3.49
  (twelve providers, was nine), $3.77 on 25 September (was $3.64, +3.67%) and $3.85 (nine,
  was six).
- **Screened and not added.** Denvr, whose terms forbid automated access; Massed Compute,
  whose terms could not be read without JavaScript; Crusoe, whose page states no node
  size; Vultr, whose H100 plan lists no deployable location. Each has a registry row
  saying what would change the answer.
- 0.9.0 frozen under `config/methodology/0.9.0/`.

## 0.9.0 — announced 2026-09-27, effective 2026-10-04 (notice 2026-N6)

- **A Global H100 series.** `EU-CRI-H100-GLOBAL`, published as TCI-CRI-H100-GLOBAL,
  prices one H100 SXM GPU-hour over every country with the headline's unit definition,
  estimator, trim, weights, gate and population. The new `GLOBAL` block holds all 249
  ISO 3166-1 alpha-2 codes, copied from the IANA time zone database's `iso3166.tab`. It
  is the third view beside the EU/EEA headline and the US series, which starts on
  1 October under v0.6.0.
- **Measured on stored observations** with this version's parameters: $3.49/GPU-hr on
  26 September (nine providers), $3.63 on 25 September (seven) and $3.85 on
  24 September (six). On the same days the US series would have printed $3.49 on
  26 September from exactly five providers and gapped on the 24th and 25th with three,
  so the US series opens on a panel at its gate.
- No existing series changes: every stored print recomputes unchanged.
- 0.8.0 frozen under `config/methodology/0.8.0/`.
- **0.7.0 and 0.8.0 brought forward**, to 2 and 3 October from 8 and 22 October, and
  0.9.0 set for 4 October. Versions take effect in order and each frozen snapshot is a
  complete parameter set, so a Global series defined before 22 October would have
  stopped again the day the next snapshot, without it, took over. Neither version's
  content changes; both notices say the date moved. The only edit to the two frozen
  snapshots is the effective date in their header comment, which the lock hashes, so
  their recorded hashes were withdrawn and recomputed. That breaks nothing that has been
  published: no print exists under 0.6.0 or any later version.

## EU, US and Global tabs, and a guard per regional series — 2026-09-27 — no methodology change

- **Tabs.** The dashboard's session chart and the intraday page now carry an EU / US /
  Global selector. It is the same set of native radios as the currency toggle and swaps
  panels with `:has()`; a browser without `:has()` shows all three panels in a row. The
  chosen region is kept in the address (`intraday.html#us`), so a link opens on it. The
  ticker names the US and Global series from their first print and not before.
- **Indicative values.** Before a regional series takes effect, the intraday replay runs
  it under the first version in the succession that defines it and flags every value
  `indicative`: US until 1 October, Global until 4 October. Those stretches are drawn in
  grey, solid, with a surface halo so they stay visible on top of the constituent they
  usually equal, and every tooltip and a note above the chart say so in words. The
  dashboard shows none of them; its US and Global panels say when the first print is and
  link to the intraday page. On 26 September the US replay gapped at 09:14 and 10:13 UTC
  because vast.ai listed no qualifying US H100 offer at either read, leaving four
  providers against a gate of five.
- **Found.** In the daily run an exception in any regional series escaped
  `compute_all_series` after the EU series were stored and before the composite, the
  7-day mean and the intake ledger were. With US and Global both live, one bad block
  would have cost four other records. **Fixed.** Each regional and basis series is
  computed inside its own guard and a failure is stored as a gap flagged
  `computation_failed`. The intraday replay guards each series the same way.
- No stored print moves; all reproduce.

## Azure's retail feed waited out instead of dropped on a 429 — 2026-09-26 — no methodology change

- **Found.** The first scheduled hourly read, from a GitHub runner at 05:13 UTC, got 429
  Too Many Requests on 9 of Azure's 10 regions and stored 34 rows, reported as a
  successful read. The collector skipped any region that raised and never looked at the
  feed's `retry-after`. The fixing has the same exposure and has been losing regions
  quietly: it held 7 of the 9 priced regions on 22 September and 8 on 13, 17, 20 and 21
  September, against 9 on every other day since 11 September. The runners share outbound
  addresses with every other job on them, so the limit is spent by strangers as often as
  by this pipeline. The instrumented pass that measured the limits ran from a different
  address and saw no 429 at all.
- **Fixed.** A 429 is waited out, at the feed's own retry-after capped at 60 seconds, up
  to 180 seconds per read. A region still refused after that is skipped as before, and
  the run's notes now say which regions were missing and why. The fixing keeps using a
  partial read, because partial prices beat none. The hourly job treats a partial read
  as failed, so the last complete Azure read stands, and the 429 in the reason backs
  Azure off for 24 hours.
- Azure is a hyperscaler, so it reaches only EU-CRI-H100-HS among the published series,
  which has gapped for want of providers on most days. No stored print moves; all
  reproduce.

## Intraday reads in the database, and a quiet window for the fixing — 2026-09-26 — no methodology change

- **Stored in SQL.** Migration 0011 adds `intraday_sweeps`, `intraday_reads`,
  `intraday_books`, `intraday_book_rows` and `intraday_rows`, and an `intraday_prices`
  view with one row per offer per read. The daily run loads every sweep in the log it
  does not already hold, after its prints and inside a guard, so a failed load costs the
  load. The hourly job still writes only the log: this database has one writer. Row
  content is stored once however many hours it stays listed. The first live sweep, 16
  sources and 2,029 offers, added 470 KB. Append-only triggers like every other raw table.
  `python -m tci.run intraday ingest` loads on demand.
- **Rate limits.** One instrumented pass over every collector on 26 September recorded
  each request and any limit header. vast.ai allows 30 requests per window of a few
  seconds and a read takes 9. Scaleway allows 50 per second and a read takes 9. Azure's
  retail feed sends a 60-second retry-after and a read takes 91 requests. Everything else
  took one to three requests and sent no limit header. Every request returned 200.
- **Found and fixed the same day.** The hourly job's push-race recovery restored
  `$SAVE/*.jsonl`, which matched nothing once the log moved into month folders. A
  rejected push would have discarded that hour's reads without an error. No hour was lost:
  the first scheduled run, at 05:13 UTC, read all 16 sources in 69 seconds and pushed on
  its first attempt. The restore is now `tci.run intraday restore`, which walks every
  folder, still refuses a file whose committed copy is not a prefix of its own, and is
  tested.
- **What changed because of it.** Between 10:40 and 13:00 UTC the hourly job reads no
  source the fixing has not already read that day. The window runs to 13:00 because GitHub
  starts the 11:00 job late on most days, and a delayed fixing must not find its limits
  already spent. A source that answers 429 is left alone by the hourly job for 24 hours;
  the fixing's next successful read resets it. Azure moves from every 6 hours to every 12.

## Intraday sweeps, and the index replayed over them — 2026-09-26 — no methodology change

- **What.** A second workflow, `intraday.yml`, runs on the hour and reads each live source
  that is due: vast.ai, RunPod, Hyperstack and gpuhunt every hour,
  the rate cards every six. The reads go to `data/intraday/YYYY-MM/`, append-only JSONL
  segments per UTC day, and `site/intraday.html` shows the index recomputed at every read
  beside the fixing as published. The cadences are in `config/intraday.yaml` and the conduct
  change is a new row in SOURCES.md.
- **Why it cannot move a print.** The daily run selects every observation whose run is
  dated that day, so an hourly read stored in `observations` would have entered the
  fixing the moment it was written. Nothing is stored there. The hourly job opens
  `data/eucri.db` read-only and its commit step never adds it. The 11:00 fixing is
  collected and computed exactly as before, and every stored print still reproduces.
- **Same calculation, not a copy of it.** The series a fixing computes now come from one
  function, `commands.print_definitions`, which the replay also calls. Replayed over the
  fixing's own stored reads, the reconstruction equals the published value for every
  configured series on every day whose collection finished within three hours of its
  start. The one day since 10 September that fails that test, 15 September, was a
  catch-up assembled between 11:10 and 17:45 UTC, and the three-hour limit on a fast
  source's read drops the early half, as it is meant to.
- **Settlement window.** `tci.run intraday settle` averages the reconstructed values
  inside a window (08:00 to 11:00 UTC by default, at least two values) and sets the result
  beside the fixing. It is research only and is stored nowhere as a print. Adopting a
  window would be a new methodology version under GOVERNANCE.md §1.
- **Storage.** Files rather than a second SQLite database, because the store is committed
  every hour and git keeps a binary file whole at each commit but a text file as the
  lines added. Each source's read is stored as a difference from its previous read that
  day, so an unchanged catalog costs one hash. The first live sweep of all 16 sources was
  188 KB. A week of synthetic hourly sweeps, with every marketplace row changing each
  hour, came to about 250 KB a day.
- **What one bad source or one bad file can cost.** Sources are read four at a time, each
  on its own session, each abandoned after 300 seconds, and the whole sweep writes what it
  has after 900. A read that raises or overruns is recorded as failed with its reason.
  A source that fails twice running is asked half as often, and so on down to once a day,
  until one read succeeds. A row with no finite price is dropped and counted; the rest of
  that read stands. A damaged file is trusted up to its first bad line, the problem is
  shown on the page and fails `verify`, and the next sweep opens a new segment rather
  than write after it. A value the replay cannot compute is a gap with its reason. If the
  intraday page cannot be rendered at all, the 11:00 build keeps the previous one and
  publishes everything else. A live parallel sweep of all 16 sources took 2 minutes 17
  seconds, against 3 minutes 3 seconds one after another.
- **The first live read.** At 03:38 UTC on 26 September the reconstructed headline was
  $3.49/GPU-hr, against $3.76/GPU-hr at the 25 September fixing. vast.ai returned 50
  datacenter-verified rows, against 16 at the fixing.
- **Found, not fixed.** The OVHcloud order catalogue came back at 8,322,791 bytes, which
  is 99% of the vendored transport's 8,388,608-byte cap. The recipe warns about it on
  every read. Once the catalogue grows past the cap OVHcloud stops reporting, and its
  H100 PCIe and H200 rows leave those two classes.

## Latitude read again, and TensorDock screened out on its terms — 2026-09-25 — no methodology change

- **Latitude.** Between the 21 and 22 September sessions Latitude renamed the keys of the
  plan data embedded in its pricing page from snake_case to camelCase (`vram_per_gpu` to
  `vramPerGpu`, and four more). The vendored recipe matches the old names and raised on
  the runs of 22, 23 and 24 September, so three sessions stored no Latitude rows. Upstream
  has not changed its parser, and the vendored copy stays identical to it, so TCI's
  adapter maps the five renamed keys back before either parser reads the page. On the
  live page it yields the same 18 USD rows at the same prices as 21 September. The lost
  sessions stay lost: a live price cannot be re-collected for a past date. Latitude is not
  in the panel, so no print was affected.
- **TensorDock.** Its v2 API has the right shape: a city, a country and a per-GPU price for
  every location. Its terms forbid automated collection and publication of platform data
  without written permission (s5.2(a) and (h)), which fails gate 4 whatever the key costs.
  Recorded in the source register with the recheck that would change the answer.

## 0.8.0 — announced 2026-09-24, effective 2026-10-03 (notice 2026-N5; first announced for 2026-10-22)

- **Hyperstack enters the panel** in H100, H100 PCIe, H200, B200, B300 and A100, as a
  neocloud. Its rows count in a country only on days its own stock feed places them
  there (below), so on a day with no stock in Norway it contributes nothing to any
  EU/EEA series.
- **Effect, per case, on the 23 September observations.** With H100 SXM and H200 SXM
  deployable in Norway at Hyperstack's stored prices ($3.20 and $3.99/GPU-hr), the
  headline is unchanged at $3.49/GPU-hr on eight providers instead of seven,
  EU-CRI-H100-NC goes from $3.85 to $3.79 (-1.45%), and H200 reaches four providers,
  still gapped. With H100 SXM deployable in the United States, EU-CRI-H100-US goes from
  $3.49 to $3.20 (-8.31%) on six providers and the basis from $0.00 to $0.29. Measured
  with hypothetical placed rows on a scratch copy of the database; none are stored yet.
- 0.7.0 frozen under `config/methodology/0.7.0/`.

## Hyperstack's flat price placed by its own stock feed — 2026-09-24 — no methodology change

- **Why.** Hyperstack publishes one price list for every region, so every row it produced
  was stored with no country and could reach no regional series. Its public stock feed,
  which the vendored recipe already fetched and TCI discarded, names three real
  datacentres and counts deployable machines per flavour and node size.
- **What is recorded.** Beside the unplaced row, one row per datacentre where the feed
  shows at least one deployable machine of that flavour: NORWAY-1 as NO, CANADA-1 as CA,
  US-1 as US, with the largest deployable size as the node. The stock entry the row was
  placed from is kept in `raw_json`. A flavour listed at zero, or absent, places nothing,
  because the feed's own docstring warns that absence is not zero stock. If the feed
  is down, the prices are still recorded, just without placement.
- **Form factor.** The feed calls Hyperstack's three H100 flavours H100-80G-PCIe,
  H100-80G-PCIe-NVLink and H100-80G-SXM5, one for each of the price list's "NVIDIA H100",
  "NVIDIA H100 NVLink" and "NVIDIA H100 SXM". The unqualified label, stored until now as
  `H100_UNSPEC`, is recorded as `H100_PCIE`; the bridged card as `H100_PCIE_NVLINK`, which
  no class admits. A100 likewise.
- On the captured feed (25 August) this places H100 SXM in Canada at 8 GPUs, A100 SXM in
  the US at 8, and nothing in Norway, which listed only an RTX A4000 that day. Hyperstack
  is not in the panel before v0.8.0, so no print moves; all stored prints reproduce.

## 0.7.0 — announced 2026-09-24, effective 2026-10-02 (notice 2026-N4; first announced for 2026-10-08)

- **Seeweb is read by its collector.** The panel names `seeweb` instead of `static_yaml`
  for the seeweb provider. The collector reads the same EUR 1.89/GPU-hr from the same
  page the hand-kept file was copied from, and since 24 September records the 8-GPU node
  the page's configurator offers. Before that it recorded 1 GPU, the configurator's
  default, which the 2-GPU node floor rejects, so none of its rows up to then could have
  entered a print under any version.
- **Hetzner, Genesis Cloud and Leaseweb leave the panel.** Each was a `static_yaml` line
  that never had a price on file, so none ever contributed.
- **Effect: none.** Recomputed under v0.6.0 and v0.7.0 on the stored observations for 22
  and 23 September, with Seeweb's collector rows restated to the 8-GPU node on a scratch
  copy, every series prints the same value on both days. The headline is $3.49/GPU-hr on
  eight providers under either version.
- **The panel is now collected, not typed.** `tests/test_panel.py` fails any version from
  0.7.0 onward whose panel names `static_yaml`, or names a collector the daily run does
  not execute. The static collector emits a row only while the version in effect that day
  reads the provider through it, so it stops producing rows on 2 October without anyone
  switching it off. Once that date has passed, `static_yaml.py` and `config/providers/`
  can be deleted outright. The generated methodology drops its staleness step for a
  panel that has no hand-kept entries.
- 0.6.0 frozen under `config/methodology/0.6.0/`.

## Retired static entries, a public-API rule, and a daily run that could not recover from a race — 2026-09-24 — no methodology change

- **A public API is admissible with a free key.** Gate 1 of the source rubric used to
  admit a keyed API only as a reference series, never as a price input. It now admits a
  documented API with a free self-service key as a price input too. A key that anyone
  can get doesn't stop a reader checking a print. What still fails is a key that needs
  approval, a sales conversation or a billable customer account, and any price scoped to
  the caller's account. A keyed collector keeps its key as a repository secret, skips
  cleanly without it, and SOURCES.md says how a reader gets one. Nothing in the panel
  changes: admitting such a source is still a constituent change with its own version and
  notice. computeprices.com now fails only on gate 5, as an aggregator. Shadeform passes
  gate 1 and has not been screened against gate 5.

- **Four static files removed.** `config/providers/{datacrunch,nebius,ovhcloud,scaleway}.yaml`.
  datacrunch and nebius had been out of the panel since v0.5.0 replaced them with
  catalogue feeds, and were still being collected by hand every day. ovhcloud and scaleway
  never held a price and have been read by live collectors for weeks; their files still
  told site readers the price was JS-only and filled in by hand. Their links move to
  `config/source_links.yaml`. No print reads any of them, and every stored print still
  reproduces.
- **The daily push retry could not work.** The loop added on 17 September reset to
  `origin/main` after a rejected push without fetching first. A rejected push does not
  move `origin/main`, so each attempt rebuilt on the same stale parent and was rejected
  the same way. The `git pull --rebase` it replaced had fetched as a side effect. The
  workflow now fetches before resetting.

**Found, not fixed: 16 September is missing.** The database holds no observations and no
run record for that session. It was lost to the push race above before the retry loop
existed, and live prices cannot be re-collected for a past date, so it stays a gap.

**Found, and fixed on 25 September: Latitude failed from 22 September.** See the entry
above that date.

## 0.5.0 and 0.4.0 in effect: what each version did to its first print — 2026-09-24 — no methodology change

N1 and N2 each committed to stating the size of their version's effect against the
previous version on the same day. Both figures come from `python -m tci.run effect`, which
recomputes one date under two versions on the same stored observations and recorded FX.

- **v0.5.0 on 22 September: +$0.21/GPU-hr.** Under v0.4.0 that day's observations print
  $3.28/GPU-hr on six providers; under v0.5.0 they print $3.49 on eight, +6.40%. The
  published series shows no step at all: 21 September printed $3.49 under v0.4.0 because
  the weighted median happened to land on RunPod. `EU-CRI-H100-NC` goes from a gap to
  $3.80/GPU-hr, and the composite moves with the headline. Every other series still gaps.
  N2 estimated $3.25 to $3.49 on the 7 September panel; the level it predicted is the
  level that printed.
- **v0.4.0 on 15 September: nothing.** Every series prints the same under v0.3.0-dev and
  v0.4.0, headline $3.25/GPU-hr on six providers. N1 expected the Norway correction and
  the lower node floor to lower the headline slightly or leave it unchanged. No Norwegian
  row and no newly admitted small node qualified that day.
- N1 and N2 are marked `in_effect` in `config/notices.yaml`. The site already showed them
  so, because it derives a notice's status from its date.

## Intake: what every collected price did, and the two defects that found — 2026-09-17 — no methodology change

- **`intake.html`, `python -m tci.run intake`, and a new append-only `intake` table.** Of the
  1,979 observations stored for the 17 September session, 75 reached the calculation. The other
  1,904 were dropped inside `normalise.py` by one of nine rules, and the repository recorded
  none of them. The ledger stores one count per session, collector, provider, class and rule,
  and the daily run writes it.
- **Attribution is to the first rule a row fails**, so the counts partition the session and sum
  to the rows collected. A rule's count is therefore not the volume that would print if it were
  loosened: a row stopped at the panel is often outside the EU/EEA and spot-priced as well. The
  page says so, because the alternative is a page that reads as a list of missed revenue.
- **Nothing in the calculation path changed.** `normalise.py` is hash-locked, so counting inside
  it would have cost a version bump, a notice and a succession entry for a change that moves no
  number. The ledger classifies rows beside the calculation instead. The methodology hash is
  unchanged and all 534 stored prints reproduce.
- **A test pays for the duplication.** Two copies of an admission rule can drift apart, and an
  audit that disagrees with the calculation without saying so is worse than no audit at all.
  `test_intake.py` replays all 43 stored sessions under the version live on each and asserts
  that the rows the ledger calls admitted are exactly the rows `normalise_observations` returns,
  compared as a multiset of provider, collector, variant, node size and converted price. A
  ledger that admitted the right number of wrong rows would fail it.
- **Two detectors, because one threshold cannot cover both failures.** `shifts` watches rule
  totals against a trailing seven-session mean and needs a floor of 20 rows to stay quiet.
  `dropouts` watches each collector, provider and class that was qualifying and has stopped,
  with no floor at all, because the failure below cost nine prints and was one row a day.
- **The instrument runs without being asked.** `tci.run reliability` and `tci.run sources`
  answer adjacent questions and are invoked by no workflow, so they report only when somebody
  remembers to look. That is how a five-week collector defect got found in week six. The ledger
  is written by `tci.run daily`, and a dropout or a rule shift is logged at warning level in the
  run that observes it. It cannot fail a run or move a number, and on a database that predates
  migration 0010 it does nothing at all rather than breaking a recomputation.
- **The run repairs its own gaps.** A session the ledger never recorded is recoverable
  exactly, because the ledger is a function of stored observations, so the daily run fills
  any session that has observations and no ledger. On the first run after the migration that
  recovers the whole record in one pass, measured at 42 earlier sessions from a copy of the
  live database; afterwards it is a no-op except where a session's own write failed, which it
  then repairs. This matters because both detectors compare a session against earlier ones:
  with holes in the history they go quiet on exactly the days around them, and until any
  history exists they report that the comparison is not yet possible rather than that nothing
  moved. An instrument claiming all-clear before it has looked is the failure this page exists
  to catch. `python -m tci.run intake --backfill` does the same thing on demand.
- **The ledger cannot cost a print.** It is written after every series is stored, and every
  failure inside it is swallowed with a logged traceback. Both halves are needed and both are
  tested: called from where it first sat, before the prints, an exception would have aborted
  the session and gapped every series — the one failure this project cannot afford, caused by
  the instrument built to prevent it. Verified by breaking the ledger outright against a copy
  of the live database: the headline still printed $3.49 on six providers and the run still
  recorded `ok`.

**Found, not fixed: RunPod's node size, and nine headline gaps.** Between 5 August and 11
September RunPod's secure-cloud H100 arrived with no GPU count on 11 of the sessions it was
collected, and `normalise.py` dropped it for not stating its size. The headline gapped on ten of
them. On 18 August, 4 September and 11 September the qualifying population was exactly four
against a gate of five, and the fifth constituent was in the database with its price in hand.
`reliability.html` records those sessions as fewer qualifying providers than the gate requires,
which is what the calculation saw and is not the cause. The collector defect is already fixed,
by probing 8, 4 and 2 GPUs rather than 8 alone, and it was found by reading the collector by
hand. Both detectors flag all eight of the affected sessions that have enough prior history, and
name the rule. The prints are not restated: a gap stays a gap, and those sessions stand under
the version they record.

**Found, not fixed: the live Seeweb collector cannot reach a print.** The panel admits Seeweb
through `static_yaml` only. The real collector added in 5ff190e stores rows under
`source='seeweb'`, which no version admits, so its four rows a session stop at the panel while a
hand-maintained static entry for the same company goes on pricing it. `factors.yaml` documents
the correct handover for exactly this case, twice: Verda replacing the static `datacrunch` entry,
and Nebius replacing its own. It was not done for Seeweb. Admission is a methodology event and
needs a version, a notice and an effective date, so this is raised rather than patched.

**Raised, not answered: four collectors record no country, honestly.** `civo`, `hyperstack`,
`lambda_pricing` and `crusoe` have never stored a country, because their `region_as_published`
is "unspecified" or "EU-heavy". Those providers publish one price for every region, so the rows
are accurate and cannot enter a print scoped to a block. Whether a region-uniform list price
from a seller with EU datacentres belongs in an EU/EEA index, and under what rule, is a question
for the methodology rather than a defect in the collectors.

## Withdrawn prints were reappearing in latest.json and the post — 2026-09-17 — no methodology change

- **What was wrong.** Four places in the code resolved "the current value of a series on a
  date" and two of them resolved it incorrectly. They filtered `value_usd IS NOT NULL`
  before taking `MAX(revision)`, which selects the newest revision that still carries a
  number rather than the newest revision. When a correction withdraws a print, the
  withdrawn value survives that filter and gets published again. On the database as it
  stands this affects 24 (date, series) keys, and 45 of 548 stored prints resolve to a
  different comparison basis depending on which of the four readers you ask.
- **What it reached.** `wow_pct`, `mom_pct`, `prev_date` and `prev_value_usd` in
  `site/data/latest.json`, which is the machine-readable feed, and the week- and
  month-over-month figures in the Substack post. For EU-CRI-H100 on 2026-08-16 the
  week-over-week denominator was 3.29, taken from the 08-15 revision 1 print that
  revision 2 withdrew, instead of 3.25 from 08-10, the last print that still stands.
  The HTML site was never wrong: it reads through `site.py`, which had the rule right and
  a test to hold it there. So the pages a person reads showed the gap honestly while the
  feed a machine reads did not.
- **The third reader.** `commands._prev_prices` supplies the previous per-provider prices
  that `index.compute_print` measures its jump flag against. It had the same defect, so a
  jump was measured against a session the index had retracted. No stored print changes:
  `reproduce --published` still matches all 534 reproducible prints and all 1107 digests.
- **The fix.** Revision resolution now lives in one module, `tci.series_read`, holding the
  definitions `site.py` already shipped. `site.py`, `webdata.py`, `post.py` and
  `commands.py` all read through it, and `tests/test_series_read.py` covers the
  withdrawal case for each surface, including the two that had no test at all before.
  `post.py` had no test file of any kind.
- **Indexes.** Migration 0009 adds `(series, date)` on `daily_index` and `constituents`.
  The primary key leads with `date`, so every read that starts from a series was scanning
  the table.


## Forward estimate: the expected index, the cost to lock, and the record that scores them — 2026-09-15 — no methodology change

- **`forward.html`, `site/data/forward/`, `python -m tci.run forward`.** For windows of one,
  three, six and twelve months: the expected mean of the EU-CRI-H100 print with its 10th and
  90th percentiles, and beside it the cheapest price an EU buyer can lock the same unit at
  today. Estimated every day after the prints, stored as made in a new append-only table,
  `forward_estimates`, and never revised in place.
- **The estimate is an expectation.** A GPU-hour cannot be stored, so spot does not pin a
  forward by carry, and there is no traded forward on this index to price against: CME's and
  ICE's contracts settle on competitors' indices and are not used. The price level is treated
  as a martingale. The print moves in steps: on the record to 15 September it took one of four
  values on most days, the lag-1 autocorrelation of its daily log changes was -0.32, and the
  3.49 print on 12 September supplied 56% of its variance. It is modelled as a level plus
  measurement noise, a local-level filter fitted by maximum likelihood over a fixed grid.
  Drift is zero, because 22 prints cannot estimate one.
- **Estimates see only what was knowable on their date.** The anchor is recomputed in memory
  from each day's stored observations and never read from `daily_index`, because a print can
  be revised after its date. Where a window crosses an announced methodology change (v0.5.0
  on 22 September, v0.6.0 on 1 October), the later days use the index recomputed under the new
  version, and a version counts only once its notice was published. Recomputed under their own
  version, all 22 published prints reproduce exactly.
- **The cost to lock is a price.** It is the cheapest cost per used hour across vast.ai listed
  asks with a long enough host contract, vast.ai reserved quotes restated as paid monthly, and
  EU rate cards charged for their whole contract. On 15 September the only EU offer on the
  index's unit covering a month was Azure's 12-month reservation, so a one-month lock costs
  $111.97 per used hour. It cannot bound the index, which is a median of offers that no single
  rental reproduces.
- **Term-implied figures sit beside the estimate and never form it.** They need three
  independent EU sellers in the index population at exactly the tenor. On 15 September no
  tenor has three. A schedule that prices every chip alike is not counted.
- **Two collectors, both outside the calculation path.** `vast_reserved` asks vast.ai for
  reserved H100 SXM at 30, 90 and 180 days, three requests eight seconds apart, and stores every
  quote in `term_quotes`. On 15 September one verified Czech host quoted 0.9626 of on-demand at
  90 days and the other six offers quoted no discount. `rates` stores the ECB euro short-term
  rate and AAA spot curve and the US Treasury par curve in `overlay_rates`, used only to restate
  a prepaid price in its own currency.
- **Parameters are locked by their own version.** `config/forward.yaml` was fixed before the
  first backfill. Every ledger row records `1.0.0+<hash>`, and a test fails if the file changes
  without a new version.
- **Backfill is labelled.** The first run estimates every earlier stored date from data
  knowable on it and flags those rows `backfilled`. They are shown apart and are not a track
  record. Calibration counts only non-overlapping closed windows and reports nothing below 20.
- **Screened and not used**, each with its reason in `config/source_registry.yaml`: SF
  Compute's order book (forward-starting fills; needs a token), DigitalOcean's 12-month reserved
  prices (contact sales, no region), AWS Capacity Blocks (one price a quarter), archived pricing
  pages (rendered in JavaScript or missing), gpuhunt catalog history (not listable), Akash GPU
  prices (no location, no term), and the CME and ICE compute futures (competitors' indices).
- `docs/FORWARD-SPOT.md` records the design and the review findings it answers. Not in the
  calculation path and not under the lock; `test_reproduce.py` passes.

## A privacy notice, and two hardened headers — 2026-09-15 — no methodology change

- **`PRIVACY.md` and `site/privacy.html`, new.** The site had no privacy notice despite
  `site/middleware.js` logging a hashed IP+UA per visit into Upstash and the contact form
  passing an email address through Resend — both personal-data processing under GDPR, and
  neither was disclosed anywhere. Written from what the code actually does, not a
  template: names the three processors (Vercel, Upstash, Resend), the two-part legal basis
  (legitimate interest, no cookie so no consent banner required), and the administrator's
  actual status — an unregistered individual in Amsterdam, not a company. Linked from the
  footer's Company column, nav-highlighted as a child of Contact.
- **`site/middleware.js`: the per-day hit-count and unique-visitor keys now expire.**
  `tci:day:*:hits` and `tci:day:*:uniq` had no TTL and were kept in Upstash forever; they
  now expire 396 days (13 months) after being written, matching the retention PRIVACY.md
  states. The rolling `tci:recent` list was already capped by count and is unchanged.
- **`site/vercel.json`: added `Strict-Transport-Security` and `Content-Security-Policy`.**
  The site already makes no request to any origin but itself (`CLAUDE.md`'s
  self-containment rule), which is what makes a strict CSP (`default-src 'self'`, no
  external script/style/img/font/connect source) possible without breaking anything.
  `'unsafe-inline'` stays on `script-src` and `style-src`: the stylesheet is inlined per
  page and one page (the dashboard) ships an inline `<script>` for the hero pointer effect;
  closing that gap with nonces is future work, not done here.

## Committed-cost curves beside the term table — 2026-09-15 — no methodology change

- **`src/tci/curve.py`, new.** Per-seller committed-cost curves `K(m)` and the forwards
  bootstrapped from them. Cumulative cost `C(m) = m × 730 × K(m)` is the primitive and
  interpolation is flat-forward, so every forward follows from exactly two published prices.
  Azure H100 SXM on 15 September: `Φ(12,36) = $4.8674` and `Φ(36,60) = $4.9105`. Nothing
  extrapolates past a seller's longest published tenor. Nothing interpolates below its
  shortest either, because interpolating from spot would quote Azure a three-month
  reservation it does not sell.
- **These are commitment prices, not a forward spot curve.** Each seller's schedule is
  tagged by a chip-invariance test. Verda prints 0.9200 of on-demand at twelve months on all
  six of its chips with a term price. Latitude prints 0.3500 on a B300, an H100 and an RTX PRO
  6000. Neither schedule distinguishes one chip's future from another's, and `build` refuses
  to make a forward spot curve from any administered price. None is published.
- **A negative forward gaps its segment and is reported, never smoothed.** There were none on
  15 September. In a pooled curve a violation can only mean different sellers quoted the two
  tenors: with the same sellers at both, the median preserves the condition.
- **`site/data/curve/latest.json` and `history.csv`**, written by
  `outputs/webdata.write_curve` beside the term table and fail-soft like it. They are rebuilt
  from stored observations on every run, so the history starts on 11 September, the first
  day a term price was stored. That is 445 rows over five sessions.
- **The pooled curve admits only what the panel admits.** Its level is the single-segment
  H100 series printed on that same date and never an earlier one; `_value_on` walks back to
  the last non-null print, so it is not used here. On 15 September no neocloud H100 SXM
  seller is admitted. The only pooled rows are Azure alone in hyperscaler, and nothing pools.
- **Found while building: OVHcloud's H200 monthly "commitment" is priced at exactly
  on-demand**, ratio 1.0000. `tci.term` keeps it because it excludes only ratios above 1. The
  curve drops it with a reason, because a knot at zero discount is not a term price.
  `term.html` is unchanged.
- Not in the calculation path and not under the lock. `test_reproduce.py` passes, and
  `reproduce --published` matches 1,085 of 1,085 digests.

## Research Note 2026-05, and the full vast.ai offer book kept beside the prices — 2026-09-14 — no methodology change

- **`research/nine-sellers-cannot-price-a-grade.md`.** Published. The draft as first
  written claimed the within-venue price-on-performance design was estimable now, across
  "hundreds" of machines per part number per session. Checked against the database, that
  claim did not hold. On 12 and 13 September the store holds 7 and 4 datacenter-verified
  H100 SXM offers from 3 and 2 hosts. `total_flops` is 53.53 per GPU on every one of them,
  a datasheet figure rather than a measurement. `dlperf` moved 30.50% overnight on one
  offer. The published note keeps the identification argument, reports those figures, and
  adds the measurement-error consequence: a gradient estimated on single readings is biased
  toward zero. It also narrows Note 2026-04's correction from three reachable assay axes to
  one, because `disk_bw` is idle-host bandwidth, not checkpoint I/O under load.
- **Found while checking: vast.ai stored nothing on 8, 9 or 10 September**, and two RTX
  3060 rows on 11 September. This is the same page-clamp failure already recorded against
  those dates in `vast_ai.py`. It is noted here because it is why the measured fields cover
  two sessions rather than five.
- **`src/tci/migrations/0005_market_offers.sql`, `collectors/vast_ai.py`,
  `collectors/base.py`, `models.py`.** The vast.ai query never filtered on verification, so
  community and unverified hosts were always fetched and then discarded in
  `to_observations`. On 12 September that discarded 12 of 19 H100 SXM offers. Every offer
  read is now also stored in a new append-only table, `market_offers`, with
  `in_index_scope` recording whether it passed the datacenter-verified test. No extra
  request is made.
- **Why a separate table and not `observations`.** `normalise.py` does not filter on
  hosting type or verification; that filter exists only in the collector. Community rows in
  `observations` would reach a print, which would be a methodology change needing a notice.
  `market_offers` is read by nothing in the calculation path. `observations` rows are
  unchanged, which `tests/test_market_offers.py` asserts by persisting the same fixture with
  and without the book. `test_reproduce.py` still passes, and the lock is untouched.
- **The book is fail-soft on its own.** It is inserted after the prices commit, in a
  separate transaction. A schema failure costs the book and not the day's prices, and the
  outcome is written to `runs.notes` either way.
- **Checked live and not adopted: dropping the `rentable` filter.** On 13 September the
  rentable H100 SXM book was 14 offers from 8 hosts. Without the filter, the endpoint returned a
  full 50-offer page, mostly `rentable=False`. That could be an occupancy signal, but it is
  not established whether `rentable=False` means rented or offline, and a full page would
  need the descending re-read, doubling vast.ai's daily requests. Not collected.

## Seeweb's static price was frozen at a two-month-old FX rate — 2026-09-13 — no methodology change

- **`config/providers/seeweb.yaml`, `src/tci/collectors/static_yaml.py`.** Seeweb's entry
  stored a EUR quote pre-converted to USD by hand at collection time (EUR 1.89 x the ECB
  rate on 2026-07-17), so the published number stayed pinned to that rate as EUR/USD moved:
  1.1435 then, 1.1592 now, a 1.5% gap that would only have grown. `normalise.py` already
  converts non-USD rows at print time with that day's ECB rate rather than a frozen one (it
  does this for Scaleway's live feed already); the static-yaml collector just never fed it
  a native amount. It now carries `currency: EUR` through to `raw_json` the same way
  `collectors/scaleway.py` does, so normalise.py's existing conversion path picks it up.
  normalise.py itself is unchanged, so the lock is untouched.
- **Checked live before changing anything.** Seeweb's product page also has a GPU-count
  selector on the same H100 SKU: 8x SXM (640 GB GPU RAM) lists at EUR 15.12/hr, exactly
  8 x EUR 1.89, so `gpu_count: 8` was already correct. The "ambiguous, re-verify" note on
  the old entry is resolved, not a second bug.
- `last_verified` moved to 2026-09-13. `datacrunch` and `nebius` are now past
  `staleness.warn_days` (57 days since their shared 2026-07-18 verification) on the same
  clock; they are dollar-quoted so this defect does not apply to them, but they are due
  for their own re-check before `staleness.exclude_days` drops them at 90.

- **`GOVERNANCE.md`, `src/tci/methodology.py`, `research/composition-vs-price.md`,
  `src/tci/outputs/site.py`.** The administrator's address is no longer printed anywhere
  on the site, in the generated methodology or governance text, or in a published research
  note — every mention now points to [the contact page](contact.html) instead (unlinked
  prose for the one research note, since a relative link from `research/` would resolve
  one directory too shallow). The JSON-LD organization record's `email` field is replaced
  with a `contactPoint` URL.
- **`site/api/contact.js`.** The destination inbox moved from a literal string in this
  file to a Vercel environment variable, `CONTACT_TO_EMAIL` — the address now exists
  nowhere in the repository, public or private, matching how `RESEND_API_KEY` was already
  handled.
- `METHODOLOGY.lock`'s hash is unchanged by this: it covers the calculation path, not the
  document's prose, and `python -m tci.run docs` confirms it after this edit.

## L5.3: Latitude's prepaid-annual price, and a term-schedule review — 2026-09-12 — no methodology change

- **`src/tci/collectors/latitude_annual.py`.** Latitude.sh's flight-JSON publishes an
  {hour, month, year} price triple; the vendored recipe turns `hour` and `month` into
  on-demand and 1-month-commit rows and discards `year` into its own loop's `_year_s`.
  This reads the same already-fetched page a second time for that field, reusing the
  vendored module's regex constants (import only — nothing under `vendor/computable/` is
  edited) and stores it as a `reserved_1yr` row through the ordinary pipeline. One fetch,
  not two: `computable_sources._fetch_latitude` hands the one HTML body to both parsers,
  so this costs no extra request to latitude.sh.
- **Checked live before trusting the number.** `month` is consistently `hour × 365` (a
  flat ~50% saving against the 730-hour month the vendored recipe already assumes) and
  `year` is consistently `month × 12 × 0.70` to four decimal places, across every plan and
  region checked — a materially deeper discount for the longer commitment, the expected
  direction. The per-GPU-hour conversion extends the recipe's own `HOURS_PER_MONTH`
  convention to a year (×12 = 8760h) rather than inventing an unrelated constant.
- **Found while implementing: a real test-isolation bug, fixed before it shipped.** The
  first version fetched through a `fetch` name imported directly into
  `computable_sources.py`, invisible to the `monkeypatch.setattr(module, "fetch", ...)`
  every test in this suite already uses to stay offline — so the test suite was silently
  reaching latitude.sh's live page on every run instead of the fixture. Fetching through
  `latitude_module.fetch` instead (the vendored module's own name for the same function)
  puts it back under the existing patch, with a test that asserts it directly.
- **`python -m tci.run term`.** The term cells for one date against the 3-seller
  threshold, and which cells are one seller away — the tool roadmap L5.3's "re-check
  quarterly whether any tenor has reached three sellers" had no tool for; today's data:
  0 of 64 cells published, 10 one seller short.
- **`config/term_schedules.yaml`: every other panel provider checked for a published
  discount schedule, on the same review.** None qualified. OVHcloud and Scaleway
  explicitly exclude GPUs from their general savings plans; RunPod, Nebius and Hetzner
  publish no percentage schedule at all; DigitalOcean publishes concrete 12-month reserved
  prices (a real gap, noted for a future Latitude-annual-shaped adapter, not attempted
  here). vast.ai does publish one ("20% off at 1 month, 30% at 3, 40% at 6") but is a
  marketplace whose own article states the schedule is a default individual hosts vary —
  applying it to every vast.ai row would state, as one host's fact, a number that host may
  not have set. Recorded in the config file so the next quarterly check does not re-cover
  the same ground.
- CoreWeave's two continent labels ("NORTH AMERICA" / "EUROPE") are now mapped to a
  representative country each (NO / US) on Mark's explicit instruction, given directly
  after a source-by-source data-trust audit flagged the gap: without a country, CoreWeave
  could never become eligible for the EU/EEA or US population no matter what a future
  version admitted. Norway was chosen because it is a confirmed CoreWeave location and is
  EEA — a block marker, not a claim about any specific row's actual site. Moves nothing:
  CoreWeave remains off the panel. One material fact surfaced while implementing it:
  CoreWeave's stated European capacity includes non-EEA UK, so "EUROPE" is not a synonym
  for "EU/EEA" here.
- The gpuhunt docstring previously named only Verda as fabricating a full
  instance-times-region catalogue. Reading gpuhunt's installed provider code found Lambda
  and OCI do the identical thing (Lambda's own code admits `# TODO: we don't know which
  regions are actually available for each instance type`); Nebius is the one provider
  whose region data comes from a real per-region API call. No code change — the docstring
  now names what each provider's data actually is.

## Contact form and self-hosted traffic logging — 2026-09-12 — no methodology change

- **`contact.html`, `site/api/contact.js`.** A form beside the mailto link, not instead
  of it: posts to a Resend-backed serverless function and redirects back to `#sent` or
  `#error` on the same page. No client script — a hidden honeypot field and the browser's
  own `required` attributes do the spam-filtering and validation. The GitHub Pages mirror
  has no serverless functions, so the mailto line under the form is what still works
  there.
- **`site/middleware.mjs`, `site/api/stats.js`.** Vercel Web Analytics is pageview counts
  only on the Hobby plan. This middleware logs every page request server-side into a free
  Upstash Redis database instead of upgrading the plan — no cookie, a visitor is
  SHA-256(day, IP, user-agent) rotated daily, unlinkable across days. `/api/stats`, behind
  a `STATS_KEY` query param, is the only viewer.
- Neither feature does anything until its environment variables are set in Vercel
  (`RESEND_API_KEY`; `UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN`, `STATS_KEY`,
  optionally `ANALYTICS_SALT`). Until then the form redirects to `#error` and the
  middleware is a no-op — the same "inert until switched on" shape `_ANALYTICS` already
  has on this site.

## Measuring a version transition — 2026-09-12 — no methodology change

- **`python -m tci.run effect --date D --before X --after Y`.** Recomputes one date under
  two methodology versions on the same stored observations and the same recorded FX, and
  reports the difference per series. Notice 2026-N2 commits to publishing exactly this —
  "the first print under v0.5.0 will state its size against a v0.4.0 recomputation of the
  same day" — and nothing could produce the number. `reproduce` recomputes a date under the
  version live on it, which is the right rule for checking the record and the wrong one for
  measuring a transition.
- **On the 12 September observations, v0.4.0 to v0.5.0 moves the headline by $0.0000.**
  Both legs print $3.49/GPU-hr; the panel widens from six sellers to eight and the two
  entrants land either side of the median. `EU-CRI-H100-NC` goes from a gap to
  $3.8368/GPU-hr, which is what v0.5.0 unlocks on that day. N2's estimate of $3.25 to $3.49
  was measured on the 7 September panel; the headline reached $3.49 on 12 September under
  v0.3.0-dev because vast.ai returned, so the step published on 22 September will not be
  the step N2 described and the entry for that print will carry this figure instead.
- Neither leg is stored. Both run against in-memory copies, and a recomputation under a
  version that was never live on a date must never be able to become a print — the single
  thing the dated succession exists to prevent. Tested on any connection, not just the
  committed database, along with the restoration of the patched loaders when the
  calculation raises: leaving that swap in place would pin every later calculation in the
  process to one frozen version, including the one computing the day's print.

## MLPerf results against the prices — 2026-09-12 — no methodology change

- **`performance.html`, `src/tci/mlperf.py`, `python -m tci.run mlperf`.** MLPerf Training
  results from sellers priced here, joined to those prices.
  `data/mlperf/training.json` pins the upstream commit of each results repository, so every
  figure names a revision and nothing reaches the network when the page is built.
- **The overlap is the result.** Six sellers priced here have ever submitted to MLPerf
  Training, and none has ever submitted an H100 system — the accelerator the headline
  prices. Ten have never submitted anything and are named as having no public result.
- **One comparable, priced cell** across v5.0, v5.1 and v6.0, after requiring the same
  round, accelerator, benchmark and GPU count: MLPerf Training v5.0, B200-SXM-180GB,
  llama2_70b_lora, 8 GPUs. Lambda 10.9 min at $6.79/GPU-hr, $9.89 the run; Oracle 11.0 min
  at $14.00/GPU-hr, $20.49 the run. Times differ by 0.5% and cost by 2.07×.
- **Found and fixed before anything was published: two joins that produced plausible
  numbers rather than errors.** The results matcher fell back to node count when a
  directory name did not match a system, so Oracle's `8xBM.GPU.H200.8` and
  `8xBM.GPU.B200.8` each claimed the other's logs and an H200 time to train was multiplied
  by a B200 price. And results were joined on `system_name`, which is not unique within a
  submitter — Oracle files four node counts under `BM.GPU.GB300.4` — merging an 8-GPU run
  with a 512-GPU one. Both key on the system file's stem now, and a directory matching no
  system or more than one is skipped rather than assigned to a neighbour.
- Time to train is `run_stop` minus `run_start` over runs the log records as successful,
  as a median. It is not called the official score: MLCommons publishes those and the
  scoring rule varies by benchmark.
- **`site.generate` no longer writes a page whose builder returned nothing**, which would
  replace a good page with a blank one; and the performance page degrades to no page if its
  snapshot is unreadable, rather than failing the daily run with it.

## A versioned read interface, and what the sellers declare — 2026-09-12 — no methodology change

- **`site/data/v1/`.** A catalogue plus one file per series carrying its whole history.
  `latest.json` gives today across every series and the print files give one date across
  every series; neither gave one series across dates, which meant fetching a file per
  session. A session that did not print is a row with a null value and the reason in
  `flags`, never an absent row, so a consumer cannot interpolate across a gap without
  seeing it. The path is versioned: a breaking change goes to `v2` and leaves `v1` served.
- Every row carries the digest the print file for that date publishes, computed by the
  same function from the same row. `reproduce --published` checks them rather than
  trusting them, and now checks 1019 digests where it checked 515. The Data page documents
  the catalogue, the range query and
  `jq -jcS 'del(.digest)' | sha256sum`; a test recomputes every published digest by that
  recipe rather than by calling this project's code, and a second keeps the published
  content ASCII, without which the recipe would silently stop matching while the digests
  stayed correct.
- **`src/tci/attributes.py`, and a table beside the constituents.** What each seller
  publishes about the product behind its price, in the seller's own words and units. Of 42
  cells across the constituents of the 12 September print, 11 carry something the seller
  publishes as a field. Across all 304 H100 SXM rows that day: GPU memory declared by 78%,
  interconnect by 3%, vCPUs 2%, system memory 2%, local storage 1%.
- **Found: the stored `interconnect` column is an inference, everywhere.** Azure derives it
  from `isr`/`noIB` in the SKU, gpuhunt and Scaleway from `SXM`, static entries hardcode
  it. Nobody declares it. Published as derived with the rule attached rather than as the
  seller's statement — asserting the fabric behind a named company's product from three
  characters in a product code is not a claim this index should make unmarked. Latitude.sh
  and Voltage Park do publish a fabric as a field, and theirs is marked declared.
- Values are never converted to a common unit: Lambda publishes "2900 GiB" and Voltage Park
  1024, and normalising them would make the number TCI's claim instead of the seller's.
  A seller that publishes nothing gets a cell that says so, with its own provenance rather
  than a null wearing "declared".
- **Not done as specified:** the plan asked for typed columns on `observations`. That table
  is append-only, so new columns could only be populated forward and every historical row
  would still need reading out of `raw_json`. Read at the point of use instead, which
  covers the whole history and leaves the hash-locked calculation path untouched.
- Network egress allowance and storage product are not published as a field by any source
  currently collected, so neither is recorded.
- The roadmap moved into the repository at `docs/ROADMAP.md`.

## CI that protects the daily run, and a reliability page — 2026-09-12 — no methodology change

- **Fixed: the database could print and the site not, with nothing reporting it.**
  `cmd_daily` stores the day's observations and print, then generates outputs inside a
  try/except that logged and returned; it returned 0 either way. `check_published` walked
  the files that exist and compared each digest against the database, so a date the site
  was never handed was simply not iterated, and `latest.json` kept matching the older
  print it still named. A crash in `webdata.generate` therefore produced a green workflow,
  a database a day ahead of `site/data/prints/`, and a clean digest check. The check now
  enumerates the database as well: a stored print with no published file, or with no entry
  in its date's file, is a MISSING and fails. Output failure fails the run and writes its
  reason to `runs.notes`; the commit step already runs on failure, so the day's
  irreplaceable observations are still saved. Verified against the record: 515 of 515
  digests still match and no date is reported missing.
- **The daily entrypoint runs in CI.** `python -m tci.run daily` is what the Action runs at
  11:00 UTC and no test had ever invoked it. `tests/test_pipeline_smoke.py` runs it as a
  subprocess against a throwaway copy of the tree, with no network, and requires every
  generated page back after deleting them. Both of this repo's data-loss incidents were in
  that orchestration rather than in any unit.
- **The workflows are under test.** `tests/test_workflows.py` asserts the properties whose
  absence caused those incidents: the commit step runs on failure, the run never
  force-pushes, it cannot race itself, the schedule is the published 11:00 UTC, every job
  runs the same Python, and the daily job installs the package as a user gets it so a
  runtime dependency parked in the dev extra fails there rather than in production. Each
  was checked by breaking the workflow and watching it fail. `bash -n` covers every run
  block; actionlint runs in CI.
- **`python -m tci.run canary`.** Collects from every live source into a temporary
  database, touching neither the record nor the site, and reports what stopped reporting. A
  source that returns cleanly with no rows counts as broken: that is the failure a
  fail-soft pipeline hides best. Not scheduled — SOURCES.md commits TCI to one request per
  source per day — so it runs on pull requests touching collector code and on request.
  First live run, 2026-09-12: 15 of 15 sources reporting.
- **Fixed: CoreWeave's pricing page reshaped and the fixture did not follow.** The parser
  fix of 2026-09-12 had the live page as its only evidence, so a revert to bare-string
  anchors would have passed every test. `pricing-2026-09-12-jsonld.html` is the 2026-09-11
  capture with the schema.org OfferCatalog block inserted verbatim, reproducing the 2/2
  anchor count that failed. A second test reshapes the h2 and requires the collector to
  refuse the page, because the fix moved the anchor and must not have relaxed it.
- **`reliability.html`.** Every session the headline did not print, with the reason in
  words, read from `daily_index` at the latest revision; other series summarised by count
  and state. Generated from the record on every run, so the list cannot be curated. As of
  2026-09-12: 19 of 57 sessions printed.
- **`python -m tci.run reliability`.** The gap log, and a gate replay for a series that
  does not print yet. The replay runs the unit definition over stored observations through
  the same `normalise_observations` and `provider_offers` the calculation uses, and shows
  the stored record beside it, since the two differ wherever the head panel differs from
  the panel live on the date.
- **Found: no test could stop a test writing to `data/eucri.db`.** One did, during this
  work, and `git status` caught it. A session-scoped guard hashes the database before and
  after the suite. The first version of it passed a deliberate probe: the file is in WAL
  mode, so a committed write lands in `eucri.db-wal` and the main file does not change
  until sqlite checkpoints, which happens after pytest exits. It hashes both.
- **Found: four published pages had no invariant checked against them.**
  `tests/test_site.py` kept a hand-written tuple of five page names for the
  no-off-origin-request, single-theme and keyboard-nav checks, and the site had grown to
  nine. basis, term, notices and reliability were all unchecked. The invariant tests derive
  the list from what `generate` wrote; the completeness test keeps an explicit one.
- **Found, not fixed: `site/components.html` is published but not generated.** It is the
  design-system gallery, maintained by hand beside `DESIGN.md`, linked from nowhere and
  Disallowed in robots.txt. It is a real exception to "site/*.html is generated", now
  recorded in `CLAUDE.md` and enumerated in the smoke test rather than left to be
  rediscovered.

## 0.6.0 — announced 2026-09-11, effective 2026-10-01 (notice 2026-N3)

- **US reference block.** `blocks.US` and `regional_series.EU-CRI-H100-US` in factors.yaml:
  the headline's unit, estimator, weights and gate applied to offers delivered from the
  United States. `normalise.py` takes the block's countries as a parameter (default
  EU/EEA, so every existing series computes exactly as before; verified by
  `reproduce`). Voltage Park enters the panel; it has no EU/EEA rows.
- **EU-US basis.** `basis_series.EU-CRI-H100-BASIS-US` = `EU-CRI-H100` minus
  `EU-CRI-H100-US`, USD per GPU-hour with a EUR companion, computed by the new
  hash-locked `src/tci/basis.py`. A day on which either leg gaps is a gap in the basis.
- **Collection.** RunPod records a second, US row for a GPU type only when its own
  datacentre-stock query reports stock in a US datacentre that day. Voltage Park rows
  carry country US, on the provider's statement that it operates only there.
- 0.5.0 frozen under `config/methodology/0.5.0/`.

## 0.5.0 — announced 2026-09-11, effective 2026-09-22 (notice 2026-N2)

Constituent changes, and one correction to the FX rule. Full text and expected effect in
`config/notices.yaml` (2026-N2).

- **Panel.** Verda, Nebius and Lambda enter the EU/EEA population through the gpuhunt
  catalogues and DigitalOcean through its pricing page (Amsterdam); Oracle enters the
  hyperscaler segment; OVHcloud enters the H100 PCIe class through its order-catalogue
  API; vast.ai is admitted to H100 PCIe, H200, B200 and B300. Estimated effect on the
  last full panel (7 September): $3.25 -> $3.49/GPU-hr, a composition step from sellers
  priced above the old median, stated in the notice so it is not read as a price move.
  The static `datacrunch` entry leaves the panel (Verda is the same company) and Nebius's
  static entry is replaced by its feed. `config/sovereign.yaml` names verda instead of
  datacrunch.
- **FX.** `fx.strictly_before: true`. The EUR leg is T-1 on every day. Until now the rate a
  print used depended on the time its run finished, and a recomputation could pick up a
  rate the original print never saw: 120 of 479 stored prints could not be recomputed with
  the rate they were published at until the recorded rate was made the reproduction input.
- Hash-locked parameter snapshot of 0.4.0 frozen under `config/methodology/0.4.0/`.

## 0.4.0 — announced 2026-09-08, effective 2026-09-15 (notice 2026-N1)

The first version without the `-dev` suffix: from here the lock generator refuses any
change to a released version's hash, and every change is a new version.

- **Norway.** `eu_eea_countries` quotes every code. Under YAML 1.1 the bare `NO` parsed as
  boolean false and Norway had never been in the constituent population (126 azure
  norwayeast rows dropped by 2026-09-08). The 0.3.0-dev snapshot keeps the bug on purpose,
  because the prints stored under it were computed without Norway.
- **Node floor at collection.** The gpuhunt collector discarded every instance below 8
  GPUs while the published floor has been 2 since v0.3.0. From 2026-09-15 it keeps
  instances of 2 GPUs and up for the providers that were already constituents
  (`LEGACY_FLOOR_UNTIL`); rows from before that day cannot be recovered.
- **Explicit panel, same membership.** `factors.yaml` gains `panel`: provider, segment,
  and for each collector the classes its rows may enter. `normalise.py` admits a row only
  if (provider, collector, class) is on the panel; anything else is stored and listed in
  the audit set as `not_in_panel`. Before this, an unlisted provider defaulted to the
  neocloud segment, so adding a collector was a silent constituent change. The 0.4.0 panel
  is exactly the population that could reach a print before it. Verified: every stored
  print recomputes to the same value, counts and constituent set.
- **Methodology succession.** `config/methodology/succession.yaml` lists every version with
  its effective date, and each print is computed under the version live on its date.
  Superseded versions are frozen snapshots under `config/methodology/<version>/`, each with
  a rendered METHODOLOGY.md; the lock records every snapshot's hash and refuses a change to
  one. The reason is practical: GOVERNANCE.md requires one publication's notice before a
  change applies, and until now that depended on merging the change on the right day.
- The 0.3.0-dev parameter set was frozen as a snapshot, with its implicit panel written
  out (a re-expression with no numeric effect, verified by recomputation).

## Term prices, and a way to contribute them — 2026-09-11 — no methodology change

Nothing here is in the calculation path, and no print moves.

- **`term.html` and `site/data/term/`.** Each seller's published discount for commitment,
  as committed / same-day on-demand for the same product, region and currency
  (`src/tci/term.py`). Restated per seller, GPU and tenor; pooled across sellers only
  with three in one segment. Rebuilt from stored observations on every run.
- **Pairing is by product.** The first version paired on GPU and node size alone. Against
  the stored Azure rows that put an ND96is_noIB reservation beside the ND96isr on-demand
  price, and against OVHcloud's fixtures it paired a Windows-licensed monthly plan with a
  Linux hourly one, which produced a "discount" of −31%. Pairs are now keyed on the
  seller's own product identifier, Windows-licensed rows are dropped, and any pair with
  the committed price above on-demand is excluded with the reason.
- **Contributed term prices** (`src/tci/contrib.py`, `python -m tci.run contrib`,
  [CONTRIBUTING-PRICES.md](CONTRIBUTING-PRICES.md), `contrib/template.csv`). A private,
  append-only store outside the repository; one price per contributor; a median only
  with three contributors and none above half the volume, quartiles only with five;
  corrections by the original contributor only. The template's example row is refused
  if submitted.
- **Published schedules** (`config/term_schedules.yaml`). A seller that states its
  commitment discounts as percentages is recorded there with the page and the date it was
  read, and the schedule is applied to that seller's on-demand prices of the day. Verda
  is the first entry (1 month 2% to 2 years 25%, read 2026-09-11). An entry older than 90
  days is left out, the same limit as a static price.
- **Nav.** Basis and Term joined the top navigation. The links now step down in spacing
  and size between 861px and 1240px, where eight links wrapped the call to action.

Found, not fixed:

- Across every public source TCI collects, no committed tenor of any GPU is published by
  three or more sellers, so no pooled cell prints. On the stored rows of 11 September
  the table holds Azure alone, because the neocloud collectors that publish term prices
  (Civo, OVHcloud, Latitude.sh) have not yet run in production.
- Latitude.sh publishes a prepaid annual price (g3.h100.small: $3.37/hr hourly,
  $1,230/month, $10,332/year, checked on the live page 2026-09-11). The vendored
  collector records the hourly and monthly prices only, so its 12-month discount is not
  in the table.
## Reproduction, digests, and a marketplace restored — 2026-09-11 — no methodology change

- **Fixed: no H100 had reached the index from vast.ai since 2026-09-08.** The tenor work of
  that day removed the per-chip `gpu_name` filter so that unmapped silicon would show in the
  logs. The endpoint clamps every response (64 offers, as Computable measured on 2026-08-22)
  and the query was ordered by price ascending, so it returned only the cheapest offers on
  the whole marketplace, which are consumer cards. The
  8-10 September runs died on the IntegrityError fixed the same day and stored nothing, so
  11 September is the only session the defect can be seen in: two vast.ai rows, both RTX
  3060s in the US, and a headline gapped at 4 of 5 providers. The collector
  now reads one chip per request (a one-element `gpu_name in` filter, the operator already
  proven live on this endpoint), re-reads a full book in descending order,
  stores per-chip book statistics on every row, and fails the run if nine chips return zero
  offers. The query shape is the one Computable hardened live (Apache-2.0). This restores
  the population the published methodology describes; it is a correction, not a change.
- **`python -m tci.run reproduce`.** Recomputes every stored print from stored observations
  under the version live on its date, on an in-memory copy of the database, and compares
  value, EUR value, FX, provider and executable counts, flags, version and the full
  constituent set with the latest stored revision. With `--published` it also recomputes
  the digest of every published print file. On 2026-09-11: 479 of 479 prints matched and
  504 of 504 published digests matched; the 14 rows of the retired `-CLOUD` series are
  reported as RETIRED rather than claimed.
- **Found by it:** a print's FX was not a reproducible input. `rate_for` took the latest
  rate dated on or before the print date that existed when the run happened, so a later
  recomputation could convert at a rate the print never used (120 prints). The rate a
  print used is recorded with it, and `reproduce` now converts at that rate. The rule
  itself changes in v0.5.0.
- **Published print files.** `site/data/prints/YYYY-MM-DD.json` carries every series'
  latest revision, its constituent audit set and a sha256 digest of that content;
  `latest.json` carries the revision and digest of each series. `tests/test_reproduce.py`
  runs both checks in CI.
- **Sources collected in shadow from 2026-09-11.** gpuhunt now reads oci, lambdalabs,
  verda and nebius as well as aws/azure/gcp, and five classes instead of one, pinning the
  form factor from each provider's instance name and skipping any row it cannot pin.
  Nine collector recipes vendored from the Computable GPU Index (OVHcloud, Civo, CoreWeave,
  Voltage Park, DigitalOcean, Latitude.sh, Hyperstack, Crusoe, Lambda's pricing page) store
  every GPU row their surfaces publish, under TCI's own User-Agent. RunPod's collector adds
  a separate request for per-datacentre stock. None of this reaches a print before a
  version admits it to the panel.
- **Migration 0004** widens the stored `term` vocabulary to the tenors those surfaces
  publish (1-, 3- and 6-month commitments, 2-year reservations, and `reserved_unspecified`
  for committed prices published as a range or a floor).
- `sources.py` gains a `shadow` status: a collector that runs daily and stores rows the
  panel does not admit.

## Daily run restored after four dark sessions — 2026-09-11 — no methodology change

The daily workflow failed on 8, 9, 10 and 11 September. No hash-locked file changed and
no published value was wrong; the index simply stopped producing one. Root cause and the
three fixes:

- **Cause.** The tenor work of 2026-09-08 made the collectors emit `tier='spot'` and
  `tier='interruptible'`, against an `observations` CHECK constraint that allowed
  `('executable','list')` only. Every run died on an IntegrityError. The full test suite
  stayed green throughout, because the collector tests assert on returned objects and the
  normalise tests assert on dicts: nothing in the suite ever wrote a row, so nothing
  looked at the seam between what a collector produces and what the database accepts.
- **Fix 1, schema (`0003_tenor_vocabulary.sql`).** The tier vocabulary is widened to
  include spot, interruptible and community, and `term` gains the CHECK it never had,
  covering on_demand and the three reserved tenors. Both stay closed lists: the
  constraint's value is catching a typo at write time, and `term` having no constraint at
  all is why a mistyped tenor would have stored silently. Index eligibility is unchanged
  and does not live in the schema — `normalise.py` decides it, and
  `tests/test_normalise.py` pins that.
- **Fix 2, failure isolation (`collectors/base.py`).** `run_collector` guarded the fetch
  but not the insert, so a persistence error escaped and aborted the whole run: no index
  computed, no site regenerated, nothing committed, for every other source too. Fetch and
  insert now share one fail-soft boundary, and a failed run records the reason in
  `runs.notes` rather than only in a CI log that ages out and is not public.
- **Fix 3, the workflow.** The commit step now runs even when the daily step fails.
  Observations are live prices that cannot honestly be re-collected for a past date, so a
  day's raw data is irreplaceable once the runner is torn down. Four sessions of
  collection were discarded because this step was skipped on failure. A commit made after
  a failed run is marked as partial in its message, and a new diagnostic step prints the
  per-source status and reason while the job is still on screen.
- **New `tests/test_collector_persistence.py`.** Eight tests covering the seam that was
  unwatched: every collector's fixture output is inserted into a real migrated database,
  every tier and term the collectors emit is asserted storable, the vocabulary is asserted
  still closed against junk values, one unstorable collector is asserted not to stop the
  others, and a rejected batch is asserted to leave nothing behind. Verified to fail
  against the pre-fix code.
- **8, 9 and 10 September are recorded as gaps** with `n_sources = 0`, backfilled so the
  outage appears in the published history rather than as three dates with no row at all.
  No observations exist for those days and none can be recovered; the collectors report
  live prices, and a past day cannot honestly be re-collected.

## Tenor and capability collection — 2026-09-08 — no methodology change

A scan for sources that could support a forward curve, and for compute types beyond the
three vast.ai models mapped so far. No hash-locked file changed. Every row added below is
structurally unable to reach a print: `normalise.py` admits only
`term == reference_unit.term` (on_demand) and `tier in (executable, list)`, and drops any
`gpu_model` that is not a configured reference variant. `tests/test_normalise.py` now pins
both guarantees, because they are the only thing separating this data from the headline.

- **Azure publishes a real term structure, and the collector was keeping one point of
  it.** The same OData query that already returns on-demand meters also returns 1-, 3- and
  5-year reservations, plus spot and low-priority meters. Measured live in westeurope on
  2026-09-08 for `Standard_ND96isr_H100_v5`: on-demand $15.98, 1-year $10.23, 3-year
  $7.01, 5-year $6.39, low-priority $3.20, spot $2.95 per GPU-hour. That is six observed
  points on one node from one request, and it is the only term structure available to this
  index from any source currently in the panel.
- **The reservation figure is not an hourly rate.** Azure returns a whole-term upfront
  total and labels `unitOfMeasure` "1 Hour", which is wrong in their feed. Taken at face
  value a 1-year reservation reads as roughly $700,000 per GPU-hour. The collector divides
  by term hours and stores the untouched upfront figure and the divisor in `raw_json`, so
  the derivation can be checked rather than trusted. A test pins it, because the failure
  mode is a well-formed, plausible-looking number that is wrong by four orders of
  magnitude.
- **Fixed: the Azure page cap was silently truncating.** `MAX_PAGES_PER_REGION` was 8
  against a 1,000-row page size, and westeurope alone returns 8,675 on-demand rows, so
  roughly 675 rows a day were being discarded with no log line. The cap is now 20 and
  hitting it logs a warning naming the region. A missing constituent nobody logged is
  indistinguishable from one that was never offered.
- **vast.ai publishes per-offer measured capability, and the collector was discarding
  it.** `RAW_FIELDS` reduced each offer to 21 pricing fields before storage. It now also
  keeps `dlperf`, `total_flops`, `gpu_mem_bw`, `pcie_bw`, `bw_nvlink`, `gpu_max_power`,
  `gpu_max_temp`, `disk_bw`, `inet_down/up`, `compute_cap` and the reliability fields. All
  were 100% populated on every datacenter-verified offer in a live probe. This is audit
  data; nothing here is read by the calculation path.
- **Research Note 2026-04 corrected.** It reported that no source in the panel discloses a
  fabric, a power envelope or a thermal limit. The measurement was of what the index had
  stored and reproduces unchanged; the attribution was wrong. For eight of nine sources the
  gap is the market's, and for vast.ai it was this project's. A dated correction is
  published at the head of the note.
- **vast.ai model coverage widened** from 3 mapped models to 16, adding A100 PCIe, L40/L40S,
  RTX 6000 Ada, RTX PRO 6000 WS, RTX 5090/4090/4080, RTX 3090/3080/3060, A6000 and A40.
  None is a configured reference variant, so all are collected and none is priced. The
  `gpu_name` filter was removed from the query so an unmapped model now appears in the logs
  instead of being invisible server-side.
- **vast.ai bid prices collected** as a second row per offer at `tier=interruptible`,
  making the bid-ask spread on the same machine observable rather than inferred.

**Available and deliberately not adopted:** vast.ai offers B200 and H200. `B200_SXM` and
`H200_SXM` are reference variants of published classes, so mapping them would add a
constituent to a published series. That is a minor methodology change under GOVERNANCE.md
§1 and needs a version bump and one publication's notice. It is left for the administrator
to decide rather than introduced through a collector edit.

## Methodology notices, and a research register change — 2026-09-08 — no methodology change

- **`config/notices.yaml` and `notices.html`.** GOVERNANCE.md §1 step 5 has always
  required one publication's notice before the first print under a new methodology
  version, and that requirement had no public surface: a change could satisfy every other
  step and still leave a reader to discover it in a changelog afterwards. Notices are now
  published on their own page, and any notice still awaiting its effective date raises a
  banner on the dashboard, directly above the print it is going to change. Every notice
  must state an expected effect on the level; "may affect the level" is explicitly not an
  acceptable value. A notice is never deleted, only withdrawn, because a reader who saw
  the announcement is owed the retraction. The register is not hash-locked and does not
  enter the calculation path.
- **Notice 2026-N1 published**, announcing the Norway and node-size-floor corrections
  recorded as found-not-fixed on 2026-09-07. Effective 2026-09-15 with methodology
  v0.4.0.
- **Research notes move to an institutional register.** Note 2026-04 was published with a
  personal byline, first-person process narration and a section proposing what to fix
  next, which reads as an internal document rather than an administrator's position. It
  has been revised: institutional byline, no first-person, unnumbered essay headings, and
  the remediation section removed. The remedies were already recorded in this changelog,
  which is where they belong. No figure, table or finding changed.
- **New `.claude/skills/research-note/` skill** carrying the register, the essay
  structure, the rule against publishing internal reasoning, and a pre-publication
  checklist. STYLE.md now separates the two registers explicitly: the newsletter is a
  person, a research note is the institution. The three earlier notes keep their numbered
  sections, because each cross-references its own section numbers internally and
  de-numbering them mechanically would break those references.

## Roadmap and distribution — 2026-09-07 — no methodology change

- **TCI-ERI withdrawn from the published roadmap.** The energy index card said "in
  development" on the strength of a day-ahead power collector that has never landed a
  row, which made it an intention advertised as a pipeline. The family is now TCI-CRI
  (live) and TCI-SRI (planned, and labelled as collecting nothing yet). The ENTSO-E
  collector stays in the tree; it is the claim on the website that was withdrawn, not
  the code.
- **`site/feed.xml`, an Atom feed of the research notes.** The research is the part of
  this project most likely to reach someone who never opens the dashboard, and there was
  no way to follow it except by checking the page. Every page advertises it via
  `<link rel="alternate">`. Only published notes with a date are included, so a planned
  note never appears as an entry pointing at an empty slot. The feed's `updated` stamp is
  the newest note rather than the build time, because the site regenerates daily and a
  feed that claims to change every day gets ignored.

## Research Note 2026-04 — 2026-09-07 — no methodology change

Published *A GPU-hour is a part number, not a unit*, an audit of what the index actually
records about the quality of the goods it prices. `interconnect` is not read by
`normalise.py`, `index.py` or `weights.py`, so no hash-locked file changed and no print is
affected. Three defects found in the audit trail, none fixed in this commit, because the
measurement is the case for the fix and a fix landing beside its own justification is
harder for anyone else to check.

- **Found, not fixed: `interconnect` is 100% populated and 0% observed.** Of 7,798 stored
  observations, none carries a value read from a field a source disclosed. 57.6% carry a
  constant hardcoded in a collector (`gpuhunt_.py` and `static_yaml.py` both write a
  literal `"NVLink"`; `runpod.py` and `vast_ai.py` take one from a `GPU_MODEL_MAP`). The
  other 42.4% is parsed out of a SKU or instance-name string. Remedy: split the column
  into an observed value plus a provenance marker, and let the observed value be null
  when nothing supplied one. On today's data that makes it null on every row, which is
  the honest reading.
- **Found, not fixed: 805 rows contradict themselves.** 13.4% of all SXM rows assert
  `gpu_model` ending in `_SXM` and `interconnect='PCIe'` at once, which is impossible:
  the two are mutually exclusive form factors. 123 are H100, 682 are A100. They come from
  `azure_retail._interconnect`, whose `else` branch returns `"PCIe"` for any SKU failing
  two substring tests, including `Standard_ND96is_H100_v5` — an HGX node with NVLink 4.0
  between its GPUs. Remedy: return null on an unrecognised SKU rather than guessing.
- **Found, not fixed: the column holds two incommensurable axes.** `NVLink`/`NVL`/`PCIe`
  describe the intra-node bus; `InfiniBand`/`Ethernet` describe the inter-node fabric.
  Only Azure ever produces the second, 678 rows of 7,798, so for eight of nine providers
  the fabric is not unknown but unrepresentable. Remedy: two fields.
- No source in the panel discloses a fabric, power envelope or thermal limit. Across all
  7,798 raw payloads the count mentioning InfiniBand, RoCE, NVSwitch, TDP, watts, cooling,
  fabric, bandwidth or Gbps is zero.

## Canonical domain — 2026-09-07 — no methodology change

`thecomputeindices.com` was registered and is now the canonical home. No hash-locked file
changed and no print is affected; this is publishing plumbing.

- **Canonical URLs, social cards and structured data.** Every page now carries
  `<link rel="canonical">`, Open Graph and Twitter card metadata, and a JSON-LD graph
  (Organization, WebSite, WebPage, plus Dataset on the dashboard). Before this the site
  lived at two host-shaped URLs with no canonical, so the mirror competed with the
  canonical site for the same content, and a shared link rendered as a bare grey URL.
  The home page's canonical is the bare domain, not `/index.html`, because that is the
  URL people actually link to.
- **`sitemap.xml` and `robots.txt` are generated**, the sitemap from the list of pages
  actually written, so a new page cannot be published and then left out of the index.
  `lastmod` is the print date rather than the build timestamp: the site regenerates daily
  whether or not anything changed, and claiming every page changed every day is how a
  sitemap gets ignored. `components.html` is disallowed — 164 KB, linked from nowhere.
- **`site/assets/og-card.png`**, rendered from `tools/og-card.html` through headless
  Chrome so it uses the real brand faces rather than an approximation. It carries no
  price: platforms cache a card for days, and a stale number presented as current is the
  one failure this project does not accept.
- **`CITATION.cff`** added, pinned to the methodology version rather than the package
  version, since it is the methodology that identifies which construction produced a
  print.
- **One `<script src>` now exists**: Vercel Web Analytics, at the same-origin path
  `/_vercel/insights/script.js`. Vercel already serves the canonical site and so already
  sees every request to it, so this reaches no party that was not already in the path —
  the claim the site makes, that no visitor's IP reaches a third party, is unchanged. It
  is inert on the GitHub Pages mirror, where the file does not exist, and inert
  everywhere until analytics is switched on in the Vercel project.
  `test_pages_are_self_contained` now permits exactly this one path and fails on any
  other, including a second copy of it.
- **`site/404.html`.** An unmatched path used to fall through to the host's default,
  which on Vercel is an unstyled white page — the worst place for a dark-only site to
  drop its theme. Both hosts serve `404.html` automatically, so this needed no routing
  change. It is noindex and absent from the sitemap.
- Repository URLs point at `markrusch/Compute-Indices`, and the published attribution
  string in DATA-TERMS.md §6 now names the domain. Anyone who cited the old Pages URL
  still resolves: GitHub redirects a renamed repository permanently.

## Unreleased — 2026-09-07 — no methodology change

None of the five hash-locked files changed, so `methodology_version` stays at
`0.3.0-dev` and no print computed to date is affected. Added a repeatable process for
finding new price sources, and ran it once.

- **New: `config/source_registry.yaml`.** Every price surface the project has screened,
  including the rejections, each with the reason and a `recheck` line naming what would
  change the answer. 29 rows against the 10 in `SOURCES.md`, because most rejections here
  are conditional and conditions expire.
- **New: `config/regions.yaml`.** Thirteen region blocks, one published (EU/EEA) and eight
  shadow. A shadow block's prices are collected and stored and published nowhere; the
  reason is in the file's header. Neither register is read by the calculation path, so
  neither is hash-locked. `tests/test_sources.py` asserts the EU_EEA block still matches
  `factors.yaml`, so they cannot drift apart quietly.
- **New: `python -m tci.run sources`.** Register, review clock, per-block coverage, silent
  live sources, unclassified provider names, and stored rows whose region never resolved
  to a country.
- **gpuhunt region map widened from 25 regions to 90.** 1,518 rows had been collected,
  stored and dropped for want of a country mapping, including London three times over and
  288 observations of gcp `asia-southeast1`. Costs nothing: the package downloads whole
  catalogs and queries them locally. Changes no published print, because `normalise.py`
  still filters on `eu_eea_countries`. GovCloud, AWS Local Zones and the China regions
  stay unmapped on purpose, each for a reason recorded in the collector.
- **Found, not fixed: `factors.yaml` has never contained Norway.** YAML 1.1 reads the bare
  token `NO` as boolean false, so `eu_eea_countries` holds `False` where it should hold
  `'NO'` and all 126 stored Norwegian observations have been dropped by the country
  filter since azure `norwayeast` started reporting on 2026-08-16. The fix is one
  character, but adding a country to the constituent population is a minor methodology
  change under GOVERNANCE.md §1 and needs a version bump plus one publication's notice.
  A strict xfail in `tests/test_sources.py` will fail the moment it is fixed.
- **Found, not fixed: `gpuhunt_.py` drops offers below 8 GPUs at collection.** The
  methodology floor has been 2 since v0.3.0, so the collector has been applying a
  stricter threshold than the published unit, before storage, on a source that cannot be
  re-collected. Same governance path as the Norway fix and they should share one notice.

Full scan report, including the five candidates found: `research/source-scans/2026-09-07.md`.

## 0.3.0-dev — 2026-08-16

A structural rebuild. Validation against the stored observations showed the v0.2.0 index
was measuring its own sampling rather than the market: over 14 collection days the
published headline moved +10.03% while the matched-pair market move was **+0.00%**, and
a +10% shock to four of six constituents moved the print by **exactly 0.00%**. The root
cause was not the estimator but the unit definition. Changes, in order of impact:

- **Node-size floor 8 → 2 GPUs** (`filters.min_gpu_count`). The 8-GPU floor admitted
  marketplace inventory on **1 collection day in 10** and discarded essentially all price
  discovery: vast.ai posted 9 distinct EU H100 prices spanning +12.3% (~179% annualised
  vol) and almost none of it reached a print. Marketplace supply is 1/2/4-GPU. Measured
  within one venue on one day, the per-GPU discount **saturates at 2 GPUs** (1×=1.000,
  2×=0.951, 4×=0.916, 8×=0.916), so 2/4/8-GPU offers are comparable within ~4% and need
  no adjustment, while the ~9% 1-GPU small-order premium stays excluded rather than
  normalised away. **Effect on the level**: the headline now responds to marketplace
  price moves at all.
- **Aggregation unit: offer, not provider.** A weighted median over ~6 providers has
  ∂I/∂p = 1 for one name and 0 for every other, and steps discontinuously when the 50%
  crossing point moves. A capacity-weighted median over many offers is the SOFR
  construction — locally smooth, and it always lands on a price someone actually quoted.
- **Market-segment segregation.** The constituent distribution is bimodal (measured
  separation **5.4 sd** between the neocloud/marketplace cluster and the hyperscaler
  catalog cluster); a mean across that gap falls in an empty interval and prices nothing.
  The headline population is marketplace + neocloud; hyperscaler catalog rates move to
  `EU-CRI-H100-HS`, where they are the correct object of measurement. New series
  `EU-CRI-H100-NC` and `EU-CRI-H100-HS`; `EU-CRI-H100-CLOUD` is retired.
  **Effect on the level**: removes AWS/GCP catalog rates from the headline.
- **Count-based trim replaces percentile winsorising.** `winsorise_pct: [5, 95]` was a
  **no-op for the entire history of the index** — at n=6, nearest-rank p5/p95 *and*
  p10/p90 both resolve to (min, max) and clamp nothing; percentiles only begin binding
  at n≥10, and even there only on the upper tail. Replaced with clamping the k highest
  and k lowest, k by panel size.
- **Provider weighting is tier-only.** Capacity is unobservable for every list source, so
  `default_capacity: 8` made AWS and Seeweb identical while giving vast.ai — which
  honestly discloses a real 2-GPU offer — a *lower* weight than either, inverting the
  hierarchy the executable multiplier exists to express. Capacity still weights offers
  *within* a provider, where it is genuinely observed. Scheduled weight reviews and the
  `bootstrap_weights` / `no_weight_history` flags are retired from the calculation path.
- **No assumed variant factors.** `H100_NVL_94GB: 1.0 # default until measured` is
  removed; H100 PCIe becomes its own class rather than being folded into SXM. A factor
  may enter only when measured from same-venue, same-day, same-SKU pairs. Measured
  candidates are published under `measured_factors` and are *not* in the calculation path.
- **FX look-ahead fixed.** `latest_rate()` returned the globally latest ECB rate with no
  date bound, so backfilled prints for 2026-07-18/19 were computed with a rate published
  on 2026-07-21. Replaced with `rate_for(conn, date)` (`fx_date <= date`), regression
  tested. The EUR leg is now stated as **T-1**: the ECB publishes ~14:00 UTC, after the
  11:00 UTC cut-off, so same-day FX was never achievable. Providers quoting natively in
  EUR are converted from the native amount at print time rather than at collection.
- **New classes and series**: H200, B300, H100-PCIe. New sources: Scaleway (public
  Instance API, French/sovereign, also carries B300 in the EEA) and Azure Retail Prices
  (10 EEA regions). Switzerland is **not** in the EEA and is excluded from both.
- **Scope statement corrected.** Regulation (EU) 2025/914 (applying 1 Jan 2026) removes
  non-significant benchmarks from BMR Titles II–VI, but new Article 2(1c) separately
  applies Article 19 to *any commodity benchmark based on contributed input data*, exempt
  only below EUR 200m average notional over 12 months. The research-publication
  disclaimer is retained, and the settlement-grade preconditions are now published and
  falsifiable rather than implied.
- 2026-09-04 (still 0.3.0-dev, pre-launch): **methodology lock rehashed for an editorial
  change — no numeric effect.** The project was licensed (Apache-2.0 for the software,
  CC BY 4.0 for the documentation, separate terms for the index data), which added a
  two-line SPDX/copyright header to every source file including three hash-locked ones:
  `index.py`, `normalise.py`, `weights.py`. The diff is 6 inserted comment lines and zero
  deletions; the golden print, weighting, normalisation, trim and estimator tests all
  reproduce their pinned values unchanged. `methodology_version` is deliberately **not**
  bumped: this is editorial under §1's patch definition, and a bump would discard the
  stored weight review (`_load_review` drops a review whose methodology version differs)
  and force a recomputation for a licence header. Recorded here because the lock hash
  moving without a version change is exactly the kind of thing an audit trail exists to
  explain.

## Mobile layout — 2026-09-06 (presentation; desktop unchanged)

The site had responsive rules but no mobile layout. Measured in headless Chrome at 320,
375, 414, 768 and 1280px across all five pages, before and after.

- **Nav collapses behind a Menu button below 860px**, built from a checkbox and its
  label so it opens with no JavaScript. The checkbox is `opacity:0` rather than
  `display:none` on mobile, which keeps it in the tab order: `display:none` would have
  left the menu working by mouse and unreachable by keyboard. Links become full-width
  44px rows; measured at 44px with the menu open.
- **Sticky chrome cut from ~92px to 60px.** Only the masthead bar stays stuck on mobile;
  the ticker band scrolls away. On a landscape phone the bar unsticks entirely.
- **The as-of stamp is no longer hidden.** A leftover one-line media query was hiding
  `.tickerbar__stamp` below 720px, which was the only piece of live state the small
  screen was not shown, and it is the cell the refresh script rewrites. It now wraps onto
  its own row.
- **Sticky offsets are tokenised** (`--sticky-h`). Anchor targets were hard-coded to the
  desktop header height, so every link from a table of contents mis-scrolled on mobile.
- **Fixed real horizontal overflow.** Citation URLs in the footnote strip are unbreakable
  130-character tokens; at 375px one of them was pushing the document to 645px of
  scrollable width. All five pages now measure zero overflow at every tested width.
- The headline table drops its Region column on mobile (constant "EU/EEA", already
  stated in the section dek) and lets the gap-reason column wrap, which is what removes
  the last horizontal scrollbar.
- Also fixed a pre-existing bug at all widths: a gap-reason chip is longer than a 220px
  tile and `.chip` is nowrap, so the text was being clipped in every sub-index tile.

Nothing is hidden on mobile that the desktop shows, apart from the decorative hero wave
and a constant table column; a test now pins that list.

## Research notes revised for house voice — 2026-09-06 (prose; one correction)

All three research notes were rewritten against STYLE.md and the Wikipedia-derived
"Signs of AI writing" pattern set. Prose only. Every figure, date, table, citation and
finding was held fixed and the invariance was checked mechanically, by diffing the
multiset of numbers, money amounts, percentages, ratios, dates, footnote markers, URLs
and code spans between the old and new text.

- **Notes 2026-01 and 2026-02 now use "I" rather than "we"** (17 occurrences). STYLE.md
  has always required it: the project is one person, and the plural was a tell.
- **Em and en dashes in prose: 25 → 3, 26 → 6, 35 → 3.** STYLE.md budgets "one or two a
  post"; the notes were running roughly one every 70 words. What survives is numeric
  ranges, the cited IEA report title, and the sign-off.
- **One factual correction, in note 2026-03.** The note said RunPod "moved three times in
  35 days". Three distinct prices imply at least two transitions, not three, and the data
  shows exactly two (2026-08-05, $2.99 → $3.29; 2026-09-04, $3.29 → $3.49). Corrected to
  "twice". This is a correction to a published note and is recorded here rather than made
  silently.
- **One mislabelled table header, in note 2026-01.** The column reading "Distinct prices
  observed" contained prices, not counts. Relabelled "Price(s) observed, USD/GPU-hr". No
  cell value changed.
- The notes keep their original `EU-CRI` naming in source. They record what was true when
  written, and the site rebrands their prose at render.

## Repository rename — 2026-09-06 (lock rehashed, editorial, no numeric effect)

The Python package was renamed to match the published brand: import `eucri` → `tci`,
distribution `eu-compute-index` → `tci-compute-index`, CLI `python -m eucri.run` →
`python -m tci.run`. The three GitHub Actions workflows were updated in the same commit
so the scheduled daily run never sees a half-renamed tree.

- **The lock was rehashed and `methodology_version` was deliberately not bumped.** Three
  hash-locked files (`index.py`, `normalise.py`, `weights.py`) changed, and the lock also
  hashes each file's relative path, which moved from `src/eucri/` to `src/tci/`. The
  content diff is **seven import lines and no logic**; the golden print, weighting,
  normalisation, trim, estimator and FX regression tests all reproduce their pinned values
  unchanged. This is editorial under GOVERNANCE.md §1's patch definition, and a bump would
  discard the stored weight review for an import statement. Same precedent as the SPDX
  headers on 2026-09-04. Hash `903fcfec…` → `5c61ce6b…`.
- **`data/eucri.db` is deliberately unchanged.** It is a storage path, not a brand
  surface, and renaming it would move a committed binary the daily job writes to. It is
  the one remaining `eucri` string in the tree.
- **Series identifiers are unchanged**: the database, `latest.json` and
  `index_history.csv` still key on `EU-CRI-*`. That rename is a separate governed change
  owing an old→new mapping and an effective date, and is not bundled here.
- **The collector User-Agent changed** from `EU-CRI-collector/x.y.z` to
  `TCI-CRI-collector/x.y.z`; SOURCES.md is updated to match, since it documents the UA as
  part of the collection basis.
- **Forward-looking documents carry the new name** (README, NOTICE, DATA-TERMS,
  GOVERNANCE, LICENSE-docs, STYLE, SOURCES, DESIGN, METHODOLOGY). This CHANGELOG and
  research notes 2026-01/02 are **not** rewritten: they record what was true when written.
  The site rebrands their prose at render instead, holding out code spans.
- The GitHub repository name and the `markrusch.github.io/Compute-Index/` Pages URL are
  **unchanged**, on purpose. That URL is the attribution target in DATA-TERMS §6, and it
  should change exactly once, when a real domain lands.

## Presentation — 2026-09-06 (no methodology change, no version bump)

The published site was rebranded to **TCI — The Compute Indices** and rebuilt on a new
visual system (dark ground, two-tone red, Outfit + JetBrains Mono). No calculation, no
config, no stored data and none of the five hash-locked files were touched; the
methodology lock is unchanged. Recorded here because the *names a reader sees* moved,
and that is the kind of thing an index owes an audit trail even when no number did.

- **Display rename, not a data rename.** The site publishes `TCI-CRI-*`; `daily_index`,
  `site/data/latest.json` and `index_history.csv` still carry the original `EU-CRI-*`
  keys. Renaming a stored identifier owes readers a published old→new mapping and an
  effective date (GOVERNANCE.md §1), so it stays a separate, governed change.
  `site.display_series()` is the single boundary where a stored key becomes a published
  name, and the Data page states the mismatch outright rather than leaving it to be
  discovered inside a download.
- **Embedded documents are rebranded at render time**, prose only: fenced blocks and
  inline code are held out, because `--series EU-CRI-H100` in METHODOLOGY.md is a
  database key a reader is meant to paste, not a brand.
- **One theme.** The brand's ground (#0B0C0D) is the only page background it allows, so
  the light palette and the Auto/Light/Dark toggle are gone rather than left inert. The
  site test now asserts the opposite contract: an OS set to light must render the same
  page.
- **Fonts are self-hosted** (`site/assets/fonts/`, SIL OFL 1.1) rather than loaded from
  Google's CDN. Same files, same subsets, same rendering — but the site keeps making
  zero off-origin requests, and no visitor's IP reaches a third party.
- **Two defects fixed on the way through**: the constituents table emitted
  `badge--l1/l2/l3` while the stylesheet defined only `badge--t1/t2/t3`, so seven tier
  badges per print rendered unstyled on the live site; and `#hero-usd`/`#asof`, which the
  refresh script rewrites every five minutes, had no `aria-live`.
- **New page**: `data.html` — downloads, series identifiers, terms in short, and the
  citation format. The settlement-grade precondition checklist on the governance page is
  parsed out of GOVERNANCE.md rather than retyped, and reports a condition the document
  is silent about as "not stated", never as met by inference.

## 0.2.0-dev — 2026-07-19

Adaptive, data-driven weighting — standard index procedure (scheduled reviews,
concentration caps, chain linking) adapted to a young, fast-moving market:

- **Scheduled weight reviews** (new `src/tci/weights.py`, hash-locked): constituent
  weights are recomputed each Monday from the trailing 28-day observation window —
  provider weight = median daily (qualifying capacity × tier multiplier) × presence
  ratio — and held fixed between reviews. Rationale: same-day capacity weighting let a
  single day's listings swing constituent influence; review weights make the weighting
  data-driven yet stable, and each review is stored append-only (`weight_sets`) and
  auditable via the new `weights` CLI command. Bootstrap rule below 5 collection days:
  same-day capacity weighting, prints flagged `bootstrap_weights`.
- **Concentration cap**: no constituent above 25% of a print's weight; excess
  redistributed pro-rata; included weights published as shares summing to 100.
  Rationale: dropout sensitivity showed a single marketplace (vast.ai, 53% of headline
  weight) could set the median alone; the memo's own rule ("if any single source moves
  the index >5%, cap its weight") is now structural, as in mainstream commodity
  benchmarks. **Effect on the level**: the headline no longer prints the dominant
  marketplace's ask when that venue alone crosses 50% of weight.
- **Model classes**: the unit definition generalises to classes (H100, A100, B200),
  each with a reference variant and published per-variant factors (replaces the flat
  `adjustment_factors` map). New class series `EU-CRI-A100` / `EU-CRI-B200`, published
  once they clear the same ≥5-provider gate.
- **EU-CRI-COMPUTE**: chain-linked composite of class series (base 100). Class basket
  shares = observed qualifying capacity share at each review (floor 5% / cap 75% when
  ≥2 classes are eligible). Chaining means reweights never jump the level, and the
  basket migrates across hardware generations without methodology changes.
- Governance clarification: a scheduled weight review executes a fixed published
  formula with no discretion — it is a data update, not a methodology change; the
  formula and its parameters remain hash-locked.

## 0.1.0-dev — 2026-07-18

Initial construction. Unit definition, filters, weights, and aggregation per the EU-CRI
methodology memo (17 Jul 2026):

- Unit: H100 SXM 80GB GPU-hour, on-demand, 8-GPU NVLink node, EU/EEA datacenter,
  excl. storage/egress; USD primary, EUR at ECB reference rate.
- Aggregation: per-provider representative price (min executable ask, else list price),
  winsorised 5/95 (nearest-rank, clamp), capacity-capped weighted median
  (cap 64, default 8, executable ×2), minimum 5 providers.
- Deviations from the memo, deliberate: static entries excluded (not just warned) when
  `last_verified` > 90 days; junk-listing guards (price band $0.25–$25.00, ≥8 GPUs,
  datacenter-verified only); >30% day-over-day constituent moves flagged for review.
- Governance: append-only observations and prints (trigger-enforced), constituent-level
  audit table, METHODOLOGY.lock hash guard in CI.
- 2026-07-18 (still 0.1.0-dev, pre-launch): capacity weighting tightened after the
  first live print — capacity counts as observable only for executable marketplace
  listings; list-price catalog rows always carry the default weight. Rationale: a
  hyperscaler catalog enumerating one instance type across N regions is not N units
  of available capacity, and the sum rule let aws/azure/gcp each hit the 64-GPU
  weight cap and set the median. Also: known sub-node configurations (e.g. 1x H100
  instances) are excluded at any tier, not only for executable asks.
