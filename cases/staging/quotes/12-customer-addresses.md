# QA-12 Customer, shipping and bill-to address effects
url: https://shop-a5it.sta5sync.com/reseller/quotes

You start logged in to the B5 Reseller Portal (staging), on the Quotes list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Test data rules:
- Create new quotes only for the customer with email i.paudel+1@a5sync.com. Start every quote title with
  "QA-12" so test data can be found and cleaned up later.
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
1. Create a quote "QA-12 customer" with 2 products for i.paudel+1@a5sync.com. Record tax, shipping and total.
2. Look at the Customer section: name, email, phone, organization, Tax Exempt "View". Check it matches the customer.
3. Bill To: use "Use Shipping Address", and check the bill-to address now equals the shipping address. Then try
   "Add Bill To Address" with an empty form, an invalid ZIP ("ABCDE"), and a valid address; record validation.
4. If the shipping address can be changed on the quote, change it to a different US state and check the
   "Shipping is outdated" banner and whether tax changes (tax should depend on the destination).
5. If the customer can be changed on the quote, check what happens to addresses, tax and payment settings.
   Don't change other customers' records.

## Expected
- Customer details are correct.
- Address forms validate input.
- Changing the destination flags shipping as outdated and updates tax consistently.
