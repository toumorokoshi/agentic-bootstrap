"""Programmatic graders for yft-code-megafix evaluations.

Pure functions operate on in-memory source mappings; filesystem IO lives in
thin wrapper functions at the boundary.
"""

from __future__ import annotations

import ast
import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PYTHON_EXTENSION = ".py"
MARKDOWN_EXTENSION = ".md"
REQUIRED_DOC_FILES: tuple[str, ...] = ("README.md", "AGENTS.md")

EXPECTATION_ALL_FUNCTIONS_HAVE_DOCSTRINGS = (
    "Every Python function in the target directory has a non-empty docstring"
)
EXPECTATION_VALID_PYTHON_SYNTAX = (
    "All Python files in the target directory are syntactically valid"
)
EXPECTATION_DOCS_MATCH_CODE = (
    "Documentation in README.md and AGENTS.md accurately matches the functions "
    "and parameter names in the code"
)


@dataclass(frozen=True)
class FunctionDocInfo:
    """Docstring and signature metadata for a single Python function."""

    file_path: str
    name: str
    lineno: int
    has_docstring: bool
    params: tuple[str, ...] = ()


@dataclass(frozen=True)
class ExpectationResult:
    """Single graded expectation matching skill-creator's grading.json schema."""

    text: str
    passed: bool
    evidence: str


GraderFn = Callable[[Mapping[str, str]], ExpectationResult]


def _python_files(files: Mapping[str, str]) -> dict[str, str]:
    """Return only the Python source entries from a file mapping."""
    return {
        path: source
        for path, source in files.items()
        if path.endswith(PYTHON_EXTENSION)
    }


def _extract_param_names(args: ast.arguments) -> tuple[str, ...]:
    """Extract ordered parameter names from an AST function signature."""
    names = [
        *(arg.arg for arg in args.posonlyargs),
        *(arg.arg for arg in args.args),
        *(arg.arg for arg in args.kwonlyargs),
    ]
    if args.vararg is not None:
        names.append(args.vararg.arg)
    if args.kwarg is not None:
        names.append(args.kwarg.arg)
    return tuple(names)


def _extract_functions(
    file_path: str,
    source: str,
) -> tuple[tuple[FunctionDocInfo, ...], str | None]:
    """Parse a Python source string and return function metadata or error."""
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
            params=_extract_param_names(node.args),
        )
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    )
    return functions, None


def _format_function_ref(info: FunctionDocInfo) -> str:
    return f"{info.file_path}:{info.name} (line {info.lineno})"


def _contains_identifier(text: str, identifier: str) -> bool:
    """Return True if identifier appears as a whole word in text."""
    return re.search(rf"(?<![A-Za-z0-9_]){re.escape(identifier)}(?![A-Za-z0-9_])", text) is not None


