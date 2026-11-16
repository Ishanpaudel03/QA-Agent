# QA-MO-08 Totals stay correct after every change
url: https://shop-a5it.sta5sync.com/reseller/orders

You start logged in to the B5 Reseller Portal (staging), on the Sales Orders list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Permission for this test: do NOT press the final Create button. You are testing the form only.

Test data rules:
- Select the customer with email i.paudel+1@a5sync.com ("Ishan QA Plus One") first.
- Name every manual item "QA-MO-08 ...".
- Never choose Card or ACH. Emails / links only to i.paudel+1@a5sync.com; never to suppliers. Existing orders are look-only.

How to judge:
- Keep a running table of: sub-total, tax, shipping, total, Total Paid, Remaining. After EVERY action recompute each figure by hand from
  the lines and quote the on-page value. Any mismatch, even by one cent, is a BUG.
- If a control in the steps does not exist or cannot be reached, that is a finding: record it and continue
  with the next step instead of searching endlessly.

## Steps
1. Add a catalog product (qty 1) and fill a valid shipping address with custom shipping 10.00. Write down all summary figures.
2. Add two manual items: "QA-MO-08 A" qty 3 price 33.33 and "QA-MO-08 B" qty 7 price 19.99. Recompute the summary.
3. Change item A's quantity to 4, then back to 3. Recompute after each change.
4. Change item B's price to 0.01, then to 1000.00, then back to 19.99. Recompute after each.
5. Set shipping to 0, then 50, then back to 10.00. Recompute after each.
6. Remove item A, then re-add it. Recompute.
7. Change the state or ZIP so that the tax rate changes, then change it back. Recompute both times.
8. Add a payment of 50.00 (method that is not Card or ACH) and check that Total Paid and Remaining are right. Change the quantity of an item afterwards.
   Does Remaining update to total - paid, or does it stay stale? Then remove the payment, if possible, and check Remaining = total.
9. Check that the same total is shown in every place on the form (summary box, payment section, any header or footer) at the end.
10. Compare the number formatting (currency symbol, 2 decimals, thousands separators) across lines, summary and payment section.

## Expected
- After every single edit, sub-total = sum of lines, total = sub-total + tax + shipping, remaining = total - paid, exactly to the cent.
- No figure is stale after a change in another section.
- The same total appears everywhere on the page.
- Formatting is consistent.
