# QA-02 Line items: various products and quantity boundaries
url: https://shop-a5it.sta5sync.com/reseller/quotes

You start logged in to the B5 Reseller Portal (staging), on the Quotes list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Test data rules:
- Create new quotes only for the customer with email i.paudel+1@a5sync.com. Start every quote title with
  "QA-02" so test data can be found and cleaned up later.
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
1. Create a quote "QA-02 items" for i.paudel+1@a5sync.com.
2. Add 4 DIFFERENT kinds of items through "Add item": two hardware products from different brands, one software
   or licence product, and one service (if the add dialog offers services / custom items, add one of those too).
   For each, note the stock shown (View stock details) and its tax category.
3. For one product, set quantity to each of these in turn and record what happens each time:
   0, -1, 1.5, 9999, 99999999, "abc", empty. After every accepted value check line sub-total = qty x unit price.
4. Set a quantity higher than the available stock. Is there a warning?
5. Add the SAME product a second time. Does it merge into one line (qty 2) or create a duplicate line? Is the
   sub-total still correct?
6. Delete one item (row action or select + Delete). Check sub-total, tax, shipping and total update.
7. Add items until there are more than 5 products, then check pagination ("Result per page", page 2) and that the
   Products count and Items (N) tab count match the real number of lines.
8. Recompute the Summary at the end: sub-total = sum of all line sub-totals (products + services);
   total = sub-total + tax + shipping.

## Expected
- Quantity 0, negative, non-numeric and empty are rejected; decimals are rejected or handled consistently.
- Absurd quantities are limited or clearly warned about.
- Exceeding stock gives a visible warning.
- Every line sub-total and the summary totals are arithmetically correct after every change.
- Counts (Products, Items tab) match the lines shown; pagination works.
