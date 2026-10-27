# QA-09 Quote to order: data integrity and double conversion
url: https://shop-a5it.sta5sync.com/reseller/quotes

You start logged in to the B5 Reseller Portal (staging), on the Quotes list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Test data rules:
- Create new quotes only for the customer with email i.paudel+1@a5sync.com. Start every quote title with
  "QA-09" so test data can be found and cleaned up later.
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

Converting to an order IS allowed in this case.

## Steps
1. Create a quote "QA-09 integrity" with 3 items: 2 different products (one with quantity 3) and 1 service if possible.
   Set PO number "QA-PO-09", a customer remark if available, and exempt one line from tax.
   Set a custom shipping amount of 15.00. Payment method: Check only.
2. Record every value: each line (title, qty, unit price, sub-total, tax, shipping), Sub-Total, Tax, Shipping, Total.
3. Process the quote, then convert it to an order. Open the order.
4. Compare the order with the quote field by field: same lines, quantities, prices, line tax (including the exempt
   line), shipping 15.00, totals, PO number, remark, payment method, customer, addresses, source link to the quote.
5. Go back to the quote. Try to convert it to an order AGAIN (and double-click the convert/confirm button if you get
   the chance). There must not be a second order. Check the quote's Ordered status and the order count.
6. Try to edit the converted quote (change quantity, add item). It should be locked.

## Expected
- The order matches the quote exactly in every field.
- A quote can only be converted once; double-clicks don't create duplicate orders.
- A converted quote is read-only.
