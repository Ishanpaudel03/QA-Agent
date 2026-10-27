# QA-08 Expiry date rules
url: https://shop-a5it.sta5sync.com/reseller/quotes

You start logged in to the B5 Reseller Portal (staging), on the Quotes list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Test data rules:
- Create new quotes only for the customer with email i.paudel+1@a5sync.com. Start every quote title with
  "QA-08" so test data can be found and cleaned up later.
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
1. Create a quote "QA-08 expiry" with 1 product. Record Created and Expiry (default validity period?).
2. Find where expiry can be changed. Set it to a date in the past. Is it allowed? Does the status become Expired
   and does the quote appear under the Expired tab?
3. If an expired quote exists, check whether it can still be processed, have a payment set, or be converted.
4. Set expiry before the created date, and far in the future (e.g. year 2099). Record what happens.
5. Set expiry back to a normal future date and check the quote returns to its proper status.

## Expected
- Past expiry dates are rejected or mark the quote Expired.
- Expired quotes can't be processed or converted.
- Expiry before the created date is rejected.
- Dates are displayed consistently.
