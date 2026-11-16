# QA-ARC-03 An archived customer's existing orders, quotes and invoices keep working and show the archived tag
url: https://shop-a5it--customer.fta5sync.com/reseller

You start logged in to the B5 Reseller Portal (staging) as a staff member who can edit customers. You are a senior manual QA
engineer: be precise, try to break things, and quote exact on-page values.

Feature under test: archiving never stops open work. The customer's old orders, quotes and invoices stay as they were, show a grey
"archived" tag on the customer card, and staff can still view and work on them.

Permission for this test: archive ONE existing test customer, look at its records, and restore it. This test is LOOK-ONLY for every
record: do not edit, ship, pay, cancel, convert or create anything, and never send an email.

Test data:
- Use only the customer with email i.paudel+1@a5sync.com ("Ishan QA Plus One"). It should already have orders from earlier QA runs.
  If it has none, record that as a finding and stop.
- Emails go only to i.paudel+... addresses.

How to judge:
- Write down each record's ID/number, status, total and date BEFORE archiving, then compare after. Any change is a BUG.
- If a control in the steps does not exist or cannot be reached, that is a finding: record it and continue with the next step
  instead of searching endlessly. If you are down to 12 actions, stop testing, do the restore/cleanup steps first, then write the summary.
- You MUST restore the customer at the end.

## Steps
1. Open "Ishan QA Plus One" (Customers list, search the email). Open its Orders, and any Quotes and Invoices it has. Write down up to
   2 orders (and 1 quote and 1 invoice if they exist): ID, status, total, date. Note whether any archived tag appears (it must not).
2. Open the customer's ⋮ menu → Archive → "Archive customer". Note the toast.
3. Open the first recorded order. Compare ID, status, total, date with step 1. Look at the Customer card under the customer's email.
4. Open the second order and compare the same way.
5. Open the quote (if any) and the invoice (if any) and compare them. Look for the archived tag on the Customer card (quote) or the
   Recipient Information card (invoice).
6. On the order, check which actions are still offered (status change, shipment, payment, create invoice). Only LOOK: do not click them.
7. Open the Sales Orders list and find those orders. Does the list still show them? Is there an archived tag or marker on the rows?
8. Open a DIFFERENT customer's order (not archived) and check there is NO archived tag.
9. Restore "Ishan QA Plus One" (⋮ → Restore → "Restore customer"). Reopen the first order and check the archived tag is gone.

## Expected
- All recorded orders, quotes and invoices still exist with the same ID, status, total and date after archiving.
- The Customer card on the order, the Customer card on the quote and the Recipient Information card on the invoice each show a grey
  "archived" tag under the email while the customer is archived.
- The order still offers the usual actions (status change, shipment, payment, create invoice); none is removed or blocked.
- A different customer's records show no archived tag.
- After restore the tag is gone everywhere and nothing else changed.
