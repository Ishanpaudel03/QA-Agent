# QA-MO-12 Special text in every free-text field, shown correctly after creation
url: https://shop-a5it.sta5sync.com/reseller/orders

You start logged in to the B5 Reseller Portal (staging), on the Sales Orders list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Permission for this test: creating exactly ONE manual order is allowed AND REQUIRED. Press the final Create button once the form is complete.
Do not create a second order.

Test data rules:
- Use only the customer with email i.paudel+1@a5sync.com ("Ishan QA Plus One").
- Begin every free-text value with "QA-MO-12" so it can be found and cleaned up.
- Never choose Card or ACH. Emails / links only to i.paudel+1@a5sync.com; never to suppliers. Existing orders are look-only.

How to judge:
- Text must be stored and displayed exactly as typed, as plain text, in every place it appears. A dialog box from a script, formatting applied
  from HTML tags, cut-off or garbled characters, or a broken layout is a BUG.
- If a control in the steps does not exist or cannot be reached, that is a finding: record it and continue
  with the next step instead of searching endlessly.

## Steps
1. Open "Create Order", select the customer and add one catalog product.
2. Add one manual item named: QA-MO-12 <b>bold</b> <img src=x onerror=alert(1)> 'quote" & café ✓ 日本 🚀 (quantity 1, price 10.00).
3. Fill the shipping address with: first name QA-MO-12 O'Brien, last name <i>Tester</i>, street "123 Test St & Co, Apt #5", city "Zürich",
   state IL, ZIP 62704, United States.
4. Fill every other free-text field you can find (order notes, reference, internal notes, customer notes, PO number) with
   "QA-MO-12 " followed by 300 characters (repeat "LongText-") in one field, and with the HTML/emoji text from step 2 in the others.
5. Add ONE manual payment (not Card or ACH) for the full total with the reference "QA-MO-12 <script>alert(1)</script>".
6. Press Create and write down the order ID. If any alert dialog appeared at any point, that is a critical finding.
7. Open the created order. For each field from steps 2 to 5, say whether it is shown as plain text exactly as typed, truncated, escaped twice
   (for example &amp;lt;), or interpreted as HTML.
8. Look for any other place the order appears: the orders list, a print / PDF / invoice view, an email preview, the customer's page. Check the same fields there.
9. Search the orders list for "QA-MO-12" and for "café". Does search find the order?

## Expected
- All text is shown exactly as typed in every view, with no script running and no HTML interpreted.
- Unicode and emoji survive saving and displaying.
- Long text is limited with a message or shown without breaking the layout.
- Search finds the order by its special text.
