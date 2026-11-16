# QA-ARC-05 Archived customer is read-only; block + archive; double-click on Archive
url: https://shop-a5it--customer.fta5sync.com/reseller

You start logged in to the B5 Reseller Portal (staging) as a staff member who can edit customers. You are a senior manual QA
engineer: be precise, try to break things, and quote exact on-page text.

Feature under test: an archived customer is read-only (no Edit, no Change SLA) until restored; archive and restore do not touch the
blocked state; a fast double-click on "Archive customer" archives only once.

Permission for this test: create ONE throwaway customer, and on that customer only you may block it, archive it and restore it. Do not
touch any other customer and never delete anything.

Test data:
- "QA-ARC-05 Edge", email i.paudel+arc5@a5sync.com. Do not enter a phone number; leave it empty. Reuse it if it exists, and start with it active and NOT blocked.
- Emails go only to i.paudel+... addresses.

How to judge:
- Quote exact menu items and text. A missing item that should be hidden is correct; an Edit option that is still available on an archived
  customer is a BUG.
- If a control in the steps does not exist or cannot be reached, that is a finding: record it and continue with the next step
  instead of searching endlessly. If you are down to 12 actions, stop testing, do the restore/cleanup steps first, then write the summary.
- You MUST end with the customer restored AND unblocked.

## Steps
1. Create the customer if needed. Open its page and list the options in the ⋮ menu on the Customer card and on the Service Level Policy card.
2. Open the archive dialog and double-click "Archive customer" quickly. Count the toasts and note any error. Check the customer is archived once
   (Activities tab: how many "Customer archived" entries?).
3. On the archived customer, list the options in the Customer card ⋮ menu and in the Service Level Policy card ⋮ menu. Are Edit and Change SLA available?
4. Restore the customer. List the same menus again: are Edit and Change SLA back? Open Edit, change nothing, and close it without saving.
5. Block the customer (use the Block option on the customer page and confirm). Check the Status line shows blocked.
6. Archive the customer. Check the Status line shows BOTH blocked and archived.
7. Restore the customer. Check it is back in the normal list and still BLOCKED.
8. Unblock the customer so staging is clean. Check the Status line is normal.

## Expected
- A single double-click produces one archive, one toast, no error, and exactly one "Customer archived" activity entry.
- While archived, the Customer card menu has no Edit option and the Service Level Policy menu has no Change SLA; both come back after restore.
- A blocked customer can be archived; the Status line shows both blocked and archived.
- Restore never unblocks: the customer is still blocked right after restore, and only the explicit Unblock changes that.
