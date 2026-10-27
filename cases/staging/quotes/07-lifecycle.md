# QA-07 Lifecycle: duplicate, archive, cancel and status rules
url: https://shop-a5it.sta5sync.com/reseller/quotes

You start logged in to the B5 Reseller Portal (staging), on the Quotes list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Test data rules:
- Create new quotes only for the customer with email i.paudel+1@a5sync.com. Start every quote title with
  "QA-07" so test data can be found and cleaned up later.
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
1. Note the Archived and Cancelled tab counts (other tests run in parallel and change the other tabs).
2. Create a quote "QA-07 lifecycle" with 2 products, a PO number "QA-PO-07" and a customer remark (if available).
3. Duplicate it ("Duplicate this quote" / "Duplicate Quote"). Compare the copy with the original: items, quantities,
   prices, tax, shipping, customer, PO number, remark, payment method, status, title, expiry. Note what is and isn't copied.
4. "Generate Quote Link" on your quote: what is generated, and is it only a link (no email)?
5. Archive the duplicate. Check it moves to Archived, counts update by exactly 1, and what you can still do with it
   (edit items? process? unarchive?).
6. Cancel the original. Check it moves to Cancelled, counts update, and which actions are now blocked
   (Add item, change quantity, payment, process, convert). Editing a cancelled quote should not be possible.
7. Compare the Archived and Cancelled counts with step 1: each must have grown by exactly 1. Also check the Status filter in
   All Filters offers every status that has a tab (Approval, Ordered, Expired, Archived?).

## Expected
- Duplicate copies the commercial content and gets a new ID and Draft status.
- Archive and cancel move the quote to the right tab with exact count changes.
- Cancelled and archived quotes can't be edited or processed.
- Filter statuses match the tabs.
