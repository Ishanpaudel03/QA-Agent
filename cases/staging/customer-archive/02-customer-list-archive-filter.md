# QA-ARC-02 Customer list: Archived filter, search, row Restore button
url: https://shop-a5it--customer.fta5sync.com/reseller

You start logged in to the B5 Reseller Portal (staging) as a staff member who can edit customers. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Feature under test: archived customers are hidden from the Customers list by default. A filter "Archive Status" → "Archived" shows only
archived customers; each archived row has a Restore button; the counts at the top leave archived customers out.

Permission for this test: create up to TWO throwaway customers, archive them and restore them. Do not touch any other customer.
Reuse them if they already exist (search first) and start with both NOT archived.

Test data:
- "QA-ARC-02 Alpha", email i.paudel+arc2a@a5sync.com. Do not enter a phone number; leave it empty.
- "QA-ARC-02 Beta", email i.paudel+arc2b@a5sync.com. Do not enter a phone number; leave it empty.
- Emails go only to i.paudel+... addresses. Never delete anything.

How to judge:
- Quote exact counts and names. Wording may differ a little; a different meaning is a BUG.
- If a control in the steps does not exist or cannot be reached, that is a finding: record it and continue with the next step
  instead of searching endlessly. If you are down to 12 actions, stop testing, do the restore/cleanup steps first, then write the summary.
- You MUST restore both customers at the end.

## Steps
1. Create the two throwaway customers if needed. Note the customer total on the Customers list (for example "1-25 of 3899", or count cards if the page has them).
2. Archive "QA-ARC-02 Alpha" from its customer page (⋮ → Archive → Archive customer). Leave "Beta" active.
3. Open the Customers list with no filters. Search "QA-ARC-02". Which of the two appear? Check the top counts against step 1.
4. Open Filters, set Archive Status = Archived. Look at the list: which customers show, and what does each row show (tag, button)?
5. With the Archived filter on, search "QA-ARC-02" by name, then by the email i.paudel+arc2a@a5sync.com. Turn the filter off and repeat
   the search.
6. With the Archived filter on, click an archived row (not on the Restore button). On the customer page, look at the prev / next arrows at
   the top: do they move only between archived customers?
7. Go back to the list. Click the Restore button on the Alpha row. Does a restore confirmation open, and does the customer page stay closed?
8. Click Cancel. Check you are still on the list and Alpha is still archived.
9. Archive "QA-ARC-02 Beta" too. Set the Archived filter and check that both show.
10. Click Restore on the Alpha row and confirm with "Restore customer". Note the toast. Then restore Beta the same way.
11. Clear the filter. Check both are back in the normal list and the counts equal the step 1 values.

## Expected
- With no filter, archived customers are never shown, and the top counts do not include them.
- With Archive Status = Archived, only archived customers show; each archived row has a grey "archived" tag and a Restore button.
- Search finds an archived customer only while the Archived filter is on.
- Clicking a row opens the customer page; the prev / next arrows stay inside the archived list.
- The row Restore button opens the restore confirmation and does NOT open the customer page behind it; Cancel changes nothing.
- Restore shows the toast "Customer restored"; the customer leaves the Archived list and returns to the normal list; counts return to the start values.
