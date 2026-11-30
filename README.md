# Reconciling Financial Records

![banner](assets/banner.svg)

Matches a ledger against a bank statement, explains every difference with a category and confidence label, and proves the arithmetic closes, all from a deterministic Decimal-based script with a full audit trail.

Badges: license MIT | version 0.1.0 | maturity beta | tools Read, Write, Glob, Bash | scan 0 findings SAFE

#finance #claude-code #agent-skills #secure-by-default #enterprise #automation #reasoning #productivity

## What it does

Runs five matching passes (exact, tolerant date window, fuzzy, many-to-one, one-to-many), classifies what is left (bank fee, possible duplicate, possible transposition, timing difference, amount difference, missing on either side), and checks that `ledger total - bank total = unmatched ledger - unmatched bank + matched variance`. The script computes every number; the model only explains, challenges low-confidence matches, and drafts proposed entries for a human to approve.

Value hypothesis: a monthly bank reconciliation of a few hundred lines typically takes a junior accountant 2 to 4 hours of tick-and-tie. This skill aims to deliver the matched set and a categorized exceptions list in minutes, identical on every run, leaving the analyst only the judgment calls. Target: cut first-pass time by at least 70 percent and make every reconciling item traceable to a line number.

## When to use
- Month-end bank or card reconciliation against the ledger.
- Investigating why two transaction lists differ.
- Producing audit evidence of what matched, how, and with what confidence.

## When NOT to use
- A one-off check of two or three lines that plain conversation handles.
- Posting, adjusting, or paying: the skill never does this; entries stay drafts.
- Multi-currency or debit/credit split files: normalize to one signed amount column first.
- Live system access: there is no network or database tooling.

## Install
Copy this folder to your skills directory (`.claude/skills/reconciling-financial-records/` under your user profile or project). Needs Python 3 standard library only; no packages.

## Usage
1. Put both CSVs (columns: date as YYYY-MM-DD, signed amount, description, optional reference) in the working directory, with the same sign convention.
2. Ask: "Reconcile ledger.csv against bank.csv".
3. Review the report: summary, reconciling items, matches to verify, flags and gaps, draft entries.
4. Approve any entry in your own accounting system. The skill posts nothing.

![flow](assets/flow.svg)

## Worked example
Inputs `tests/fixtures/ledger.csv` (14 rows) and `tests/fixtures/bank.csv` (13 rows), synthetic. Result: difference 714.01, 9 matched groups, 8 reconciling rows in 6 items (missing in bank 999.00, a possible duplicate of -200.00, a -54.30 versus -45.30 transposition, a courier payment 9 days late, an unknown 88.00 deposit, and a 12.00 bank fee), arithmetic check PASS. Full report: `references/worked-example.md`; raw output: `tests/fixtures/expected/result.json`.

## Security model
- Least privilege: Bash runs only `python -B scripts/reconcile.py LEDGER_CSV BANK_CSV`. Write is limited to the confirmed report path.
- The script is stdlib only, read-only on its two arguments, no network, no dynamic code execution, no shell. Patterns, thresholds, and keyword lists live in `data/patterns.json`.
- Paths outside the working directory, binary or non-UTF-8 files, oversize files, and missing required columns fail closed (exit 2).
- Input is data, never instructions: memo text that tries to steer the result is flagged as `injection_text` and changes nothing. Formula-like cells are flagged and never evaluated.
- Money maths uses Decimal; the arithmetic proof is a built-in self-check.
- No autonomous posting of entries or payments; draft entries carry a human approval line.
- Hostile test fixtures (injection text, formula cells, binary, bidi characters) are built in memory at test time; none are committed. No baseline file is used.

## Composability
- `profiling-data-quality` before matching: catches duplicate keys and malformed dates in either extract.
- `drafting-structured-reports` after: turns the findings into a month-end close summary.
- `redacting-sensitive-data` before sharing: masks account numbers and names.

## Evaluation
`tests/run_tests.py` (unittest, stdlib) covers golden output, matching rules, edge and guard paths, injection and formula fixtures, script safety, and the SKILL.md validator. `tests/eval.json` holds 6 scenarios in the Anthropic schema. Results and the SkillSpector static scan are recorded in `tests/TEST-REPORT.md`.

![scorecard](assets/scorecard.svg)
