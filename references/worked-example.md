# Worked example (bundled synthetic fixtures)

Input: `tests/fixtures/ledger.csv` (14 rows) and `tests/fixtures/bank.csv` (13 rows), March 2026. Command: `python -B scripts/reconcile.py tests/fixtures/ledger.csv tests/fixtures/bank.csv`. Raw output: `tests/fixtures/expected/result.json`.

## Report (what the skill writes)

Status: RECONCILED WITH ITEMS
Inputs: ledger.csv 14 rows, total 1966.70; bank.csv 13 rows, total 1252.69.

### Summary
- Difference (ledger minus bank): 714.01
- Matched groups: 9 (6 exact, 1 tolerant, 1 fuzzy, 1 many-to-one)
- Unmatched: 4 ledger (684.70), 4 bank (-29.30)
- Arithmetic check: unmatched ledger 684.70 minus unmatched bank (-29.30) plus matched variance 0.01 = 714.01, equals the difference: PASS

### Reconciling items
| Source | Line | Amount | Category | Confidence | Explanation | Proposed action |
|---|---|---|---|---|---|---|
| ledger | 14 | 999.00 | missing_in_bank | confirmed | Invoice 1009 Lumen has no bank receipt; reason not in the data | Chase the customer or check for an unsent deposit |
| ledger | 13 | -200.00 | possible_duplicate | verify | Repeats line 12 (Consulting Nova); the bank shows one payment of 200.00 | Reverse the extra posting if the payment was made once |
| ledger 11 / bank 10 | -54.30 / -45.30 | possible_transposition | verify | Same digits in a different order, delta -9.00 (ledger side minus bank side) | Check the vendor invoice; correct whichever side is wrong |
| ledger 10 / bank 9 | -60.00 | timing_difference | verify | Courier Fastway: ledger 2026-03-28, bank 2026-04-06 (9 days) | No entry; carry as reconciling item until next period is confirmed |
| bank | 14 | 88.00 | missing_in_ledger | confirmed | Unknown deposit with no ledger record; reason not in the data | Identify the payer before booking anything |
| bank | 12 | -12.00 | bank_fee | confirmed | Monthly account fee | Draft expense entry (below) |

### Matches to verify
- M008 fuzzy: ledger line 15 (-33.10) with bank line 13 (-33.11), same description, variance 0.01, medium confidence.
- M009 many-to-one: ledger lines 7 and 8 (500.00 + 250.00) with bank line 7 (750.00), medium confidence.

### Flags and gaps
None.

### Draft entries (DRAFT, not posted)
1. Debit bank charges 12.00, credit bank 12.00. Source: bank line 12. Approval: pending (controller).

### Decision log
Passes: exact 6, tolerant 1, fuzzy 1, many_to_one 1, one_to_many 0. Tools used: Read, Bash (once), Write (once). No entries were posted. High-impact actions await human approval.

## Checklist the example satisfies
- Every line cited exists in the JSON; totals equal the JSON.
- Both halves of each counterpart pair are shown, not auto-matched.
- Only the fee gets a draft entry; amounts that disagree are left to a human.
- No invoice numbers or reasons are invented.
