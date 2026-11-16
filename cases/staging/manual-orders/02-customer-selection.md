# QA-MO-02 Customer search and selection
url: https://shop-a5it.sta5sync.com/reseller/orders

You start logged in to the B5 Reseller Portal (staging), on the Sales Orders list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Permission for this test: do NOT press the final Create button. You are testing the form only. Do not create or edit customers.

Test data rules:
- The customer to select is the one with email i.paudel+1@a5sync.com ("Ishan QA Plus One").
- Never choose Card or ACH. Emails / links only to i.paudel+1@a5sync.com; never to suppliers. Existing orders are look-only.

How to judge:
- A search that finds nothing should say so clearly. A crash, a blank dialog, an error toast or results that do not
  match the search are BUGS.
- If a control in the steps does not exist or cannot be reached, that is a finding: record it and continue
  with the next step instead of searching endlessly.

## Steps
1. Open "Create Order" and open the customer picker.
2. Search "zzzzqq" (nothing should match). Search only spaces. Search with the box empty. Note what each shows.
3. Search "Ishan" (partial name), then "ishan" in lower case, then "ISHAN". Do the results match, and is case ignored?
4. Search the full email i.paudel+1@a5sync.com, then the same email in upper case, then only "a5sync.com".
5. Search each of these and check there is no error or odd result: %   '   "   <script>alert(1)</script>   a 300-character string.
6. Select the customer. Note exactly what the form now shows (name, email, phone, address) and whether the shipping address is pre-filled.
7. Add one catalog product, then change the customer to a different customer. Do the items stay? Does the address change? Is there a warning?
8. If there is a way to remove / clear the selected customer, use it and note what happens to the items and totals.
9. Open the customer's record in the Contacts module and compare name, email and phone with what the order form showed.
10. If the picker has a "new customer" option, open it and then cancel. Confirm no customer was created (search for it).

## Expected
- Searches are tolerant of case and partial text, and "no results" is shown clearly.
- Special characters and long text never break the dialog.
- The selected customer's details equal the Contacts record.
- Changing the customer never leaves the order in an inconsistent state without a warning.
