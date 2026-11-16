# QA-MO-10 When can the order be created, and does a double click create two?
url: https://shop-a5it.sta5sync.com/reseller/orders

You start logged in to the B5 Reseller Portal (staging), on the Sales Orders list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Permission for this test: creating exactly ONE manual order is allowed AND REQUIRED. Press the final Create button at the end of the steps.
Do not create a second order, even if the first looks broken.

Test data rules:
- Use only the customer with email i.paudel+1@a5sync.com ("Ishan QA Plus One").
- Write "QA-MO-10" in every free-text field that allows it.
- Never choose Card or ACH. Emails / links only to i.paudel+1@a5sync.com; never to suppliers. Existing orders are look-only.

How to judge:
- Whenever the Create button is disabled or blocked, write down the exact reason shown. A button that is enabled while required data is
  missing, or an order saved with data you did not enter, is a BUG.
- If a control in the steps does not exist or cannot be reached, that is a finding: record it and continue
  with the next step instead of searching endlessly.

## Steps
1. Before the test, search the Sales Orders list for "QA-MO-10" and note how many results there are.
2. Open "Create Order" with nothing filled in. Is Create enabled? Click it if it is. Record what happens.
3. Add pieces one at a time and, after each, record whether Create is enabled and which messages appear: customer only; + one catalog
   item; + shipping address; + shipping cost; + payment (partial); + payment (full).
4. Remove one required piece at a time (the item, the address, the customer, the payment) and check Create reacts correctly. Put it back.
5. Work out whether a payment is REQUIRED before Create, and whether it must cover the full total. Say how you know.
6. With a valid, complete order, DOUBLE-CLICK Create quickly (or click it twice within a second).
7. Note the success message and the order ID. Press the browser Back button, and check the form does not allow the same order to be submitted again silently.
8. Search the Sales Orders list for "QA-MO-10" and for the order ID. Exactly ONE new order must exist (count from step 1 + 1).
9. Open the order and check its values against what you entered (items, shipping, tax, total, payment).

## Expected
- Create is blocked, with a reason, whenever required data is missing, and enabled when it is complete.
- Double-clicking Create creates exactly one order.
- Going Back after a successful create does not create a duplicate.
- The created order matches what was entered.
