# QA-ARC-01 Archive a customer, then restore it: confirmation, tag, menu, list, activity log
url: https://shop-a5it--customer.fta5sync.com/reseller

You start logged in to the B5 Reseller Portal (staging) as a staff member who can edit customers. You are a senior manual QA
engineer: be precise, try to break things, and quote exact on-page text.

Feature under test: staff can ARCHIVE a customer instead of deleting it. An archived customer is hidden from the customer list
and pickers, is read-only, and can be RESTORED at any time. Nothing is deleted.

Permission for this test: create exactly ONE throwaway customer, archive it and restore it. Do not touch any other customer.
If the throwaway customer already exists (search first), reuse it and make sure it is not archived at the start.

Test data:
- Throwaway customer: name "QA-ARC-01 Plain", email i.paudel+arc1@a5sync.com. Do not enter a phone number; leave it empty. Fill only what is required.
- Emails go only to i.paudel+... addresses. Never delete anything.

How to judge:
- Wording may differ a little; a different meaning is a BUG. Quote the exact text you saw.
- Expected texts:
  - Archive dialog title "Archive this customer?", body "{Name} will be hidden from your customer list and won't be able to sign in.
    Open orders, quotes and invoices stay as they are, and all history is kept. You can restore this customer at any time from the
    Archived filter.", buttons "Archive customer" and "Cancel", toast "Customer archived".
  - Restore dialog title "Restore this customer?", body "{Name} will appear in your customer list again and will be able to sign in.",
    toast "Customer restored".
- If a control in the steps does not exist or cannot be reached, that is a finding: record it and continue with the next step
  instead of searching endlessly. If you are down to 12 actions, stop testing, do the restore/cleanup steps first, then write the summary.
- You MUST restore the customer at the end so staging stays clean.

## Steps
1. Open the Customers list (Contacts module). Search "QA-ARC-01". Create the throwaway customer if it does not exist. Write down the
   customer total shown on the list (for example "1-25 of 3899", or count cards if the page has them).
2. Open the customer. Note the Customer card, its Status line and the options in its three-dot (⋮) menu.
3. Open the ⋮ menu and click Archive. Read the dialog title, body and buttons.
4. Click Cancel. Check that nothing changed (no archived tag, still listed).
5. Open Archive again and click "Archive customer". Note the toast.
6. On the customer page: look at the Status line, the ⋮ menu (does it say Restore? is Edit gone?).
7. Go back to the Customers list and search "QA-ARC-01" again. Compare the customer total with step 1.
8. Open the customer's Activities tab (open the customer through the list's Archived filter if it is hidden by default).
   The tab has a dropdown above the list (for example "Reseller (8)"). Open it and list its options, then check each option's entries.
   Look for the "Customer archived" entry, its time, and the staff member's name (it may only show in one of the options).
9. Click Restore in the ⋮ menu. Read the dialog title and body. Click "Restore customer". Note the toast.
10. Check the customer page again: tag, ⋮ menu (Archive back?), name and email unchanged. Check the list and counts again.
11. Open the Activities tab again.

## Expected
- Archive dialog title, body and buttons match the expected texts; Cancel closes it and changes nothing.
- After "Archive customer": toast "Customer archived", a grey "archived" tag on the Status line, the ⋮ menu says Restore instead of Archive,
  and the Edit option is gone.
- The archived customer is NOT in the normal customer list, and the customer total went down by exactly one.
- Activities shows a "Customer archived" entry with a time, and the staff member who did it (in at least one dropdown option). If no name is shown in any option, report it as minor and name every option you opened.
- Restore dialog title and body match; after "Restore customer": toast "Customer restored", no archived tag, the ⋮ menu says Archive again.
- The customer is back in the normal list, the total is back to the step 1 value, name and email are exactly as before, and
  Activities shows a "Customer restored" entry.
