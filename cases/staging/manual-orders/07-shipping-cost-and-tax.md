# QA-MO-07 Shipping cost, tax and totals maths
url: https://shop-a5it.sta5sync.com/reseller/orders

You start logged in to the B5 Reseller Portal (staging), on the Sales Orders list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Permission for this test: do NOT press the final Create button. You are testing the form only.

Test data rules:
- Select the customer with email i.paudel+1@a5sync.com ("Ishan QA Plus One"), add one catalog product with a valid sell price, and fill
  a valid shipping address (QA Tester, 123 Test Street, Springfield, IL, 62704, United States) first.
- Never choose Card or ACH. Emails / links only to i.paudel+1@a5sync.com; never to suppliers. Existing orders are look-only.

How to judge:
- Recompute every number yourself (total = sub-total + tax + shipping) and quote the exact values you saw. State the tax rule you infer
  (which amounts are taxed, which rate) and check it holds in every step.
- For invalid input, a validation message or a blocked action is CORRECT. Accepting invalid input, silently changing a
  value (say what it became), a crash/blank page, or an unhelpful error is a BUG.
- If a control in the steps does not exist or cannot be reached, that is a finding: record it and continue
  with the next step instead of searching endlessly.

## Steps
1. Note the financial summary: sub-total, tax rate and amount, shipping, total. Recompute the tax from the rate.
2. List every shipping option the form offers (carrier / method / custom). Select each and check the shipping line and the total follow.
3. With "Custom Shipping Cost", enter each of: 0, 25, 25.5, 25.555, -5, empty, "abc", 99999999, 1e2. Commit each with Tab and record the
   shipping line, the tax and the total.
4. Check whether tax is charged on shipping or only on items, and whether that matches the way tax is shown. Test with shipping 0 and shipping 100.
5. Change the state (for example IL, then CA, then OR / a state with no sales tax) and the ZIP. Does the tax rate change? Is the new
   amount right? Does anything go stale until a page reload?
6. Change the quantity of the item to 7 and the sell price to 19.99. Recompute tax and total and check the rounding to the cent.
7. If there is a discount, fee or tax-override control, set it to 0, a normal value, a negative value and a value above 100% and note the results.
8. Reload the page. Are the shipping cost and the numbers kept or reset, and is the summary consistent with the form?

## Expected
- Shipping options and custom shipping update the total immediately and exactly.
- Invalid shipping costs (negative, text, empty, absurdly large) are rejected or clearly handled.
- The tax rule is consistent, follows the address, and is rounded to the cent.
- No summary figure is stale after any edit.
