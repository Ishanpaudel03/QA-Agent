# QA-03 Pricing: unit price, cost and margin rules
url: https://shop-a5it.sta5sync.com/reseller/quotes

You start logged in to the B5 Reseller Portal (staging), on the Quotes list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Test data rules:
- Create new quotes only for the customer with email i.paudel+1@a5sync.com. Start every quote title with
  "QA-03" so test data can be found and cleaned up later.
- Only change quotes you created in this test. Existing quotes are look-only.
- Never choose Card or ACH. Emails / shares / links only to i.paudel+1@a5sync.com; never to suppliers.
- Do not convert a quote to an order unless the steps say so.

How to judge:
- Recompute every number yourself (line sub-total = qty x unit price; sub-total = sum of lines;
  total = sub-total + tax + shipping) and quote the exact values you saw.
- For invalid input, a validation message or a blocked action is CORRECT. Accepting invalid input, saving a
  silently changed value (say what it became), a crash/blank page, or an unhelpful error is a BUG.
- If a control in the steps does not exist or cannot be reached through the UI, that is a finding: record it
  and continue with the next step instead of searching endlessly.

## Steps
1. Create a quote "QA-03 pricing" and add one product. Record its Cost, Margin % and Unit Price.
2. Verify Margin % = (Unit Price - Cost) / Unit Price x 100, rounded to 2 decimals.
3. Change the unit price (try the inline edit / Unit Price column) to: a price below cost, 0, -10, 1000000,
   and 10.999. For each, record whether it is accepted, the resulting margin, and any warning. Check rounding of
   10.999 (expect 11.00 or a rejection, never 10.999 shown with 3 decimals in totals).
4. Change the margin % instead (if editable) to 20 with cost C: expected unit price = C / (1 - 0.20). Then try margin
   100, 150 and -50. Margin 100% would mean dividing by zero: check there is no Infinity/NaN/crash.
5. Check the line sub-total, tax, quote total and "Est Margin" in Summary update consistently after each change.

## Expected
- Margin and unit price stay mathematically consistent in both directions.
- Selling below cost or at 0 shows a warning or needs confirmation.
- Negative prices are rejected.
- No NaN, Infinity, blank values or crashes for 100% / >100% margin.
- Money is rounded to 2 decimals everywhere.
