"""Unit and integration tests for the yft-code-megafix eval suite.

Unit tests operate directly on in-memory data structures without IO.
A single integration test exercises filesystem IO end-to-end.
"""

from __future__ import annotations

import json
import shlex
import sys
import tempfile
import unittest
from pathlib import Path

EVALS_DIR = Path(__file__).resolve().parent
if str(EVALS_DIR) not in sys.path:
    sys.path.insert(0, str(EVALS_DIR))

from graders import (  # noqa: E402
    EXPECTATION_ALL_FUNCTIONS_HAVE_DOCSTRINGS,
    EXPECTATION_DOCS_MATCH_CODE,
    EXPECTATION_VALID_PYTHON_SYNTAX,
    ExpectationResult,
    build_grading_report,
    check_all_functions_have_docstrings,
    check_docs_match_code,
    check_valid_python_syntax,
    grade_expectation,
)
from run_evals import (  # noqa: E402
    DEFAULT_EVALS_PATH,
    GRADING_FILENAME,
    SKILL_ROOT,
    format_runner_command,
    load_evals,
    parse_eval_cases,
    run_eval_case,
    select_eval_cases,
)

SOURCE_WITH_DOCSTRING = '''
def add(a: int, b: int) -> int:
    """Return the sum of a and b."""
    return a + b
'''

SOURCE_WITHOUT_DOCSTRING = """
def add(a: int, b: int) -> int:
    return a + b
"""

SOURCE_WITH_BLANK_DOCSTRING = '''
def add(a: int, b: int) -> int:
    """   """
    return a + b
'''

SOURCE_WITH_ASYNC_AND_SYNC_DOCSTRINGS = '''
async def fetch_value(key: str) -> str:
    """Fetch a value by key."""
    return key


def helper(x: int) -> int:
    """Double x."""
    return x * 2
'''

SOURCE_SYNTAX_ERROR = "def broken(:\n    pass\n"

SOURCE_DISCOUNT = '''
def calculate_discount(price: float, discount_percent: float) -> float:
    """Calculate the discounted price."""
    return price * (1 - discount_percent / 100)
'''

README_MATCHING = """# Math Utilities

## `calculate_discount(price: float, discount_percent: float) -> float`

- `price`: Original item price.
- `discount_percent`: Discount percentage between 0 and 100.

Example: `calculate_discount(100.0, 20.0)` or `calculate_discount(price=100, discount_percent=20)`.
"""

AGENTS_MATCHING = """# Agent Guidelines

- `math_utils.py` defines `calculate_discount(price, discount_percent)`.
"""

README_STALE = """# Math Utilities

## `calculate_discount(amount, rate)`

- `amount`: Original item price.
- `rate`: Discount percentage.
"""

AGENTS_STALE = """# Agent Guidelines

- `math_utils.py` defines `calculate_discount(amount, rate)`.
"""


