"""Programmatic graders for yft-code-megafix evaluations.

Pure functions operate on in-memory source mappings; filesystem IO lives in
thin wrapper functions at the boundary.
"""

from __future__ import annotations

import ast
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PYTHON_EXTENSION = ".py"

EXPECTATION_ALL_FUNCTIONS_HAVE_DOCSTRINGS = (
    "Every Python function in the target directory has a non-empty docstring"
)
EXPECTATION_VALID_PYTHON_SYNTAX = (
    "All Python files in the target directory are syntactically valid"
)


@dataclass(frozen=True)
class FunctionDocInfo:
    """Docstring presence metadata for a single Python function."""

    file_path: str
    name: str
    lineno: int
    has_docstring: bool


@dataclass(frozen=True)
class ExpectationResult:
    """Single graded expectation matching skill-creator's grading.json schema."""

    text: str
    passed: bool
    evidence: str


GraderFn = Callable[[Mapping[str, str]], ExpectationResult]


def _extract_functions(
    file_path: str,
    source: str,
) -> tuple[tuple[FunctionDocInfo, ...], str | None]:
    """Parse a Python source string and return function docstring info or error."""
    try:
        tree = ast.parse(source, filename=file_path)
    except SyntaxError as exc:
        return (), f"{file_path}:{exc.lineno}: {exc.msg}"

    functions = tuple(
        FunctionDocInfo(
            file_path=file_path,
            name=node.name,
            lineno=node.lineno,
            has_docstring=bool((ast.get_docstring(node) or "").strip()),
        )
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    )
    return functions, None


def _format_function_ref(info: FunctionDocInfo) -> str:
    return f"{info.file_path}:{info.name} (line {info.lineno})"


def check_valid_python_syntax(files: Mapping[str, str]) -> ExpectationResult:
    """Verify that at least one Python file exists and all parse cleanly."""
    if not files:
        return ExpectationResult(
            text=EXPECTATION_VALID_PYTHON_SYNTAX,
            passed=False,
            evidence="No Python files found in target directory.",
        )

    errors = [
        error
        for path, source in sorted(files.items())
        if (error := _extract_functions(path, source)[1]) is not None
    ]
    if errors:
        return ExpectationResult(
            text=EXPECTATION_VALID_PYTHON_SYNTAX,
            passed=False,
            evidence="Syntax errors found: " + "; ".join(errors),
        )

    return ExpectationResult(
        text=EXPECTATION_VALID_PYTHON_SYNTAX,
        passed=True,
        evidence=f"All {len(files)} Python file(s) parsed without syntax errors.",
    )


def check_all_functions_have_docstrings(
    files: Mapping[str, str],
) -> ExpectationResult:
    """Verify every function across all Python files has a non-empty docstring."""
    if not files:
        return ExpectationResult(
            text=EXPECTATION_ALL_FUNCTIONS_HAVE_DOCSTRINGS,
            passed=False,
            evidence="No Python files found in target directory.",
        )

    all_functions: list[FunctionDocInfo] = []
    syntax_errors: list[str] = []
    for path, source in sorted(files.items()):
        funcs, err = _extract_functions(path, source)
        if err is not None:
            syntax_errors.append(err)
        else:
            all_functions.extend(funcs)

    if syntax_errors:
        return ExpectationResult(
            text=EXPECTATION_ALL_FUNCTIONS_HAVE_DOCSTRINGS,
            passed=False,
            evidence="Cannot inspect functions due to syntax errors: "
            + "; ".join(syntax_errors),
        )

    if not all_functions:
        return ExpectationResult(
            text=EXPECTATION_ALL_FUNCTIONS_HAVE_DOCSTRINGS,
            passed=False,
            evidence="No functions found in target Python files.",
        )

    missing = [fn for fn in all_functions if not fn.has_docstring]
    if missing:
        missing_refs = ", ".join(_format_function_ref(fn) for fn in missing)
        return ExpectationResult(
            text=EXPECTATION_ALL_FUNCTIONS_HAVE_DOCSTRINGS,
            passed=False,
            evidence=(
                f"{len(missing)} of {len(all_functions)} function(s) missing "
                f"docstrings: {missing_refs}"
            ),
        )

    checked_refs = ", ".join(_format_function_ref(fn) for fn in all_functions)
    return ExpectationResult(
        text=EXPECTATION_ALL_FUNCTIONS_HAVE_DOCSTRINGS,
        passed=True,
        evidence=(
            f"All {len(all_functions)} function(s) have non-empty docstrings: "
            f"{checked_refs}"
        ),
    )


DEFAULT_GRADERS: Mapping[str, GraderFn] = {
    EXPECTATION_ALL_FUNCTIONS_HAVE_DOCSTRINGS: check_all_functions_have_docstrings,
    EXPECTATION_VALID_PYTHON_SYNTAX: check_valid_python_syntax,
}


def grade_expectation(
    expectation: str,
    files: Mapping[str, str],
    graders: Mapping[str, GraderFn] = DEFAULT_GRADERS,
) -> ExpectationResult:
    """Grade a single expectation string against an in-memory file mapping."""
    grader = graders.get(expectation)
    if grader is None:
        return ExpectationResult(
            text=expectation,
            passed=False,
            evidence=(
                "No programmatic grader registered for this expectation; "
                "requires manual or LLM grading."
            ),
        )
    return grader(files)


def grade_expectations(
    expectations: Sequence[str],
    files: Mapping[str, str],
    graders: Mapping[str, GraderFn] = DEFAULT_GRADERS,
) -> tuple[ExpectationResult, ...]:
    """Grade a sequence of expectations against an in-memory file mapping."""
    return tuple(grade_expectation(exp, files, graders) for exp in expectations)


def build_grading_report(
    results: Sequence[ExpectationResult],
) -> dict[str, Any]:
    """Build a skill-creator compatible grading.json dictionary."""
    total = len(results)
    passed = sum(1 for item in results if item.passed)
    failed = total - passed
    pass_rate = round(passed / total, 4) if total > 0 else 0.0

    return {
        "expectations": [
            {
                "text": item.text,
                "passed": item.passed,
                "evidence": item.evidence,
            }
            for item in results
        ],
        "summary": {
            "passed": passed,
            "failed": failed,
            "total": total,
            "pass_rate": pass_rate,
        },
    }


def read_python_files(directory: Path) -> dict[str, str]:
    """Read all Python files under directory into a relative-path source map."""
    return {
        path.relative_to(directory).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(directory.rglob(f"*{PYTHON_EXTENSION}"))
        if path.is_file()
    }


def write_grading_report(
    report: Mapping[str, Any],
    output_path: Path,
) -> None:
    """Write a grading report dictionary to disk as formatted JSON."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, indent=2) + "\n",
        encoding="utf-8",
    )


def grade_directory(
    directory: Path,
    expectations: Sequence[str],
    graders: Mapping[str, GraderFn] = DEFAULT_GRADERS,
) -> dict[str, Any]:
    """Read Python files from directory and produce a grading report."""
    files = read_python_files(directory)
    results = grade_expectations(expectations, files, graders)
    return build_grading_report(results)
