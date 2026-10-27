# Test plan: Quotes module (B5 Reseller Portal, staging)

**Date:** 2026-10-18 · **Tester:** qa-agent (designed and reviewed by a human + Claude) · **Environment:** shop-a5it.sta5sync.com/reseller

## 1. Approach

The first pass (one quote, 2 products, default values, straight through to delivery) was a **smoke test**: it shows the main path works, but says nothing about edge cases.
This plan is **risk-based**. We first mapped every control in the module without changing anything, then designed cases around the places where defects cost the most money or trust.

Techniques used:
- **Boundary values and input groups:** quantities 0 / -1 / 1.5 / 9999 / 99999999 / text / empty, and the same idea for prices, margins, percentages and dates.
- **Independent oracle:** every number is recomputed by hand (line = qty × price, totals, margin, tax ratio, upfront split), not trusted from the screen.
- **State transitions:** Draft → Ready → Completed → Ordered, plus Cancelled, Archived and Expired. Which actions must be blocked in each state.
- **Data integrity across modules:** quote → order field-by-field, and a quote that can be converted only once.
- **Negative and robustness tests:** HTML and script injection in text fields, double-clicks, Back and Refresh in the middle of a change.

## 2. What the module offers (from the read-only mapping)

| Area | Controls |
|---|---|
| List | 9 status tabs with counts, search, All Filters (Status / Tags / Payment Method / My Quotes Only), Sort By (Amount only), column options, pagination, row actions (View, Generate Quote Link, Duplicate, Archive) |
| Create | One field: title (required) |
| Detail header | Cancel, Connect to Deal, More actions (Duplicate this quote), "Shipping is outdated" banner with Calculate manually / automatically |
| Quote card | Title, status, Refresh, PO number, created, created by, expiry, customer remarks |
| Items | Products and services tables, add item, search, sort, delete selected, drag to reorder, qty, cost, margin, unit price, tax category, per-line tax and shipping in $ or %, line exemptions, stock and vendor-distribution popovers |
| Summary | Sub-total, tax (with taxed and not-taxed split), tax breakdown, exempt tax, shipping (custom/auto, recalculate, exempt), quote total, estimated margin |
| Customer / Shipping / Bill To | Customer and organization links, tax exemption, risk, shipping address, add bill-to or use the shipping address |
| Payment | Methods, deferred payment (disabled), upfront % with the pay-now / pay-later split |

## 3. Cases

| # | Case | Main risk | Kind |
|---|---|---|---|
| 01 | Create: title validation, injection, unicode, duplicates | Bad data, script injection | Negative |
| 02 | Line items: various product types, quantity boundaries, merge, delete, pagination | Wrong totals, overselling | Boundary |
| 03 | Pricing: unit price ↔ margin, below cost, 0, negative, rounding, 100% margin | Money errors, NaN | Boundary / oracle |
| 04 | Tax: per-line rates, labels vs math, line and quote exemptions | Tax errors (legal risk) | Oracle |
| 05 | Shipping: auto vs manual, $ and % lines, outdated banner, exemptions | Wrong totals | Oracle / state |
| 06 | Payment methods and upfront split | Wrong amount charged | Boundary / oracle |
| 07 | Lifecycle: duplicate, archive, cancel, link, filter statuses | Editing locked quotes | State transition |
| 08 | Expiry date rules | Selling at expired prices | Boundary / state |
| 09 | Quote → order integrity, double conversion, lock after conversion | Duplicate orders, data loss | Integration |
| 10 | List: counts, search (incl. special characters), filters, sort, pagination (read-only) | Wrong or missing data in lists | Functional |
| 11 | Double-submit, Back, Refresh | Duplicate records, lost edits | Robustness |
| 12 | Customer, bill-to, shipping address effects on tax and shipping | Wrong tax by destination | Integration |

Case files: `cases/staging/quotes/*.md`. Each creates its own quotes titled `QA-xx …` for i.paudel+1@a5sync.com. Existing quotes are look-only. Card and ACH are never used. No emails go to suppliers.

## 4. Findings already made during the read-only mapping

Found by reading and recomputing the existing quote #3847, before any test ran:
1. **Tax % labels disagree.** Summary shows "Tax (6.43%)" and "Taxed items (6.34%)". The effective rate on taxed items is $775.00 / $11,934.09 = 6.49%. Neither label matches. (6.43% is tax ÷ the whole sub-total, including non-taxed items.)
2. **The Status filter is missing statuses.** All Filters → Status offers All, Draft, Ready, Completed and Cancelled only. There are tabs for Approval, Ordered, Expired and Archived that can't be filtered.
3. **Money formatting is inconsistent.** The payment box shows "$2617.63" and "$10470.53" without a thousands separator. Everywhere else uses "$13,088.16".
4. **Selling below cost isn't flagged** (a margin of −26.29% on a line). This needs the business rule. It may be intended.
5. **Vendor logos fail to load**: `GET /api/v2/reseller-brands/logos/<brand>` is blocked by the browser (`ERR_BLOCKED_BY_ORB`), on every quote.

## 5. Limits of this run

- The agent's verdicts are candidates. Each claimed bug is checked against its screenshot before being reported.
- Parallel lanes create quotes at the same time, so cases avoid "All (N)" counts and use searches for their own `QA-xx` titles instead.
- Not covered: permissions and roles, other browsers and mobile, performance under load, email content.