class GradersUnitTest(unittest.TestCase):
    """Pure in-memory unit tests for graders and runner helpers."""

    def test_docstring_check_passes_when_all_functions_have_docstrings(self) -> None:
        result = check_all_functions_have_docstrings(
            {"math_utils.py": SOURCE_WITH_DOCSTRING, "README.md": "# Docs"}
        )
        self.assertTrue(result.passed)
        self.assertEqual(result.text, EXPECTATION_ALL_FUNCTIONS_HAVE_DOCSTRINGS)
        self.assertIn("math_utils.py:add", result.evidence)

    def test_docstring_check_supports_async_functions(self) -> None:
        result = check_all_functions_have_docstrings(
            {"service.py": SOURCE_WITH_ASYNC_AND_SYNC_DOCSTRINGS}
        )
        self.assertTrue(result.passed)
        self.assertIn("service.py:fetch_value", result.evidence)
        self.assertIn("service.py:helper", result.evidence)

    def test_docstring_check_fails_when_docstring_missing(self) -> None:
        result = check_all_functions_have_docstrings(
            {"math_utils.py": SOURCE_WITHOUT_DOCSTRING}
        )
        self.assertFalse(result.passed)
        self.assertIn("math_utils.py:add", result.evidence)

    def test_docstring_check_fails_when_docstring_is_whitespace_only(self) -> None:
        result = check_all_functions_have_docstrings(
            {"math_utils.py": SOURCE_WITH_BLANK_DOCSTRING}
        )
        self.assertFalse(result.passed)

    def test_docstring_check_fails_when_no_files_or_no_functions(self) -> None:
        self.assertFalse(check_all_functions_have_docstrings({}).passed)
        self.assertFalse(
            check_all_functions_have_docstrings({"empty.py": "X = 1\n"}).passed
        )

    def test_syntax_check_passes_and_fails(self) -> None:
        self.assertTrue(
            check_valid_python_syntax(
                {"ok.py": SOURCE_WITH_DOCSTRING, "README.md": "# Docs"}
            ).passed
        )
        bad = check_valid_python_syntax({"bad.py": SOURCE_SYNTAX_ERROR})
        self.assertFalse(bad.passed)
        self.assertIn("bad.py", bad.evidence)

    def test_docs_match_code_passes_when_readme_and_agents_match(self) -> None:
        result = check_docs_match_code(
            {
                "math_utils.py": SOURCE_DISCOUNT,
                "README.md": README_MATCHING,
                "AGENTS.md": AGENTS_MATCHING,
            }
        )
        self.assertTrue(result.passed)
        self.assertEqual(result.text, EXPECTATION_DOCS_MATCH_CODE)
        self.assertIn("calculate_discount(price, discount_percent)", result.evidence)

    def test_docs_match_code_fails_when_doc_files_missing(self) -> None:
        result = check_docs_match_code(
            {"math_utils.py": SOURCE_DISCOUNT, "README.md": README_MATCHING}
        )
        self.assertFalse(result.passed)
        self.assertIn("AGENTS.md is missing or empty", result.evidence)

    def test_docs_match_code_fails_on_stale_parameter_names(self) -> None:
        result = check_docs_match_code(
            {
                "math_utils.py": SOURCE_DISCOUNT,
                "README.md": README_STALE,
                "AGENTS.md": AGENTS_STALE,
            }
        )
        self.assertFalse(result.passed)
        self.assertIn("README.md", result.evidence)
        self.assertIn("AGENTS.md", result.evidence)
        self.assertIn("price", result.evidence)
        self.assertIn("discount_percent", result.evidence)

    def test_docs_match_code_fails_on_mismatched_signature_even_if_params_mentioned(
        self,
    ) -> None:
        partial_readme = (
            "### `calculate_discount(amount, rate)`\n\n"
            "Uses `price` and `discount_percent`.\n"
        )
        result = check_docs_match_code(
            {
                "math_utils.py": SOURCE_DISCOUNT,
                "README.md": partial_readme,
                "AGENTS.md": AGENTS_MATCHING,
            }
        )
        self.assertFalse(result.passed)
        self.assertIn("lists parameters ('amount', 'rate')", result.evidence)

    def test_docs_match_code_fails_on_unknown_keyword_argument_in_example(self) -> None:
        bad_kwarg_readme = (
            "### `calculate_discount(price, discount_percent)`\n\n"
            "Example: `calculate_discount(amount=100, discount_percent=20)`\n"
        )
        result = check_docs_match_code(
            {
                "math_utils.py": SOURCE_DISCOUNT,
                "README.md": bad_kwarg_readme,
                "AGENTS.md": AGENTS_MATCHING,
            }
        )
        self.assertFalse(result.passed)
        self.assertIn("unknown keyword argument(s): amount", result.evidence)

    def test_unknown_expectation_fails_with_clear_evidence(self) -> None:
        result = grade_expectation(
            "Some subjective expectation",
            {"math_utils.py": SOURCE_WITH_DOCSTRING},
        )
        self.assertFalse(result.passed)
        self.assertIn("No programmatic grader registered", result.evidence)

    def test_build_grading_report_matches_skill_creator_schema(self) -> None:
        report = build_grading_report(
            [
                ExpectationResult("exp 1", True, "ev 1"),
                ExpectationResult("exp 2", False, "ev 2"),
            ]
        )
        self.assertEqual(
            report["summary"],
            {"passed": 1, "failed": 1, "total": 2, "pass_rate": 0.5},
        )
        self.assertEqual(
            report["expectations"],
            [
                {"text": "exp 1", "passed": True, "evidence": "ev 1"},
                {"text": "exp 2", "passed": False, "evidence": "ev 2"},
            ],
        )

    def test_parse_and_select_eval_cases(self) -> None:
        cases = parse_eval_cases(
            {
                "skill_name": "yft-code-megafix",
                "evals": [
                    {
                        "id": 1,
                        "prompt": "Add docstrings",
                        "expected_output": "Docstrings added",
                        "files": ["evals/files/missing-docstring"],
                        "expectations": [EXPECTATION_ALL_FUNCTIONS_HAVE_DOCSTRINGS],
                    }
                ],
            }
        )
        self.assertEqual(len(select_eval_cases(cases, 1)), 1)
        with self.assertRaises(ValueError):
            select_eval_cases(cases, 999)

    def test_format_runner_command_quotes_arguments(self) -> None:
        cmd = format_runner_command(
            "agent --prompt {prompt} --dir {workdir} --skill {skill_dir}",
            prompt="fix 'all' files",
            workdir=Path("/tmp/work dir"),
            skill_root=Path("/tmp/skill"),
        )
        self.assertIn("'/tmp/work dir'", cmd)
        self.assertIn("/tmp/skill", cmd)


