# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

TCI (The Compute Indices) publishes a daily reference price for renting GPU compute in the
EU/EEA. A Python pipeline collects public prices into SQLite, computes the index, and
regenerates a static site from the database. It is a published benchmark, so most of the
constraints below exist for one reason: to make it impossible to quietly change a number,
or to let a wrong or stale one reach print.

Read `GOVERNANCE.md` §1 before touching the calculation path, and `STYLE.md` before writing
prose.

## Commands

Windows uses `.venv/Scripts/python.exe`; on Linux and in CI it is plain `python`.

```bash
pip install -e .[dev]

python -m tci.run record sync                  # build data/eucri.db from data/record/ first
python -m tci.run record commit --label L      # the database's new rows as a verified batch
python -m tci.run record verify                # check the chain, rebuild, compare
python -m tci.run record build --db PATH       # a fresh database from the record
python -m tci.run migrate                      # create/upgrade data/eucri.db
python -m tci.run daily [--date YYYY-MM-DD]    # collect + compute + regenerate site, CSV, charts
python -m tci.run backfill --from D --to D     # recompute prints from STORED observations only
python -m tci.run constituents --date D [--series S]   # per-print audit table
python -m tci.run weights [--date D]
python -m tci.run validate                     # dropout sensitivity + check-series correlation
python -m tci.run post                         # regenerate site/substack_post.md
python -m tci.run docs                         # regenerate METHODOLOGY.md + METHODOLOGY.lock
python -m tci.run sources [--due|--status S|--block B]   # source register + region coverage
python -m tci.run intake [--date D] [--backfill]   # collected-to-print funnel, per rule
python -m tci.run reproduce [--date D] [--published]    # recompute stored prints, check digests
python -m tci.run contrib validate|ingest|aggregate    # contributed term prices (private store)
python -m tci.run intraday sweep [--force] [--source S]   # read the sources that are due
python -m tci.run intraday path|settle [--date D] [--series S]   # replayed index, window mean
python -m tci.run intraday build|verify|status # page + data; check the store; source health
python -m tci.run intraday ingest              # build data/intraday.db from the log (not committed)
python -m tci.run health [--date D]            # what is wrong in the record today (exit 3 if anything)

pytest                                         # about 900 tests
pytest tests/test_site.py::test_pages_are_self_contained -q    # a single test
pytest -k "gap or revision" -q
ruff check src tests
mypy src/tci                                   # strict only on tci.index and tci.normalise
```

`backfill` never re-collects: these collectors report live market prices, not history, so a
past date cannot be honestly re-collected.

CI runs ruff, then mypy, then pytest. The daily GitHub Action runs at 11:00 UTC and commits
a new batch under `data/record/` and `site/` back to `main`, so **pull before you push**, then
`record sync` — a force-push here destroys real published pricing history.

## Architecture

One direction, and each stage earns its place:

`collectors/*.py` → `observations` → `normalise.py` → `index.py` → `daily_index` +
`constituents` → `outputs/*.py` → `site/`

- **Collectors** are fail-soft and make one request per source per day. A collector that
  breaks yields nothing rather than guessing. `runpod.py` is the reference for documenting
  a source's quirks in the module docstring.
- **`normalise.py`** applies the unit definition (EU/EEA only, node-size floor, price band,
  staleness). **`index.py`** aggregates. Together these are the calculation path.
- **`commands.py`** owns series definitions and revision/storage logic. Series predicates
  live here, not in `index.py`: `compute_print` does not filter by model class, so calling
  it directly across all models produces a meaningless number.
- **`outputs/site.py`** (~2,700 lines) generates every page from the database at build
  time. Every number is baked into the HTML, and the pages work with JavaScript disabled.
- **`sources.py`** is off to the side of that pipeline and reads no prints. It loads
  `config/source_registry.yaml` (every source ever screened, rejections included) and
  `config/regions.yaml` (region blocks; one published, eight shadow) and reports coverage
  against them. Neither file is hash-locked. The monthly process that maintains them is
  `.claude/skills/source-discovery/`.

- **`intraday.py`** is beside the pipeline, not in it. The hourly `intraday.yml` workflow
  reads each source at the cadence in `config/intraday.yaml` and appends to
  `data/intraday/YYYY-MM/YYYY-MM-DD[.N].jsonl`, append-only and hash-verified on every
  read. Every guard in it (per-source timeout, sweep budget, backoff, segment rotation
  past a damaged file, per-point gaps) exists so a failure costs one source, one file or
  one point and never the sweep or the 11:00 run; keep new code inside that shape. The
  index is then replayed at each read through `commands.print_definitions` →
  `normalise` → `compute_print`, so the replay and the fixing cannot drift apart.
  `outputs/intraday_page.py` renders `site/intraday.html`. Never store an intraday read
  in `observations`: `_observations_for_date` takes every row dated that day, so it
  would enter the 11:00 print without a version. The hourly job opens `eucri.db`
  read-only and never commits it. The log is the record; `intraday ingest` loads it into
  `data/intraday.db` for SQL (`intraday_db.py`), a separate file that is never committed.
  Migration 0013 moved those tables out of `eucri.db`: they took it past GitHub's 100 MB
  file limit, and eleven daily pushes were refused before anyone noticed. Between 10:40 and 13:00
  UTC the hourly job reads nothing the fixing has not read that day, so it can never
  spend a rate limit the 11:00 run needs.

