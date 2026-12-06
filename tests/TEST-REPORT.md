# Test report: reconciling-financial-records

Run: `python -B tests/run_tests.py` (unittest, stdlib). Measured result: **64 tests, 64 passed, 0 failed**, about 2 seconds of test time.

| Group | Tests | Covers |
|---|---|---|
| GoldenTests | 6 | Fixture output equals `expected/result.json` (library and CLI), determinism, arithmetic proof, categories, worked-example checklist |
| MatchingTests | 11 | Date window boundary, Decimal precision, one-to-many, ambiguity labelling, amount difference, sign handling, parenthesised and thousands amounts, 3000-row input, arithmetic on messy data |
| EdgeAndGuardTests | 24 | Empty, whitespace, binary, non-UTF-8, oversize, missing column, no valid rows, header only, missing path, wrong arg count, directory, path outside working directory, rejected and ragged rows, BOM and unicode, bidi and control characters stripped, truncation, row limit, skipped-pass gap, oversize cell (guard error, no traceback), 28-digit amounts rejected, 19-digit amounts exact, failed arithmetic check is a guard error, debit/credit file fails closed, 800 unrelated rows per side under 20 seconds, same-day flood hits the cap and reports a gap |
| InjectionTests | 9 | Three injection phrasings flagged with results unchanged versus a control, bank-side text, reference cell, date cell, formula-like cells flagged never evaluated, formula in amount rejected, negative and signed-zero amounts not flagged, trailing-zero transposition |
| ScriptSafetyTests | 3 | No banned APIs or file writes in the script, patterns live in data, patterns.json valid |
| SkillValidatorTests | 11 | Frontmatter, allowed-tools, owner and license, body length, referenced files exist, layout, forbidden strings and hidden characters, static SVGs, eval.json schema, README sections |

Hostile fixtures (injection text, formula cells, binary, bad encoding, bidi characters) are built in memory from fragments; the tests write no files. The scenario 4 eval input is produced only on request with `python -B tests/run_tests.py --build-evals DIR`. Committed fixtures are benign synthetic CSVs (including a debit/credit file) plus the golden output.

## SkillSpector static scan

SkillSpector 2.13.8, static and LLM stages (claude_cli provider), run alone on the release tree of this repository: analysis complete, 0 findings, risk 0 (SAFE), no baseline. This is a self-run scan, not an NVIDIA review or certification.