class EvalRunnerIntegrationTest(unittest.TestCase):
    """Single end-to-end IO integration test for copying, running, and grading."""

    def test_end_to_end_eval_copy_run_and_grade(self) -> None:
        cases = load_evals(DEFAULT_EVALS_PATH)
        self.assertEqual(len(cases), 1)
        case = cases[0]

        with tempfile.TemporaryDirectory() as out_dir_str:
            out_dir = Path(out_dir_str)

            # 1. Baseline (no command): missing docstring and stale README.md/AGENTS.md.
            baseline = run_eval_case(case, skill_root=SKILL_ROOT, output_dir=out_dir)
            self.assertEqual(baseline.report["summary"]["failed"], 2)
            self.assertFalse(baseline.workdir.exists())

            # 2. Simulated LLM fix: adds docstring and syncs README.md + AGENTS.md
            # inside the temp copy only.
            fix_script = "\n".join(
                [
                    "from pathlib import Path",
                    "p = Path('math_utils.py')",
                    "p.write_text(p.read_text().replace('-> float:\\n', '-> float:\\n    \"\"\"Calculate discounted price.\"\"\"\\n', 1))",
                    "for doc in ('README.md', 'AGENTS.md'):",
                    "    d = Path(doc)",
                    "    d.write_text(d.read_text().replace('amount', 'price').replace('rate', 'discount_percent'))",
                ]
            )
            fix_cmd = f"{shlex.quote(sys.executable)} -c {shlex.quote(fix_script)}"
            fixed = run_eval_case(
                case,
                skill_root=SKILL_ROOT,
                cmd_template=fix_cmd,
                output_dir=out_dir,
            )
            self.assertEqual(fixed.report["summary"]["failed"], 0)
            self.assertEqual(fixed.report["summary"]["pass_rate"], 1.0)

            grading_file = out_dir / f"eval-{case.id}" / GRADING_FILENAME
            self.assertTrue(grading_file.exists())
            saved = json.loads(grading_file.read_text(encoding="utf-8"))
            self.assertEqual(saved["summary"]["pass_rate"], 1.0)

            # 3. Original fixture files must remain untouched.
            fixture_dir = SKILL_ROOT / "evals/files/missing-docstring"
            self.assertNotIn(
                '"""',
                (fixture_dir / "math_utils.py").read_text(encoding="utf-8"),
            )
            self.assertIn(
                "calculate_discount(amount, rate)",
                (fixture_dir / "README.md").read_text(encoding="utf-8"),
            )
            self.assertIn(
                "calculate_discount(amount, rate)",
                (fixture_dir / "AGENTS.md").read_text(encoding="utf-8"),
            )


if __name__ == "__main__":
    unittest.main()