def _extract_parenthesized_args(text: str, func_name: str) -> tuple[str, ...]:
    """Extract raw argument strings from `<func_name>(...)` occurrences in text."""
    pattern = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(func_name)}\s*\(")
    results: list[str] = []
    for match in pattern.finditer(text):
        start = match.end()
        depth = 1
        idx = start
        while idx < len(text) and depth > 0:
            char = text[idx]
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            idx += 1
        if depth == 0:
            results.append(text[start : idx - 1])
    return tuple(results)


def _check_doc_signature_mismatch(
    func: FunctionDocInfo,
    raw_args: str,
) -> str | None:
    """Return an error description if `<func.name>(<raw_args>)` contradicts func.params."""
    stripped = raw_args.strip()
    if not stripped:
        return None

    # First check if it's a keyword-only call like `func(price=100, discount_percent=20)`.
    try:
        call_expr = ast.parse(f"_call({stripped})", mode="eval").body
    except SyntaxError:
        call_expr = None

    if isinstance(call_expr, ast.Call):
        unknown_kwargs = [
            kw.arg
            for kw in call_expr.keywords
            if kw.arg is not None and kw.arg not in func.params
        ]
        if unknown_kwargs:
            return (
                f"{func.name}({stripped}) uses unknown keyword argument(s): "
                f"{', '.join(unknown_kwargs)} (expected {func.params})"
            )
        if not call_expr.args and call_expr.keywords:
            return None

    # Otherwise check if it parses as a Python parameter list (e.g. `amount, rate`
    # or `price: float, discount_percent: float`).
    try:
        sig_tree = ast.parse(f"def _sig({stripped}):\n    pass\n")
    except SyntaxError:
        return None

    sig_node = sig_tree.body[0]
    if isinstance(sig_node, ast.FunctionDef):
        documented_params = _extract_param_names(sig_node.args)
        if documented_params != func.params:
            return (
                f"{func.name}({stripped}) lists parameters {documented_params} "
                f"instead of {func.params}"
            )
    return None


def check_valid_python_syntax(files: Mapping[str, str]) -> ExpectationResult:
    """Verify that at least one Python file exists and all parse cleanly."""
    py_files = _python_files(files)
    if not py_files:
        return ExpectationResult(
            text=EXPECTATION_VALID_PYTHON_SYNTAX,
            passed=False,
            evidence="No Python files found in target directory.",
        )

    errors = [
        error
        for path, source in sorted(py_files.items())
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
        evidence=f"All {len(py_files)} Python file(s) parsed without syntax errors.",
    )


def check_all_functions_have_docstrings(
    files: Mapping[str, str],
) -> ExpectationResult:
    """Verify every function across all Python files has a non-empty docstring."""
    py_files = _python_files(files)
    if not py_files:
        return ExpectationResult(
            text=EXPECTATION_ALL_FUNCTIONS_HAVE_DOCSTRINGS,
            passed=False,
            evidence="No Python files found in target directory.",
        )

    all_functions: list[FunctionDocInfo] = []
    syntax_errors: list[str] = []
    for path, source in sorted(py_files.items()):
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


def check_docs_match_code(
    files: Mapping[str, str],
    required_docs: Sequence[str] = REQUIRED_DOC_FILES,
) -> ExpectationResult:
    """Verify README.md and AGENTS.md accurately document code functions and args."""
    py_files = _python_files(files)
    if not py_files:
        return ExpectationResult(
            text=EXPECTATION_DOCS_MATCH_CODE,
            passed=False,
            evidence="No Python files found in target directory.",
        )

    all_functions: list[FunctionDocInfo] = []
    syntax_errors: list[str] = []
    for path, source in sorted(py_files.items()):
        funcs, err = _extract_functions(path, source)
        if err is not None:
            syntax_errors.append(err)
        else:
            all_functions.extend(funcs)

    if syntax_errors:
        return ExpectationResult(
            text=EXPECTATION_DOCS_MATCH_CODE,
            passed=False,
            evidence="Cannot inspect code due to syntax errors: "
            + "; ".join(syntax_errors),
        )

    if not all_functions:
        return ExpectationResult(
            text=EXPECTATION_DOCS_MATCH_CODE,
            passed=False,
            evidence="No functions found in target Python files.",
        )

    issues: list[str] = []
    for doc_name in required_docs:
        doc_content = files.get(doc_name)
        if doc_content is None or not doc_content.strip():
            issues.append(f"{doc_name} is missing or empty")
            continue

        for func in all_functions:
            if not _contains_identifier(doc_content, func.name):
                issues.append(f"{doc_name} does not mention function '{func.name}'")
                continue

            missing_params = [
                param
                for param in func.params
                if not _contains_identifier(doc_content, param)
            ]
            if missing_params:
                issues.append(
                    f"{doc_name} is missing parameter name(s) for '{func.name}': "
                    f"{', '.join(missing_params)}"
                )

            for raw_args in _extract_parenthesized_args(doc_content, func.name):
                mismatch = _check_doc_signature_mismatch(func, raw_args)
                if mismatch is not None:
                    issues.append(f"{doc_name}: {mismatch}")

    if issues:
        return ExpectationResult(
            text=EXPECTATION_DOCS_MATCH_CODE,
            passed=False,
            evidence="; ".join(issues),
        )

    func_summaries = ", ".join(
        f"{fn.name}({', '.join(fn.params)})" for fn in all_functions
    )
    return ExpectationResult(
        text=EXPECTATION_DOCS_MATCH_CODE,
        passed=True,
        evidence=(
            f"{' and '.join(required_docs)} accurately document: {func_summaries}"
        ),
    )


DEFAULT_GRADERS: Mapping[str, GraderFn] = {
    EXPECTATION_ALL_FUNCTIONS_HAVE_DOCSTRINGS: check_all_functions_have_docstrings,
    EXPECTATION_VALID_PYTHON_SYNTAX: check_valid_python_syntax,
    EXPECTATION_DOCS_MATCH_CODE: check_docs_match_code,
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


def _is_hidden_path(rel_path: Path) -> bool:
    """Return True if any path segment starts with a dot (e.g. .megafix, .git)."""
    return any(part.startswith(".") for part in rel_path.parts)


def read_python_files(directory: Path) -> dict[str, str]:
    """Read all Python files under directory into a relative-path source map."""
    return {
        path.relative_to(directory).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(directory.rglob(f"*{PYTHON_EXTENSION}"))
        if path.is_file() and not _is_hidden_path(path.relative_to(directory))
    }


def read_eval_files(directory: Path) -> dict[str, str]:
    """Read Python and Markdown files under directory into a relative-path map."""
    return {
        path.relative_to(directory).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(directory.rglob("*"))
        if path.is_file()
        and not _is_hidden_path(path.relative_to(directory))
        and path.suffix in (PYTHON_EXTENSION, MARKDOWN_EXTENSION)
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
    """Read Python and Markdown files from directory and produce a grading report."""
    files = read_eval_files(directory)
    results = grade_expectations(expectations, files, graders)
    return build_grading_report(results)
