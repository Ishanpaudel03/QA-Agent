# QA-05 Shipping: automatic vs manual, overrides and exemption
url: https://shop-a5it.sta5sync.com/reseller/quotes

You start logged in to the B5 Reseller Portal (staging), on the Quotes list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Test data rules:
- Create new quotes only for the customer with email i.paudel+1@a5sync.com. Start every quote title with
  "QA-05" so test data can be found and cleaned up later.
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
1. Create a quote "QA-05 shipping" with 2 products and note the shipping (automatic) per line and in Summary.
2. Change a quantity. Does the "Shipping is outdated" banner appear? Use "Calculate automatically" and check the
   banner disappears and shipping is recalculated.
3. "Calculate manually" / set a custom shipping amount: try 0, -5, 25.555 and 1000000. Record what is accepted,
   rounding, and how Summary shows "Custom".
4. On a line, switch shipping between $ and % and set a value (e.g. 10%). Check the line shipping = 10% of the line
   sub-total and the Summary shipping equals the sum of line shipping.
5. Use "Reset shipping to automatic" on the line and "Recalculate shipping automatically" in Summary.
6. Use "Exempt shipping" (quote level) and "Exempt from shipping" (line level); check the totals, then undo.

## Expected
- The outdated banner appears after changes that affect shipping and clears after recalculation.
- Negative shipping is rejected; values are rounded to 2 decimals.
- Summary shipping = sum of line shipping; % shipping is computed from the line sub-total.
- Exemptions and resets change exactly the right amounts and are reversible.
