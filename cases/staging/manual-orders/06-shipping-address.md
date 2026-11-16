# QA-MO-06 Shipping and billing address fields
url: https://shop-a5it.sta5sync.com/reseller/orders

You start logged in to the B5 Reseller Portal (staging), on the Sales Orders list. You are a senior manual QA
engineer: be precise, try to break things, and back every claim with exact on-page values.

Permission for this test: do NOT press the final Create button. You are testing the form only.

Test data rules:
- Select the customer with email i.paudel+1@a5sync.com ("Ishan QA Plus One") and add one catalog product first.
- Never choose Card or ACH. Emails / links only to i.paudel+1@a5sync.com; never to suppliers. Existing orders are look-only.

How to judge:
- For invalid input, a validation message or a blocked action is CORRECT. Accepting invalid input, silently changing a
  value (say what it became), a crash/blank page, or an unhelpful error is a BUG.
- A required field must be marked required AND enforced. A field marked required that is silently skipped is a BUG, and so is an
  unmarked field that is enforced.
- If a control in the steps does not exist or cannot be reached, that is a finding: record it and continue
  with the next step instead of searching endlessly.

## Steps
1. Open the shipping information form. List every field and mark which show a required marker (*).
2. Fill a full valid address: QA Tester, 123 Test Street, Springfield, IL, 62704, United States. Save / apply it. Confirm the form shows it back correctly.
3. Clear ONE required field at a time (first name, last name, street, city, state, ZIP, country), try to save / continue each time,
   and note whether it is blocked and what the message says. Restore the field afterwards.
4. Try these ZIP / postal codes with state IL: 62704-1234, 6270, ABCDE, "  ", 000000000000, and a 300-character string.
5. Enter names and streets with: O'Brien-Smith, José Álvarez, 日本太郎, <b>x</b>, emoji 🚀, and 300 characters. Check each is accepted or
   rejected clearly and is shown back as plain text.
6. Change the country, and check whether the state list changes to match, and whether the ZIP rule changes.
7. Find the "Same as shipping address" option for billing. Tick it with a filled shipping address and check billing copies every field.
   Then edit the shipping address and check whether billing follows. Untick it and check billing becomes editable and keeps its values.
8. With the shipping address EMPTY, tick "Same as shipping address". What is copied? Is that an error, a warning or silent?
9. Save the address, change a field, close the form without saving, and re-open it. Is the unsaved change gone?

## Expected
- Required fields are marked and enforced, each with a clear message.
- Invalid ZIPs are rejected or at least flagged; free text is stored and shown as literal text.
- The state list follows the country.
- "Same as shipping address" copies all fields, behaves predictably when edited later, and cannot copy an empty address silently.
- Closing without saving discards the change.
