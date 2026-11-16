# QA-MO-03 Catalog items and quantities
url: https://shop-a5it.sta5sync.com/reseller/orders

You start logged in to the B5 Reseller Portal (staging), on the Sales Orders list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Permission for this test: do NOT press the final Create button. You are testing the form only.

Test data rules:
- Select the customer with email i.paudel+1@a5sync.com ("Ishan QA Plus One") first.
- Never choose Card or ACH. Emails / links only to i.paudel+1@a5sync.com; never to suppliers. Existing orders are look-only.

How to judge:
- Recompute every number yourself (line total = qty x unit price; sub-total = sum of lines) and quote the exact values you saw.
- For invalid input, a validation message or a blocked action is CORRECT. Accepting invalid input, silently changing a
  value (say what it became), a crash/blank page, or an unhelpful error is a BUG.
- If a control in the steps does not exist or cannot be reached, that is a finding: record it and continue
  with the next step instead of searching endlessly.

## Steps
1. Open "Create Order", select the customer, and open the catalog product picker. Search a product by full name, by part of
   its name, by lower-case name, by a SKU / model number if shown, and with a nonsense term. Note the results each time.
2. Add one in-stock product. Note its name, unit price and line total.
3. Add the SAME product again. Does it merge into one row (quantity 2) or create a second row? Is the sub-total correct either way?
4. Change the quantity of one row to each of: 2, 10, 0, -5, 1.5, 999999, 100000000000, "abc", and empty. After each, note the
   field value, the line total, the sub-total and any message. Press Tab / click elsewhere after each to commit it.
5. Use the quantity stepper arrows (if any) up and down, including below 1.
6. Add a second, different product. Check the sub-total equals the sum of both lines.
7. If any product is out of stock or low stock, try adding it and ordering more than is available. Note any warning or block.
8. Remove one item. Check the sub-total updates. Then remove the last item and note the empty state and whether the
   financial summary and the Create button react correctly.
9. Re-add a product after emptying the order and check the totals start fresh (no leftovers from the removed items).

## Expected
- Search tolerates case and partial text and says so when nothing is found.
- Quantities of 0, negatives, decimals (unless allowed), text, empty and absurdly large values are rejected or clearly handled, and never produce a wrong total.
- Every line total and the sub-total are exact after every change.
- Removing items always updates the totals; an empty order cannot be created.
