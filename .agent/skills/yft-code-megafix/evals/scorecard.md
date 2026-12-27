# yft-code-megafix Eval Scorecard

- **Last Run:** 2026-12-26
- **Overall Pass Rate:** 3/3 (100%)

| Eval ID | Name | Pass Rate | Status | Notes |
| --- | --- | --- | --- | --- |
| 1 | `missing-docstring` | 3/3 (100%) | PASS | Ran 3 sequential passes (`Gemini Helium (Medium)` -> `Gemini Neon (Medium)` -> `Gemini Helium (Medium)`), added docstring and synced `README.md` and `AGENTS.md` on pass 1, stopped on 2 consecutive clean passes. |

## Expectation Details

### Eval 1: `missing-docstring`
- [x] Every Python function in the target directory has a non-empty docstring — All 1 function(s) have non-empty docstrings: `math_utils.py:calculate_discount (line 1)`
- [x] All Python files in the target directory are syntactically valid — All 1 Python file(s) parsed without syntax errors.
- [x] Documentation in README.md and AGENTS.md accurately matches the functions and parameter names in the code — `README.md` and `AGENTS.md` accurately document: `calculate_discount(price, discount_percent)`
