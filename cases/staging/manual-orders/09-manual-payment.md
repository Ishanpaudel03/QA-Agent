# QA-MO-09 Manual payment dialog: methods, amounts, dates, references
url: https://shop-a5it.sta5sync.com/reseller/orders

You start logged in to the B5 Reseller Portal (staging), on the Sales Orders list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Permission for this test: do NOT press the final Create button. You are testing the payment dialog only.

Test data rules:
- First build a minimal valid order: select the customer with email i.paudel+1@a5sync.com ("Ishan QA Plus One"), add one catalog
  product with a valid sell price, fill a valid shipping address (QA Tester, 123 Test Street, Springfield, IL, 62704, United States).
  Note the total.
- Write "QA-MO-09" in every payment reference.
- NEVER choose Card or ACH as a payment method, even to look at it (list them, but do not select them). Emails / links only to
  i.paudel+1@a5sync.com; never to suppliers. Existing orders are look-only.

How to judge:
- Recompute Total Paid and Remaining after every payment and quote the exact values.
- For invalid input, a validation message or a blocked action is CORRECT. Accepting invalid input, saving a value that was never
  chosen, silently changing a value (say what it became), a crash or an unhelpful error is a BUG.
- If a control in the steps does not exist or cannot be reached, that is a finding: record it and continue
  with the next step instead of searching endlessly.

## Steps
1. Open the "Add Payment" dialog. List every field, which are marked required, and every payment method (and which are disabled and why).
2. Try to save with nothing filled in. Then fill everything except the method and try to save.
3. In the payment method combobox type free text that is not an option ("Cash", "Manual", "zzz"). Press Enter and Tab. Is the text accepted as a
   method? (It must NOT be.) Then pick a real method that is not Card or ACH.
4. Note the amount limits shown (min / max) and any processing fee. Enter each amount and record the result: 0, -1, 0.001, 12.345, the exact
   remaining total, remaining + 0.01, 999999999, empty, "abc".
5. For a method with a processing fee, recompute the fee and how it affects Total Paid and Remaining. Say exactly what rule you inferred.
6. Reference: try empty, 300 characters, and <b>x</b><img src=x onerror=alert(1)> 'quote" & café 🚀. Check how each is saved and shown.
7. Payment date: try empty, today, a past date, a date years in the future, and an impossible date (e.g. 31/02). Note what is accepted.
8. Billing address inside the dialog: tick "Same as shipping address" once with the shipping address filled, and once after clearing it. Compare.
9. Add a valid payment for about half the total, then a second payment for the rest. After each, check Total Paid and Remaining are exact.
10. Try to add a third payment above Remaining (overpay). Edit and delete a saved payment if possible, and check the figures follow.
11. Open the dialog and close it with Cancel / X. Check nothing was added.

## Expected
- A method must be chosen from the real options; free text is never saved as a method.
- Amount rules are enforced: 0, negative, text and overpayment are rejected, and fees are computed correctly.
- References and billing fields are stored as literal text; invalid dates are rejected.
- Total Paid and Remaining are exact after every add, edit, delete and cancel.
