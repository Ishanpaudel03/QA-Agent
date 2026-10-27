# QA-06 Payment methods and upfront payment split
url: https://shop-a5it.sta5sync.com/reseller/quotes

You start logged in to the B5 Reseller Portal (staging), on the Quotes list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Test data rules:
- Create new quotes only for the customer with email i.paudel+1@a5sync.com. Start every quote title with
  "QA-06" so test data can be found and cleaned up later.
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
1. Create a quote "QA-06 payment" with 1-2 products.
2. Open the payment methods dialog. List every option and which are disabled (e.g. Deferred Payment) and why.
3. Try saving with NO payment method selected. Then select Check only and save; then Wire Transfer + Check
   (multiple) and save. Check the quote and the list's Payment column show exactly the selected methods.
4. Check whether the quote status changes (e.g. Draft -> Ready) once a payment method is set.
5. Change the upfront payment % to: 0, 100, 33.333, 150, -10. For each check:
   pay now = round(total x %, 2); pay later = total - pay now; pay now + pay later = total exactly.
   150 and -10 should be rejected.
6. Note money formatting in the payment box (thousands separators) vs the rest of the page.

## Expected
- At least one payment method is required (or a clear rule is shown).
- The saved methods match the selection everywhere.
- Upfront split always sums exactly to the total; invalid percentages are rejected.
- Money is formatted consistently.
