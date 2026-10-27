# QA-11 Double submits, back button and refresh
url: https://shop-a5it.sta5sync.com/reseller/quotes

You start logged in to the B5 Reseller Portal (staging), on the Quotes list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Test data rules:
- Create new quotes only for the customer with email i.paudel+1@a5sync.com. Start every quote title with
  "QA-11" so test data can be found and cleaned up later.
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
1. Open Create Quote, type "QA-11 double", and double-click "Create New Quote" quickly. Then search the list for
   "QA-11 double": how many quotes have that title? (Expected: exactly one. Use the search, not All (N): other tests
   create quotes in parallel.)
2. On your quote, add a product and double-click the add/confirm button. Was it added once or twice?
3. While editing a quantity on your quote, press the browser Back button, then come forward again. Is the data
   consistent (no half-saved values)?
4. Make a change and immediately navigate away to the Quotes list. Is the change saved or clearly discarded?
5. Open your quote, then use "Refresh" on the quote. Check nothing changes unexpectedly.

## Expected
- Double clicks never create duplicate quotes or items.
- Navigation and refresh never corrupt or silently lose data.
