# QA-ARC-04 Staff cannot create anything new for an archived customer; creating the same email offers a restore
url: https://shop-a5it--customer.fta5sync.com/reseller

You start logged in to the B5 Reseller Portal (staging) as a staff member who can edit customers. You are a senior manual QA
engineer: be precise, try to break things, and quote exact on-page text.

Feature under test: an archived customer does not appear in customer pickers; creating a customer with an archived email asks
"This customer already exists and is archived. Would you like to restore it?" and makes no duplicate; changing a customer's email to an
archived email is refused.

Permission for this test: create up to TWO throwaway customers, archive and restore them. Do NOT create any order, quote, invoice or
payment link: you only open the creation forms and look. Do not press any final Create button on those forms.

Test data:
- Archived target: "QA-ARC-04 Target", email i.paudel+arc4@a5sync.com. Do not enter a phone number; leave it empty.
- Live customer for the email check: "QA-ARC-04 Live", email i.paudel+arc4live@a5sync.com. Do not enter a phone number; leave it empty.
- Emails go only to i.paudel+... addresses. Never delete anything.

How to judge:
- Expected texts: create-with-archived-email box "This customer already exists and is archived. Would you like to restore it?";
  email change refusal "This email belongs to an archived customer. Restore that customer instead, or use a different email.";
  toast "Customer restored".
- Creating a duplicate, a generic error toast instead of the restore box, or saving the changed email is a BUG.
- A dialog that asks for a title or name and has a Create button creates a record: do not confirm it. If you can't reach a picker
  without creating something, report that picker as not checked; it is not a bug.
- If a control in the steps does not exist or cannot be reached, that is a finding: record it and continue with the next step
  instead of searching endlessly. If you are down to 12 actions, stop testing, do the restore/cleanup steps first, then write the summary.
- You MUST end with Target restored (steps 8 and 9 already do that).

## Steps
1. Create "QA-ARC-04 Target" and "QA-ARC-04 Live" if they do not exist. Then archive Target (⋮ → Archive → "Archive customer").
2. Customers list → Create Customer. Enter the name "QA-ARC-04 Duplicate" and Target's email i.paudel+arc4@a5sync.com. Click Create.
   Read the box that appears and its buttons.
3. Click Cancel. Check the create form is still open and nothing was created or restored. Close the form.
4. Search the Customers list (no filters) for "QA-ARC-04": how many customers are there, and which?
5. Open the Create Order form and open the customer picker. Search "QA-ARC-04". Does Target appear? Does Live appear? Do not select anything and do
   not press Create. Leave the form.
6. Do NOT open the Create Quote form: its first dialog asks for a title and has a "Create New Quote" button, which creates a draft quote.
   Check the Create Invoice and Create Payment Link customer pickers only if they open WITHOUT pressing any Create button; otherwise
   write them down as not checked.
7. Open "QA-ARC-04 Live" → Edit. Change the email to i.paudel+arc4@a5sync.com and save. Quote the message you see, then check the stored email.
   If the save is refused, cancel the edit.
8. Repeat step 2, but this time click "Restore customer" in the box. Note the toast and where you land.
9. Check the Customers list: is there exactly ONE "QA-ARC-04 Target" and is it active again?

## Expected
- Step 2 shows the restore question as a confirmation box (not an error toast) with a restore button and Cancel; no duplicate is created.
- Cancel keeps the create form open and creates/restores nothing.
- The archived Target is not in the Create Order customer picker (and not in the Invoice / Payment Link pickers, if they could be opened without creating); the live customer is.
- Changing Live's email to the archived email is refused with the "This email belongs to an archived customer…" message and nothing is saved.
- "Restore customer" shows toast "Customer restored", and the customer page of the existing Target opens. There is still exactly one Target.