### Two naming systems, deliberately

The database, `site/data/*` and the CSV still use the original **`EU-CRI-*`** series keys,
and the file is still `data/eucri.db`. The published site says **`TCI-CRI-*`**. Renaming
stored identifiers is a governed event needing an old-to-new mapping and an effective date,
not a reskin, so it has not happened yet.

`site.py::display_series()` and `_rebrand_doc()` are the only two places that translation
happens. Do not rename series keys anywhere else, and never rebrand inside a fenced code
block — commands shown on the site have to stay pasteable. Two tests enforce this.

## Invariants

Breaking one of these either fails CI or silently publishes something false.

**A gap stays a gap.** A session below the provider gate publishes null plus a reason in
words. Never interpolate across a missing print, never carry a value forward, and never let
a live surface show an older print as current — that distinction is why `current_print()`
exists alongside `latest_print()`. This is the one failure mode the project cannot afford.

**The record is `data/record/`; `data/eucri.db` is built from it.** GitHub refuses a file
at 100 MB, and a day whose push is refused is lost: a collector reports today's price, so
the session cannot be collected again. The database reached 97.9 MB on 4 December 2026,
so it stopped being committed. Each commit adds one gzip'd JSON-lines batch
(`data/record/<YYYY>/<seq>-<stamp>.jsonl.gz`, chained by sha256, never rewritten), and
`record sync`, which every workflow runs first, builds the gitignored database from them
(`tci/record.py`). `record commit` refuses a deleted row or a changed row in an append-only
table, and keeps a batch only after a replay of it reproduces the database's digests. The
daily job fails a batch over 50 MB and uploads the database and the batches as a run
artifact whenever its commit does not land. Never add a table to the record that copies
something already committed elsewhere.

**The database is append-only.** Triggers block UPDATE and DELETE on `observations`,
`daily_index`, `weight_sets` and, from migration 0014, `constituents` (the price index
chains from its stored rows). A correction is a new revision. Every read must take
`MAX(revision)` per `(date, series)` or it will republish a value that was withdrawn.

**The methodology is hash-locked and versioned by date.** The lock covers the head
parameters (`config/factors.yaml`, `config/sovereign.yaml`), `config/methodology/succession.yaml`,
and `src/tci/index.py`, `src/tci/normalise.py`, `src/tci/weights.py`, `src/tci/chain.py` (from
v0.12.0, the price index), plus one hash per frozen
version under `config/methodology/<version>/`. A print is computed under the version live on
its date, so **always pass `for_date` to `config.load_factors` in anything that computes a
print**; the head can be an announced version that is not yet in effect. A new version: freeze
the current head into `config/methodology/<head>/`, edit the head, bump `methodology_version`,
add the version to `succession.yaml` with its notice's effective date, add the notice to
`config/notices.yaml`, a CHANGELOG entry, then `python -m tci.run docs`. Never edit a frozen
snapshot; the lock refuses it. The `-dev` exemption ended at v0.4.0.

**Do not schedule versions weeks out.** The notice rule needs one day: the effective date
may be the day after the announcement. Give a new version the earliest date that rule and
the queue allow, normally a day or two after the last announced version, and set a later
one only for a stated reason: a collector that needs history first, or a change a reader
needs time to prepare for. Versions take effect in order and every frozen snapshot is a
full parameter set, so a far-off version blocks whatever comes after it: a series added
behind it cannot print before it, because the snapshot in between would switch the series
off again. When the queue is in the way, bring the queued versions forward, as was done
on 27 September 2026 (0.7.0 and 0.8.0 moved from 8 and 22 October to 2 and 3 October).
That is only allowed while no print exists under the version being moved: its notice then
says the date changed, its recorded hash is removed from `METHODOLOGY.lock`, and
`python -m tci.run docs` records it again.

**The panel decides admission.** `panel` in factors.yaml names every (provider, collector,
class) that may reach a print. A new collector stores rows without moving anything; do not
add it to the panel outside a new version. Tests of calculation mechanics that use invented
providers use the `unpanelled` fixture.

**Code changes must reproduce the record.** `tests/test_reproduce.py` recomputes every stored
print from stored observations and checks every published digest. If it fails after a code
change, the change alters published numbers and is a methodology change, not a refactor.

**Contributed prices never enter the repository.** `tci.contrib` stores them in a private
database outside the repo (`TCI_PRIVATE_DIR`, default `~/.tci-private`) and refuses a path
inside it. Only `contrib aggregate` output, which carries counts and suppressed cells but no
contributor or single quote, may be written to `site/data/term/contributed.json`. The term
tables (`tci.term`, `term.html`) are research outputs and are not in the calculation path.

