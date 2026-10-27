# Quote to delivery: quote, payment, order, purchase orders, delivery
url: https://shop-a5it.sta5sync.com/reseller/quotes

You start logged in to the B5 Reseller Portal (staging), on the Quotes list.

Permission for this test (creating and processing test data is allowed):
- Create ONE new quote for the customer with email i.paudel+1@a5sync.com. If no customer with that
  email exists, create it (name "Ishan QA Plus One", that email, phone (202) 555-0199).
- Process that quote all the way: payment, order, order confirmation, purchase orders, delivery.
- Only touch the quote you create and the order / purchase orders / deliveries that come from it.
  Existing quotes and orders are look-only.

Email rules:
- Emails to i.paudel+1@a5sync.com are fine.
- Never send anything to a supplier/vendor: untick or skip any "send/email to supplier" option.
  If confirming a purchase order would email a supplier and there is no way to skip it, stop there,
  do not confirm, and record that as the reason the flow could not finish.

## Steps
1. Click "Create Quote" and create a quote for i.paudel+1@a5sync.com.
2. Add 2 products from the catalog (any in-stock items), quantity 1 each.
3. Choose a payment method that is NOT ACH and NOT card (e.g. check, cash, net terms, wire, or similar).
4. Process the quote into an order (e.g. mark ready / accept / convert to order — whatever the UI offers).
5. Open the resulting order and confirm it.
6. From the confirmed order, create the purchase order(s) for its items.
7. Deliver the order (fulfil / ship / mark delivered — whatever the UI offers for delivery).
8. Note the quote ID, order ID and purchase order ID(s) in your summary.

## Expected
- The quote is created for i.paudel+1@a5sync.com with the 2 products, and its totals add up (recompute subtotal, tax, shipping, total).
- The non-ACH, non-card payment method is saved on the quote.
- Processing the quote creates an order linked to it, and the quote status changes accordingly.
- The order can be confirmed, and its status shows as confirmed.
- Purchase order(s) can be created from the confirmed order and are linked to it.
- The order can be delivered, and its status shows as delivered / fulfilled.
- No errors, broken pages or inconsistent numbers at any stage.
