# QA-10 Quotes list: search, filters, sorting, pagination (read-only)
url: https://shop-a5it.sta5sync.com/reseller/quotes

You start logged in to the B5 Reseller Portal (staging), on the Quotes list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Test data rules:
- Create new quotes only for the customer with email i.paudel+1@a5sync.com. Start every quote title with
  "QA-10" so test data can be found and cleaned up later.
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

This case is READ-ONLY: do not create or change anything.

## Steps
1. For each status tab, check the count in the tab label equals the number of rows shown (use pagination if needed).
2. Search: by exact ID (e.g. 3884 and #3884), part of a title (lower and upper case), customer name, a term with no
   results, and special input: %, ', ", <script>, a 300-character string. Check results are correct and the
   empty state is clear. No errors.
3. All Filters: filter by Status, Payment Method and Tags, combine two filters, "My Quotes Only", then Reset All
   Filters. Check the results match the filter and Reset restores everything. Does the Status filter list every
   status that has a tab?
4. Sort By Amount ascending and descending: read the amounts and check they really are in order.
5. Change "Result per page" and page through; check the "x-y of N" text and that no row is missing or repeated.
6. Click a quote row, go back with the browser Back button: are search, filters, sort and page preserved?

## Expected
- Counts, search, filters, sort and pagination are all correct and consistent.
- Special characters are handled safely.
- Filters offer all statuses.
