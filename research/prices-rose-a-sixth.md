# European H100 sellers raised prices by 15.94% this autumn. The reference print rose 25.79%.

**From 22 September to 4 December 2026, four of the seven fixed-price sellers in the EU/EEA H100 panel raised their own prices, by between 14.3% and 65.3%; the other three changed nothing. Matched seller by seller, that is a rise of 15.94%. The reference print rose 25.79% over the same sessions, which is exactly one seller's change, and eight of its nine moves above 2% fell on sessions when a seller had gone out of stock or come back.**

TCI Research Note 2026-06 · 5 December 2026 · The Compute Indices

---

## Abstract

TCI-CRI-H100, the EU/EEA reference print for an H100 SXM GPU-hour, read $3.49/GPU-hr on 22 September 2026 and $4.39/GPU-hr on 4 December. The rise of 25.79% is RunPod's: RunPod moved from $3.49 to $4.39 over the same period, and its price was the print on both dates. Across the 63 printed sessions in the window, RunPod's price was the print on 36, alone or tied with Lambda. On 17 sessions the print was DigitalOcean's $4.41/GPU-hr, a price DigitalOcean has not changed since it entered the panel; on 12 of those 17 the print sat on a weight tie that the published value broke upwards, as the limitations section sets out.

The sellers did different things.
- **Verda** raised its on-demand price on most days, from $3.37 to $5.56/GPU-hr (+65.3%).
- **RunPod** rose 25.8%, in two steps.
- **Nebius** rose 16.9%, in one step on 1 October.
- **Lambda** added $0.60/GPU-hr to every node size on 16 November, between 14.3% and 15.0% depending on size.
- **DigitalOcean, Scaleway and Seeweb** did not change a price in the currency they quote.

Compared product by product, in each seller's own currency, with each seller counted once, those changes compound to 15.94%.

The two figures answer different questions. The reference print says what the seller at the middle of the panel charges today, among the sellers that can sell today. The matched figure says how much sellers changed their prices. On a panel of seven or eight sellers the two separate by ten percentage points in ten weeks. This note measures where the gap comes from. Research Note 2026-01 found the same mechanism in August, when the headline moved 10.03% and the matched-pair move was 0.00%, and v0.3.0's response was to aggregate over offers rather than over providers. Four months later the panel is still too thin for that to be enough.

## One seller's price, every session

The reference print is a lower weighted median. On a panel of seven or eight sellers, with most sellers quoting one or two node sizes, the median always lands on one offer. A change in any other seller's price moves the print by nothing, unless that change carries the seller across the middle. A change in the setting seller's price moves the print one for one.

The day's admitted offers, recomputed from the stored record, show which offer the print landed on in each of the 63 sessions from 22 September to 4 December:
- RunPod's price was the print on 36. On 22 of those it was tied with Lambda's 8-GPU price.
- DigitalOcean's was the print on 17, twelve of them on a weight tie broken upwards (see the limitations).
- Scaleway's was the print on 7, six of them its 2-GPU price.
- Verda, Nebius and vast.ai each set it once.

A print that equals one seller's price inherits that seller's habits. RunPod reprices rarely and in large steps. DigitalOcean has not repriced at all. The reference print was therefore flat on 41 of 62 steps (38 under the stated tie rule), and moved by more than 2% on 9.

## What moved it

Each of the nine moves above 2% can be compared with the set of sellers on either side of it.

**Eight coincided with a seller entering or leaving the panel.**
- 24 September, +8.2%, and its reversal on 26 September, −7.2%: RunPod and vast.ai went out of stock and came back.
- 28 September, +4.3%, and 29 September, −2.4%: vast.ai left the panel and came back.
- 5 October, +6.5%: vast.ai left the panel.
- 9 November, +10.5%: RunPod showed no 2-, 4- or 8-GPU stock, and the middle of the panel became DigitalOcean's $4.41.
- 11 November, −9.5%: RunPod returned at its unchanged $3.99.
- 12 November, +12.8%: RunPod left again, and a vast.ai offer above the middle joined.

