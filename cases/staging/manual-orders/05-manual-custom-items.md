# QA-MO-05 Manual (custom) items: validation and input handling
url: https://shop-a5it.sta5sync.com/reseller/orders

You start logged in to the B5 Reseller Portal (staging), on the Sales Orders list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Permission for this test: do NOT press the final Create button. You are testing the form only.

Test data rules:
- Select the customer with email i.paudel+1@a5sync.com ("Ishan QA Plus One") first.
- Start every manual item name with "QA-MO-05" so test data can be found later.
- Never choose Card or ACH. Emails / links only to i.paudel+1@a5sync.com; never to suppliers. Existing orders are look-only.

How to judge:
- Recompute every number yourself and quote the exact values you saw.
- For invalid input, a validation message or a blocked action is CORRECT. Accepting invalid input, silently changing a
  value (say what it became), a crash/blank page, or an unhelpful error is a BUG.
- If a control in the steps does not exist or cannot be reached, that is a finding: record it and continue
  with the next step instead of searching endlessly.

## Steps
1. Open "Create Order", select the customer, and find how to add a manual / custom item (not from the catalog). List the fields it asks for
   and which are marked required.
2. Try to add it with everything empty. Then with only the name. Then with a name of only spaces. Note each message.
3. Add a valid item "QA-MO-05 valid", quantity 1, sell price 10.00. Check it appears in the item list and the sub-total is 10.00.
4. Add an item whose name is "QA-MO-05 " followed by 300 characters (repeat "LongName-"). Check what is stored and whether the row layout breaks.
5. Add an item named: QA-MO-05 <b>bold</b> <img src=x onerror=alert(1)> 'quote" & café ✓ 日本 🚀
   Check it is shown as plain text exactly as typed, with no alert dialog and no formatting applied.
6. Add two manual items with exactly the same name. Are duplicates allowed? Is the sub-total right?
7. For a manual item set the quantity to 0, -1, 1.5, empty and 999999, and the price to 0, -5, empty, 0.001, 99999999999. Note the result of each.
8. Edit an added manual item (name, quantity, price) if the UI allows it, then check the totals follow. Then remove it.
9. Check the sub-total equals the sum of all remaining lines and that a manual item has no catalog-only data (e.g. no stock warning) that is wrong.

## Expected
- Required fields are enforced with clear messages; whitespace-only names are rejected.
- Long names are limited with a message or shown without breaking the layout.
- HTML and script text is shown as literal text; no dialog appears.
- Invalid quantities and prices are rejected, and totals are always exact.
- Edit and remove keep the totals correct.
