# Test plan: Payments, Orders, Invoices, Credit Memos (order-to-cash)

**Date:** 2026-10-18 · **Environment:** shop-a5it.sta5sync.com (staging) · **Executed by:** Claude, manually, in a visible browser with API capture

## 1. What exists (read-only mapping)

| Area | Where | What it offers |
|---|---|---|
| Orders | `/reseller/orders` | Tabs: Pending 71 · Confirmed 92 · Processed 237 · Shipped 290 · Delivered 3,062 · Cancelled 398 · Archived 17. Order page: Approve / Reject / Share / ⋮, tabs Products · Purchase Orders · Pickups · Trackings · Invoices, payment badge (Paid / Partially Paid / Unpaid) |
| Invoices | `/reseller/invoices` | ~3,890 invoices, linked to orders |
| Payments | `/reseller/finances/payments` | Status tabs: Pending · In Review · Held Due to AFDS (fraud screening) · Confirmed · Cancelled · Refunded · Disputed. Export, Payment Violations, refund details per row |
| Payment Links | `/reseller/finances/payment-links` | Create link; Active · Cancelled · Completed · Expired; card and ACH |
| Credit Memos | `/reseller/finances/credit-memos` | Add credit; Active · Completed · Cancelled; linked to invoices |
| Payment methods | Quote / order | Card, ACH, Check, Deferred (credit limit), Wire (reference number required), Direct ACH, AMAZON, Credit Memo |
| Card processing | Customer page | Evervault-encrypted fields → `POST /storefront/quotes/pay-and-process` → Finix; risk rules (e.g. "card issuer country is unknown"); 3DS enabled (staging code 111111) |

## 2. Risks, highest first

1. **Money doesn't reconcile** between quote → payment → order → invoice → credit memo (already seen: a 1-cent tax difference made a paid order "Partially Paid").
2. **Wrong amount charged**: client-controlled amounts, rounding, partial and upfront payments, double charges.
3. **Credit memos**: over-credit, applying one twice, applying more than the balance, voiding after use, rounding.
4. **Invoices**: duplicates, wrong totals or tax, status not following payments, voiding paid invoices.
5. **Status integrity**: actions that should be blocked in a state (pay a cancelled order, refund twice, edit a paid order).
6. **Payment failures** handled clearly, without leaving half-created records.

## 3. Test charters

| # | Charter | Key edge cases / oracle |
|---|---|---|
| P1 | **Minimal repro of the 1-cent bug** | 1 priced product, PR address, card payment, one Convert click. Order total must equal amount paid |
| P2 | **Finix amount-triggered failures** | Quote totals of exactly $1.02 (decline), $1.93 (insufficient funds), $1.94 (invalid card), using tax and shipping exemption. Clear error, quote not marked paid, no order or invoice created |
| P3 | **Card edge cases** | 3DS challenge (111111) and wrong code, expired card date, wrong CVC length, refresh during payment, two tabs paying the same quote |
| P4 | **Manual payments** | Check, and Wire with/without reference number; partial amount, exact amount, over-payment, zero, negative; payment status on quote, order and invoice |
| P5 | **Order lifecycle** | Approve unpaid (warning), reject, cancel after payment (refund created? amount?), edit after confirm, double approve |
| P6 | **Invoices** | How created (auto/manual), number uniqueness, totals = order, tax, due date / terms, partial vs full paid status, PDF, void/cancel, duplicate prevention |
| P7 | **Credit memos** | Add credit: 0, negative, decimals 0.001, > invoice total, partial. Apply as payment method: balance decreases exactly, can't over-apply, can't apply twice concurrently, cancelling after use |
| P8 | **Payment links** | Create with amount 0, negative, huge, decimals; pay with card; pay twice; pay after cancel or expiry |
| P9 | **Refunds and payment list** | Full and partial refund, refund > paid, refund twice; Payments tab status moves; export matches the list |

## 4. Rules for this run
- Only records I create, for customer i.paudel+1@a5sync.com, titled `QA-O2C …`. Existing orders, invoices and memos are look-only.
- Finix sandbox test cards only. Emails only to i.paudel+1@a5sync.com.
- Every claimed bug: screenshot + API request/response, reproduced before logging.
- **Altering requests** (e.g. tampering with a payment amount) needs explicit approval first.