On these sessions the only continuing seller that changed its price, where any did, was Verda. Its change was 1.0% each time, the size of its usual daily step. On the one session among them where Verda's price was the print, 29 September, Verda had not changed it that day.

**One was a repricing.** On 9 October RunPod moved from $3.49 to $3.99 and the print moved with it, +7.9%.

The changes that did not move the print are as telling as the ones that did:
- **Nebius**, +16.9% on 1 October: it sat above the middle on both sides of its change.
- **Lambda**, +15.0% on its 8-GPU nodes on 16 November: the print was RunPod's that day, and Lambda's new price sat above it.
- **Verda**, +65.3% across ten weeks: none of it reached the print.

Of the four sellers that raised prices, the reference print registered RunPod, the seller that sets it most often, and none of the others.

Stock is information, so none of this is an error in the print. A buyer on 9 November could not rent RunPod's H100 nodes, and a print without RunPod that day describes the market that buyer faced. The asymmetry is what matters. Only the sellers that publish stock can leave the panel when sold out, and of the eight in this panel only RunPod and vast.ai do. The rate-card sellers stay in whatever their stock, because nothing they publish says otherwise. So the print's large moves come almost entirely from the two sellers whose stock is visible.

## Who changed prices, in their own currencies

| Seller | Quotes in | Price on 22 September | Price on 4 December | Change | When |
|---|---|---|---|---|---|
| Verda | USD | 3.37 | 5.56 | +65.3% | most days, usually 1.0% |
| RunPod | USD | 3.49 | 4.39 | +25.8% | 9 October, and between 11 and 14 November |
| Nebius | USD | 3.85 | 4.50 | +16.9% | 1 October |
| Lambda | USD | 3.99 to 4.19 | 4.59 to 4.79 | +14.3% to +15.0% | 16 November |
| DigitalOcean | USD | 4.41 | 4.41 | 0.0% | none |
| Scaleway | EUR | 3.19 to 3.31 | 3.17 to 3.31 | 0.0% | none; an 8-GPU size added 6 November |
| Seeweb | EUR | 1.89 | 1.89 | 0.0% | none |

*Prices per GPU-hour in the quote currency. Where a seller prices node sizes differently, the range spans its sizes.*

Two things in this table are easy to miss.

The euro-priced sellers fell in dollars without changing anything. The ECB reference rate the print uses moved from 1.1490 to 1.0827 dollars per euro between the two sessions. Seeweb's unchanged €1.89 therefore went from $2.17 to $2.05/GPU-hr, and Scaleway's unchanged prices fell 5.8% in dollars. A dollar index of European prices carries the euro inside it. The matched figure is computed in each seller's own currency, so a seller that did not reprice contributes exactly nothing.

Scaleway added an 8-GPU H100 SXM instance on 6 November at €3.17/GPU-hr, below its 2- and 4-GPU prices of €3.31 and €3.19. A seller-level average reads that as a 0.83% price cut. It is a new product. The matched figure lets it enter at its own price, and it contributes no change until it reprices.

## The low end did not move

Seeweb was the cheapest seller in the panel on both dates, at €1.89/GPU-hr, unchanged since the index began reading Seeweb's price page on 15 September. The most expensive fixed-price seller went from DigitalOcean's $4.41 to Verda's $5.56/GPU-hr. In dollars, the highest fixed-price seller cost 2.03 times the lowest on 22 September and 2.72 times on 4 December.

The tightening this autumn was a repricing by some neoclouds, not by European sellers in general. The sellers with dynamic or frequently revised prices passed demand through: Verda daily, RunPod and Nebius in steps. The regional operators with annual rate cards did not, or have not yet. An index whose panel leans towards either group reports a different autumn, and the difference is a property of the panel rather than of the market.

## Outside the panel