**`src/tci/vendor/computable/` is vendored upstream code** (Apache-2.0). Keep it byte-identical
to upstream apart from import paths; TCI's judgements about those rows live in
`collectors/computable_sources.py`. It is excluded from ruff and mypy on purpose.

**`site/*.html` is generated — never hand-edit it.** Change `outputs/site.py` or
`site/assets/{tokens,site}.css` and rerun. Editing the HTML means the next daily run
silently reverts you. One page is not generated: `site/components.html`, the design-system
gallery, is maintained by hand beside `DESIGN.md`, linked from nowhere and `Disallow`ed in
robots.txt. It is the only exception, and `tests/test_pipeline_smoke.py` is where the list
lives — a page that stops being generated has to be added there deliberately, not
discovered later.

**The site makes no external requests.** No stylesheet link, no script `src`, no `@import`,
no off-origin `url()`. Fonts are self-hosted and charts are hand-rolled inline SVG. The
stylesheet is inlined into each page, so `url()` resolves against the *page* — hence the
`{FONTS}` placeholder that `_css(prefix)` substitutes per page depth.

**One theme.** `#0B0C0D` is the only page background. There is no light palette, no
`prefers-color-scheme` block and no `data-theme` stamp; tests assert their absence.

**Two reds, never inverted.** Wine `#650304` fills large shapes; bright red `#FF0000` is
rationed to small marks. `DESIGN.md` §3 carries the chart prohibitions — notably no area
fill under a truncated axis, and colour is never the only channel.

When changing the site, verify at mobile widths as well as desktop. Headless Chrome clamps
its window to about 485px, so `--window-size=390` yields a cropped desktop render that
looks like a broken phone layout; use a 390px iframe to get a true viewport.

## Writing

Everything written here — research notes, CHANGELOG entries, commit messages, code
comments, site copy, docstrings — must read as though a person wrote it. That is not a
stylistic preference. The project's credibility rests on it, which is why `STYLE.md` exists
and why it says the fastest way to lose the credibility the methodology is built to earn is
to sound like everyone's LLM-generated finance blog.

**Run the `humanizer` skill** over any prose longer than a paragraph before committing it.

**Never publish internal reasoning.** Anything the public reads — a research note, site
copy, the methodology or governance pages — states findings and positions, not the process
that produced them. No narration of what was tried, how it felt, what surprised you, what
you plan to fix next, in what order, or why publication was timed a certain way. A
remediation plan inside a published document reads as an internal file that escaped.

Where that material belongs: a defect and its remedy go in `CHANGELOG.md` as
found-not-fixed; a procedure goes in `GOVERNANCE.md`; a change that will move a print gets
a notice in `config/notices.yaml` before it takes effect. If a published finding implies
work, state the finding and stop.

The two registers are different and the distinction is load-bearing. The **newsletter** is
one person with a voice, per `STYLE.md`. A **research note** is the institution speaking:
institutional byline, no first-person process, essay structure with unnumbered prose
headings. `.claude/skills/research-note/SKILL.md` has the full rules and a
pre-publication checklist — load it before writing anything in `research/`.

`STYLE.md` is the authority. The tells it bans:

- The rule-of-three reflex. Real reasoning is lumpy: sometimes one reason, sometimes five,
  and the second runs three sentences while the first runs one.
- "It's not just X, it's Y" and its cousins. If the second half is true, just say it.
- Throat-clearing openers. Start with the number or the thing that happened. Cut the first
  paragraph of every draft and check whether anyone would miss it.
- The neat bow. A section may end on an open question or an unresolved number.
- Reflexive hedging. Flag specific uncertainty ("n=6 is thin, one dropout moves this"),
  never generic uncertainty.
- Em-dashes standing in for a real sentence break. One or two per piece.
- Uniformly even paragraph lengths. Let some be one line.
- Stock phrases: "it's worth noting that", "at the end of the day", "in conclusion", "the
  landscape of", "leverage"/"unlock"/"harness" as verbs, "game-changer".

Instead: lead with a specific number, vary sentence length on purpose, use "I" rather than
"we" (this is one person's pipeline), show the mess including bugs found and fixed, and
commit to a figure rather than a qualifier. "seeweb prints $2.16, AWS prints $7.36, same
hour, same continent" — not "prices vary quite a bit". Numbers carry two decimals and their
unit every time: $3.25/GPU-hr.

**Never invent a number, a citation or a source.** Every figure in a research note comes
from a query against `data/eucri.db` that the note itself makes reproducible, and every
external claim carries a reference that has actually been checked. Where the data does not
support the point, publish the negative result — several existing notes do exactly that.

Code comments follow the same rule: explain *why*, and especially which failure motivated
the code. `runpod.py`, `site.py::current_print()` and the migration triggers are the house
standard.
