# Create a new customer from the Contacts module
url: https://shop-a5it.sta5sync.com/reseller

You start logged in to the B5 Reseller Portal (staging).

Permission: creating exactly ONE new customer named "Ishan Claude" is allowed in this test.
Do not edit or delete any existing record. Do not send any email, SMS or invitation to the contact.
If saving fails, you may fix the form and save once more, but never create a second "Ishan Claude".

Test data for fields the form requires (use only what is required):
- Name: first name "Ishan", last name "Claude" (or "Ishan Claude" if there is one name field)
- Email: ishan.claude+qa@example.com
- Phone: +1 555 010 0199
- Anything else required: obviously fake test values, e.g. "QA test"

## Steps
1. Find the Contacts module (sidebar menus or "Search pages").
2. Start creating a new customer / contact of type customer.
3. Fill in the required fields with the test data above.
4. Save.
5. Go to the contacts list and search for "Ishan Claude".

## Expected
- Saving succeeds: a success message or the new customer's page is shown, with no error.
- The customer appears in the contacts list when searching for "Ishan Claude".
- The customer's details show the name "Ishan Claude".
