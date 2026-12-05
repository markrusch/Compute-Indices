-- The price index's audit columns on `constituents` (v0.12.0, notice 2026-N10).
--
-- WHY. EU-CRI-H100-PI chains each seller's price against its own price on an earlier
-- print, in the seller's own currency, product by product. Its audit row has to show a
-- reader every input to that relative: the native prices and their currency, the date and
-- price it was compared with, the relative itself, and the products (node sizes) it was
-- taken over. `products` is also what the next print reads its references back from, so
-- the record, not a recomputation, is what each new print chains from. `price_usd` keeps
-- the seller's price in USD at the print's FX, as on every other series.
--
-- Plain additive ALTERs, all nullable: every existing row keeps NULL in each column,
-- which is also how the digests of the prints published before this migration stay
-- unchanged (tci.reproduce leaves NULL columns out of the canonical print).

ALTER TABLE constituents ADD COLUMN currency TEXT;
ALTER TABLE constituents ADD COLUMN price_native REAL;
ALTER TABLE constituents ADD COLUMN ref_date TEXT;
ALTER TABLE constituents ADD COLUMN ref_price_native REAL;
ALTER TABLE constituents ADD COLUMN relative REAL;
ALTER TABLE constituents ADD COLUMN products TEXT;

-- From this migration `constituents` holds state, not only audit: the price index reads
-- each seller's references back from `products` and `currency`, so an edited row would
-- move every later print. Nothing in the code updates or deletes a constituent (a
-- correction is a new revision, as for daily_index), so the table gets the same triggers
-- as observations and daily_index. Added after the review of 5 December 2026 found it was
-- the only table in the calculation's chain without them.
CREATE TRIGGER cons_no_update BEFORE UPDATE ON constituents
  BEGIN SELECT RAISE(ABORT, 'constituents are immutable'); END;
CREATE TRIGGER cons_no_delete BEFORE DELETE ON constituents
  BEGIN SELECT RAISE(ABORT, 'constituents are immutable'); END;
