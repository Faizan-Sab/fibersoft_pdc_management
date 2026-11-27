# PDC Management — User Guide

## Receiving a customer cheque
1. **Post Dated Cheques → New Received Cheque** (or *Create → Receive Post Dated Cheque* on a Sales Invoice / Customer).
2. Select the customer — the cheque history card shows past cheques, dishonours, overdue count,
   invoice outstanding and PDC coverage, with risk flags.
3. Enter cheque number, bank, cheque date, maturity date and amount. A duplicate number for the same
   bank warns immediately and is blocked on save.
4. **Get Outstanding Invoices** → tick invoices → allocated oldest-first. Edit amounts if needed.
   Whatever is not allocated stays as an advance.
5. Attach front/back images, Save, Submit. Print the **Receipt Voucher** from *View*.

## Custody
*Actions → Transfer Custody* records who holds the cheque and where (safe, finance, etc.). Every
handover appears on the timeline.

## Depositing
**Create Deposit Batch** → *Get Cheques In Custody* → choose cheques → select destination bank
account, slip number, attach slip → Submit. Print the **Deposit Slip**. *Actions → Submit for
Clearance* when the bank confirms receipt.

## Recording clearance
From the deposit: *Actions → Record Clearance* (all pending cheques loaded). Enter bank charges /
withholding tax per cheque — realized amount recalculates. Clear only some cheques for a partial
batch. Submit → cheques become **Realized** and the batch shows Partially Cleared / Cleared.

## Issued cheques
**New Issued Cheque** → supplier → issuing bank account → allocate purchase invoices → (Approve if
required) → Submit. Then *Mark Delivered* (recipient, acknowledgement), *Mark Presented*, and
*Record Clearance* when the bank debits it.

## Dishonour
*Actions → Record Dishonour* → reason, bank memo, bank charges (and whether recoverable from the
party), responsible person and follow-up date → Submit. Invoices are re-opened, alerts are sent and
a follow-up To-Do is created. Use *Add Follow-up* to log calls/visits and update recovery status.
From there: **Create Replacement Cheque**, **Return Cheque to Party** or **Re-deposit**.

## Replacement and return
Replacement links the new cheque to the original, transfers invoice allocations and keeps the full
chain (shown on both cheques' timelines). Return records the reason, the person and
acknowledgement. Both reverse the original's accounting exactly once.

## Cancelling
*Actions → Cancel Cheque* (remarks required). Only possible before the cheque reaches the bank;
afterwards use Return / Dishonour.

## Dashboard
12 KPI cards (amount, count, share, change vs. previous period) and 8 charts. Every card, bar,
legend item and table row opens the matching filtered cheque list. Charts offer Amount/Count,
expand and CSV download. Filters: company, dates, type, customer, supplier, bank, status, currency.
*⋯ → Print Dashboard* prints a clean layout.
