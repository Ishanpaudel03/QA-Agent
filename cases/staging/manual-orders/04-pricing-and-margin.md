# QA-MO-04 Buy price, sell price and margin on order items
url: https://shop-a5it.sta5sync.com/reseller/orders

You start logged in to the B5 Reseller Portal (staging), on the Sales Orders list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Permission for this test: do NOT press the final Create button. You are testing the form only.

Test data rules:
- Select the customer with email i.paudel+1@a5sync.com ("Ishan QA Plus One") first.
- Never choose Card or ACH. Emails / links only to i.paudel+1@a5sync.com; never to suppliers. Existing orders are look-only.

How to judge:
- Recompute every number yourself and quote the exact values you saw (line total = qty x sell price; margin = sell - buy,
  and as a percentage if shown).
- For invalid input, a validation message or a blocked action is CORRECT. Accepting invalid input, silently changing a
  value (say what it became), a crash/blank page, or an unhelpful error is a BUG.
- If a control in the steps does not exist or cannot be reached, that is a finding: record it and continue
  with the next step instead of searching endlessly.

## Steps
1. Open "Create Order", select the customer, add one catalog product. Note the buy price, sell price, margin and any badge
   such as "Needs attention" / "Selling price is missing or invalid". Does the badge explain itself?
2. Check whether the sell price and the buy price can each be edited. Edit the sell price to 99.99 and check the line total,
   the margin and that the badge (if any) disappears.
3. Set the sell price to each of these, committing each with Tab: 0, -10.00, empty, 0.001, 12.345, 1234567.891, 99999999999,
   "abc", "$50", "1,000.50". After each, record what the field shows, the line total, the margin and any message.
4. Set the sell price BELOW the buy price. Is there a warning about a negative margin? Is the margin shown as negative?
5. Set the quantity to 3 and the sell price to 33.333. Check the line total is 99.999 rounded sensibly (to the cent) and that the same
   value appears in the sub-total and the total.
6. Add a second product and check the first product's edited price is unchanged afterwards.
7. If the buy price is editable, repeat step 3 for it with four values (0, -1, empty, 0.001) and check the margin follows.
8. Check money formatting (currency symbol, two decimals, thousands separators) is the same in the item row and the summary.

## Expected
- A missing or zero price is flagged clearly, and a negative or non-numeric price is rejected.
- Margin and line total are recomputed exactly after every edit; rounding is to the cent and consistent everywhere.
- A below-cost sell price is flagged, or at least shown honestly as negative margin.
- Editing one item never changes another item.
- Money is formatted consistently.
