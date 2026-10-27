# Deliver order #526866568 (from quote #3884)
url: https://shop-a5it.sta5sync.com/reseller/orders/526866568

You start logged in, on order #526866568. It was created from quote #3884, is confirmed, and has
purchase order #1544146506 (vendor Dell, drop-ship, submitted manually). Its 2 items show "Delivered: 0".

Permission: complete delivery for THIS order and its purchase order only. Recording shipments,
tracking numbers and receipts for them is allowed. Do not touch any other order or PO.

Test data: carrier any option offered; tracking number QA-TRACK-0001 (and QA-TRACK-0002 if a second
is needed); today's date where a date is required.

Email rules: emails to the customer i.paudel+1@a5sync.com are fine. Never send anything to the
supplier/vendor: pick "manual" / "don't notify" options. If delivery can only be done by emailing
the vendor, stop and record that.

## Steps
1. Find how this order gets delivered. Likely places: the purchase order's Tracking tab
   ("Add New Shipment"), the order's Trackings / Pickups tabs, the order's Fulfill / More actions
   menu, or the Warehouse module.
2. Add a shipment for the purchase order's items with the test tracking data.
3. Mark the shipment / items as delivered (or received, then delivered), whatever the UI offers.
4. Return to order #526866568 and check its status and each item's delivered count.

## Expected
- A shipment with tracking QA-TRACK-0001 can be added and is shown on the PO and the order.
- The items can be marked delivered: each line shows "Delivered: 1".
- The order status changes to delivered / fulfilled / completed.
- No errors or inconsistent numbers along the way.
