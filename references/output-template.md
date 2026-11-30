# Report template

Write the report to the confirmed path (default name: reconciliation-report, markdown). Keep every number identical to the script JSON.

```
# Reconciliation report: <ledger file> vs <bank file>

Status: RECONCILED WITH ITEMS | NOT TRUSTWORTHY (arithmetic check failed)
Inputs: <file>: <valid rows> rows, total <amount>, sha256 <first 12 chars> (one line per file)

## Summary
- Difference (ledger minus bank): <amount>
- Matched groups: <n> (<n> exact, <n> tolerant, <n> fuzzy, <n> group)
- Unmatched: <n> ledger, <n> bank
- Arithmetic check: explained <amount> = difference <amount> -> PASS

## Reconciling items
| # | Source | Line | Date | Amount | Category | Confidence | Explanation | Proposed action |

## Matches to verify
Matches that are fuzzy, group, or ambiguous, with both sides' lines and variance.

## Flags and gaps
Injection or formula-like cells, rejected rows, skipped passes. State "none" if empty.

## Draft entries (DRAFT, not posted)
Each entry: accounts and amount as text, source item, reason, "Approval: pending (controller)".

## Decision log
Passes run with counts, corrections made in the self-check, tools used (Read, Bash once, Write once), and the line "No entries were posted. High-impact actions await human approval."
```
