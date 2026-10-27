# QA-04 Tax: rates, breakdown and exemptions
url: https://shop-a5it.sta5sync.com/reseller/quotes

You start logged in to the B5 Reseller Portal (staging), on the Quotes list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Test data rules:
- Create new quotes only for the customer with email i.paudel+1@a5sync.com. Start every quote title with
  "QA-04" so test data can be found and cleaned up later.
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
1. Create a quote "QA-04 tax" with 3 products of different tax categories (e.g. hardware, software/downloadable,
   warranty/service), quantity 1 each.
2. For each line compute line tax / line sub-total = effective rate. Open "Tax breakdown" and compare.
3. In Summary, compare the percentage shown next to "Tax (x%)" and "Taxed items (y%)" with your own calculation:
   total tax / taxed sub-total. Do the labels agree with each other and with the math?
4. Exempt one line from tax ("Exempt from tax" on the line). Expected: only that line's tax becomes 0, "Not taxed"
   increases by that line's sub-total, and the total drops by exactly that line's tax. Then undo it.
5. Use quote-level "Exempt tax". Expected: tax 0 and total = sub-total + shipping. Then remove the exemption and
   check the tax returns to the exact previous value.
6. Change a quantity and check the tax changes proportionally.

## Expected
- Tax per line and in total is arithmetically consistent; displayed percentages match the real ratio.
- Line and quote exemptions change exactly the right amounts and are fully reversible.
- Tax breakdown matches the Summary.
