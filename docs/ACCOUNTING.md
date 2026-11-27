# Accounting implications of each PDC method

All entries are standard Journal Entries (voucher type *Bank Entry* when a bank account is involved),
carrying the cheque number/date and the fields **PDC Cheque / PDC Event / PDC Document**.
The method is frozen on each cheque at submission; changing it later affects only new cheques.
Example: customer cheque 100,000 allocated 70,000 to SINV-1 and 30,000 unallocated (advance);
the bank deducts 200 charges.

## 1. Memo-only PDC tracking
| Event | Entry |
|---|---|
| Receive / Deposit | none — invoices stay outstanding (other cheques cannot over-allocate them) |
| Realize | Dr Bank 99,800 · Dr Bank Charges 200 · Cr Debtors 70,000 (against SINV-1) · Cr Debtors 30,000 (advance) |
| Dishonour after realization | mirror: Dr Debtors 70,000 (SINV-1 re-opened) · Dr Debtors 30,000 · Cr Bank · Cr Charges |

*Best when:* you only want the ledger to move when money moves. Balance sheet does not show cheques in hand.

## 2. PDC clearing account method (default)
| Event | Entry |
|---|---|
| Receive | Dr PDC Received 100,000 · Cr Debtors 70,000 (SINV-1) · Cr Debtors 30,000 (advance) |
| Deposit | none |
| Realize | Dr Bank 99,800 · Dr Bank Charges 200 · Cr PDC Received 100,000 |
| Dishonour / Return / Replace before realization | Dr Debtors 70,000 (SINV-1) · Dr Debtors 30,000 · Cr PDC Received 100,000 |
| Issue (supplier) | Dr Creditors (against PINV) · Cr PDC Payable |
| Clear (issued) | Dr PDC Payable · Cr Bank |

*Best when:* the customer's account should show the cheque as received, while the balance sheet
shows "cheques in hand" separately from cash. Not cash until realized.

## 3. Advanced accounting workflow
As method 2, plus:
| Event | Entry |
|---|---|
| Deposit | Dr Cheques Clearing · Cr PDC Received |
| Realize | Dr Bank · Dr Charges · Cr Cheques Clearing |
| Present (issued) | Dr PDC Payable · Cr Cheques Clearing |
| Clear (issued) | Dr Cheques Clearing · Cr Bank |

*Best when:* you want to see exactly what is in the safe versus in transit at the bank.

## Reversals
Dishonour, return and replacement never cancel or edit earlier entries. The engine nets all live
entries of the cheque and posts **one mirror entry** on the event date, re-opening the exact invoice
references. Un-allocated advances are reconciled against the mirror automatically, so no stale open
items remain. Cancelling the PDC document that caused an event (deposit, clearance, dishonour,
return, replacement) cancels only that event's entry and restores the previous status.

Bank charges on dishonour post separately: Dr Bank Charges (or Dr Party, if "Recover from Party") · Cr Bank.
With "Reopen Invoices on Dishonour" switched off and a Dishonoured Cheques Account set, the dishonoured
amount moves to that receivable/payable account against the party instead.

## Foreign currency
Cheque currency must match the allocated invoices. PDC accounts may be in the cheque currency or the
company currency (map per currency in settings). The clearance exchange rate may differ from the
receipt rate; the difference is posted to the company's Exchange Gain/Loss account.