Three outside observations point the same way.
- **Silicon Data:** its H100 rental index, which covers non-hyperscaler providers and is not regional, stood at $3.08/GPU-hr on 29 November 2026, 57% above its level a year earlier.
- **Nebius and Verda:** a European price comparison published on 8 October reported Nebius moving from $3.85 to $4.50/GPU-hr effective 1 October, and Verda from €2.95 to €3.48 between 24 September and 8 October, with OVHcloud and Scaleway unchanged.
- **Verda's own page** read $5.563/GPU-hr on demand and $2.782 spot on 5 December, the same figures the index collected the day before.

Neither outside series separates price from composition, and neither is a European series, so neither can confirm the size of the matched figure. They confirm its direction and where the rise came from: the sellers that reprice often.

## A price index beside the reference print

The matched figure is not a calculation made for this note. From methodology v0.12.0, effective 9 December 2026, it is published daily as TCI-CRI-H100-PI, beside the reference print. Its rules:
- **Membership:** exactly the sellers the reference print admits that day, minus vast.ai.
- **Comparison:** each seller's node sizes are compared with the same sizes on the last session on which that seller was part of the index, in the seller's own currency. A size that was not offered then enters without a relative.
- **Combination:** a seller's relative is the geometric mean over its matched sizes. The day's change is the equal-weight geometric mean over matched sellers, so each seller counts once.
- **Publication:** the index publishes when at least five sellers match. It gaps otherwise.
- **Base:** 100 on 22 September 2026, the first session of the current panel. Values before 9 December are recomputed from the stored record under the v0.12.0 rules and published as indicative.

vast.ai is excluded because its price is the best offer in a book of independently hosted machines. On the admitted EU H100 rows, no session listed more than one machine that had also been listed the session before. There is no same product to compare from one day to the next. vast.ai remains in the reference print, where an offer is a price a buyer could take that day.

RunPod is the one seller compared on a single price rather than by size. It publishes one per-GPU price whatever the node size, and the collector records the largest node in stock. Matched by size alone, RunPod's 14.3% rise on 9 October would never have entered the index: the node in stock changed from 8 GPUs to 2 that day and to 4 the next.

A seller that goes out of stock and comes back at a new price has its change counted once, on the day it returns. That is how RunPod's second rise entered: it was last part of the index at $3.99 on 11 November, was absent on 12 and 13 November, and returned at $4.39 on 14 November. The index moved 1.52% that day.

Over the 63 sessions the index moved by more than 2% on three days, and each of those moves was one seller's price:

| Session | Index move | Seller and change |
|---|---|---|
| 1 October | +2.40% | Nebius +16.9% |
| 9 October | +2.22% | RunPod +14.3% |
| 16 November | +2.12% | Lambda +14.7% across its three sizes |

Its path length was 16.6%, against 78.8% for the reference print over the same sessions; the path length is the sum of absolute daily moves. Under the stated tie rule the reference print's path would have been 71.3%, so 7.4 points of it are the tie error described in the limitations. The rest of the difference is sellers entering and leaving, vast.ai's among them, which the index excludes by construction and the reference print does not. The two paths are therefore not a clean measure of how much of the print's movement was composition, but the order of magnitude is not in doubt.

Verda accounts for 49.5% of the index's log change; on its own, it would have lifted the index by 7.60%. One dynamically priced seller setting half of a seven-seller index is the price of equal weights on a thin panel, and it is stated rather than corrected. The alternative, weighting by some measure of size, would raise Verda's share and RunPod's, not lower them.

## Limitations

**The panel is seven sellers.**
- One seller's repricing moves the index by about one-seventh of its own change: Lambda's 14.7% moved it 2.12%.
- A seller that leaves the panel for good takes its future changes with it.
- A new seller enters at its own level and moves nothing.

Over months, the index describes the sellers who stayed.

**Every input is a posted price.** None is a transaction. None of these figures says what any buyer paid after negotiation, commitment or discount.

**Two prices rest on the seller's own page alone.** RunPod's and Verda's prices match their own pages, which is where the collectors read them, and no third party publishes either.

**Sessions are missing from the record.** There is no session for 27 October to 5 November or for 2 December. The index spans those gaps through each seller's last price in the index; the reference print does not print on them at all.

