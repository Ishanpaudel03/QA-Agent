# QA-MO-11 Navigation, refresh, cancel and unsaved changes
url: https://shop-a5it.sta5sync.com/reseller/orders

You start logged in to the B5 Reseller Portal (staging), on the Sales Orders list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Permission for this test: do NOT press the final Create button. You are testing the form only. Existing orders are look-only.

Test data rules:
- Select the customer with email i.paudel+1@a5sync.com ("Ishan QA Plus One").
- Never choose Card or ACH. Emails / links only to i.paudel+1@a5sync.com; never to suppliers.

How to judge:
- Losing work silently is a BUG; losing it with a clear warning is CORRECT. A broken page, a blank form or a stale value after navigating is a BUG.
- If a control in the steps does not exist or cannot be reached, that is a finding: record it and continue
  with the next step instead of searching endlessly.

## Steps
1. Open "Create Order", select the customer, add one catalog product and fill the shipping address. Note the total.
2. Click a sidebar link (for example Contacts) WITHOUT creating the order. Is there an "unsaved changes" warning? Go back to the create page and
   note whether the form is empty or restored.
3. Rebuild the same form, then reload the browser page (F5). Is the work kept, lost with a warning, or lost silently?
4. Rebuild it, then press the browser Back button, then Forward. Note the form state.
5. Look for a Cancel / Discard button. Use it with a filled form: is there a confirmation? Does the list show no new order?
6. Open the create page in a SECOND browser tab and fill different items there. Switch back to the first tab. Do the two forms stay independent?
7. Open the create page directly via its URL (https://shop-a5it.sta5sync.com/reseller/orders/create). Check it works and the layout is not broken.
8. Resize the browser window to a narrow width (for example 800 px), then back. Check nothing overlaps, that all fields stay reachable, and that the typed data stays.
9. Open a dialog (customer picker, product picker or payment), press Escape, and click outside it. Check it closes without changing anything.
10. Search the Sales Orders list for the customer and confirm that no order was created during this test.

## Expected
- Leaving or reloading a filled form warns the tester or clearly restores the work; it never loses data silently.
- Cancel / Discard asks for confirmation and creates nothing.
- Two tabs do not interfere; the direct URL works.
- The layout survives resizing; dialogs close cleanly with Escape or an outside click.
- No order is created by any of these actions.
