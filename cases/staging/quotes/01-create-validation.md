# QA-01 Create quote: title validation and input handling
url: https://shop-a5it.sta5sync.com/reseller/quotes

You start logged in to the B5 Reseller Portal (staging), on the Quotes list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Test data rules:
- Create new quotes only for the customer with email i.paudel+1@a5sync.com. Start every quote title with
  "QA-01" so test data can be found and cleaned up later.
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
1. Search the list for "QA-01" and note how many results there are (other tests create quotes in parallel, so use this search count, not the All (N) tab).
2. Open "Create Quote", leave the title empty, submit. Then try a title of only spaces.
3. Open the dialog, type the title "QA-01 cancelled", then press Cancel / Close. Confirm no quote with that title exists.
4. Create a quote titled "QA-01 " followed by 300 characters (e.g. repeat "LongTitle-"). Check what is saved and how it
   looks in the detail page and the list (cut off? layout broken? full title readable on hover?).
5. Create a quote titled: QA-01 <b>bold</b> <img src=x onerror=alert(1)> 'quote" & café ✓ 日本 🚀
   Check it is displayed as plain text exactly as typed, with no alert dialog and no formatting applied.
6. Create a second quote with exactly the same title as step 5 (duplicates allowed or rejected?).
7. Search the list for "QA-01" and check that exactly the quotes you created appear (search count = step 1 count + quotes created).

## Expected
- Empty and whitespace-only titles are rejected with a clear message.
- Cancelling the dialog creates nothing.
- Very long titles are either limited with a message or saved in full and displayed without breaking the layout.
- HTML/script in the title is shown as literal text; no dialog appears (no script injection).
- Unicode and emoji are saved and shown correctly.
- Counts and search results match exactly the quotes created.
