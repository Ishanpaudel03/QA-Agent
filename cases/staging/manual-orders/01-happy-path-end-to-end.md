# QA-MO-01 Create a manual order end to end and verify it everywhere
url: https://shop-a5it.sta5sync.com/reseller/orders

You start logged in to the B5 Reseller Portal (staging), on the Sales Orders list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Permission for this test: creating exactly ONE manual order is allowed AND REQUIRED. The goal of this test is a
created order, so press the final Create button. Do the whole creation first; probe afterwards.

Test data rules:
- Use only the customer with email i.paudel+1@a5sync.com (name "Ishan QA Plus One"). Create it only if it does not exist.
- Write "QA-MO-01" in every free-text field that allows it (notes, reference, manual item name) so the data can be cleaned up.
- Never choose Card or ACH as a payment method. Emails / links only to i.paudel+1@a5sync.com; never to suppliers.
- Do not confirm, deliver or create purchase orders for the order. Existing orders are look-only.

How to judge:
- Recompute every number yourself (line total = qty x unit price; sub-total = sum of lines;
  total = sub-total + tax + shipping; remaining = total - paid) and quote the exact values you saw.
- Invalid input should be rejected with a clear message. Accepting it, silently changing a value (say what it became),
  a blank page or an unhelpful error is a BUG.
- If a control in the steps does not exist or cannot be reached, that is a finding: record it and continue
  with the next step instead of searching endlessly.
- Press Create no later than about action 45. If you are down to 10 actions, stop probing and write the summary.

## Steps
1. Click "Create Order". Note the page URL and every section of the form (customer, items, shipping, financial summary, payment).
2. Select the customer. Confirm the name and email shown match the customer you picked.
3. Add ONE in-stock catalog product with quantity 1. Note its name, buy price, sell price and line total.
   If it shows a "Needs attention" / price-missing badge, record that as a finding, then set a valid sell price and continue.
4. Add ONE manual (custom) item named "QA-MO-01 manual item", quantity 2, sell price 10.00.
5. Fill the shipping address: QA Tester, 123 Test Street, Springfield, IL, 62704, United States. Set a custom shipping cost of 25.00.
6. Read the financial summary and recompute sub-total, tax, shipping and total.
7. Add ONE manual payment for the FULL total (any method that is not Card or ACH). Check Total Paid = total and Remaining = 0.00.
8. Press Create. Write down the new order's ID / number and any success message.
9. Open the new order. Compare EVERY value with what you entered: customer, each item, quantity, price, shipping address,
   shipping cost, tax, total, payment, status, date.
10. Go to the Sales Orders list, search for the order ID, and compare the row (customer, total, status, date) with the detail page.
11. Reload the order page and check nothing changed. Search the list again and confirm only ONE new order exists.

## Expected
- The order is created once, with a visible ID and a success message.
- Every value on the detail page and in the list equals what was entered, and the numbers add up exactly.
- Totals are the same on the form, on the detail page and in the list.
- Reloading changes nothing.