**The reference print's published values include tie errors.** Fifteen of the 63 prints sat on an exact weight tie between two prices and took the upper price, where the methodology states the lower. Three of the moves above are larger as published than the stated rule makes them:
- 9 November: +10.5% as published; the stated rule gives $4.19/GPU-hr, a move of +5.0%.
- 11 November: −9.5% as published; −4.8% under the stated rule.
- 12 November: +12.8% as published; the stated rule gives $4.41, a move of +10.5%.

The moves discussed here are the published ones. The tie is recorded in the changelog for v0.12.0, which applies the stated rule from 9 December.

**The weighting is a choice.** Equal weighting was chosen without expenditure data, and other weightings would give other figures.

## Reproducibility

Every figure in this note comes from the stored record. To build the database from the record:

```bash
pip install -e .
python -m tci.run record sync
```

The offer each print landed on, recomputed from that session's stored observations under the version live on it:

```python
from tci import db
from tci.outputs import site
conn = db.connect_readonly()
for d in [r[0] for r in conn.execute(
        "SELECT DISTINCT date FROM daily_index WHERE series = 'EU-CRI-H100'"
        " AND date BETWEEN '2026-09-22' AND '2026-12-04' ORDER BY date")]:
    print(d, site.price_setters(conn, d))
```

The reference print's values, and the providers whose own median equals the print (this misses the sessions on which the print is a provider's node size other than its median, such as Scaleway's 2-GPU price):

```sql
WITH h AS (
  SELECT d.date, d.value_usd, d.revision FROM daily_index d
  JOIN (SELECT date, MAX(revision) AS r FROM daily_index
        WHERE series = 'EU-CRI-H100' GROUP BY date) m
    ON d.date = m.date AND d.revision = m.r
  WHERE d.series = 'EU-CRI-H100' AND d.date BETWEEN '2026-09-22' AND '2026-12-04'
)
SELECT h.date, h.value_usd, c.provider, c.price_usd
FROM h LEFT JOIN constituents c
  ON c.date = h.date AND c.series = 'EU-CRI-H100' AND c.revision = h.revision
 AND c.included = 1 AND ABS(c.price_usd - h.value_usd) < 1e-9
ORDER BY h.date;
```

The sellers in the print on each session, which is what separates a composition move from a price move:

```sql
SELECT c.date, GROUP_CONCAT(c.provider || '=' || ROUND(c.price_usd, 4), ' ')
FROM constituents c
JOIN (SELECT date, MAX(revision) AS r FROM daily_index
      WHERE series = 'EU-CRI-H100' GROUP BY date) m
  ON c.date = m.date AND c.revision = m.r
WHERE c.series = 'EU-CRI-H100' AND c.included = 1
  AND c.date BETWEEN '2026-09-21' AND '2026-12-04'
GROUP BY c.date ORDER BY c.date;
```

The price index from its base, with every seller's relative on every session:

```python
from tci import commands, db
conn = db.connect_readonly()
prints, _ = commands.price_index_replay(conn, "2026-12-05")
for p in prints:
    print(p.date, p.value_usd, [(c.provider, c.relative) for c in p.constituents if c.included])
```

From 9 December the same values are stored prints, and `python -m tci.run constituents --date D --series EU-CRI-H100-PI` shows each one. The indicative values before that date are published in `site/data/latest.json` under `indicative` and in the series file under `site/data/v1/`.

## Sources

- TCI Research Note 2026-01, *When an index measures its own sampling*, 16 August 2026.
- Silicon Data, *GPU rents outrun the forward curve*, https://www.silicondata.com/blog/gpu-rents-outrun-forward-curve-h100-b200, 1 December 2026 (H100 and B200 index levels on 29 November 2026).
- kontinent.ai, *GPU prices in Europe*, https://kontinent.ai/en/blog/gpu-prices-europe, 8 October 2026.
- Verda, H100 SXM5 product page, https://verda.com/h100-sxm5, read 5 December 2026.
- European Central Bank euro foreign exchange reference rates, as stored in the record's `fx` table.
