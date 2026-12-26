#!/usr/bin/env python3
"""Evaluation runner for the yft-code-megafix skill.

Loads evals/evals.json, copies each eval's input directory to a temporary
working directory, executes the configured runner command (if provided),
grades the resulting files against the eval's expectations, and writes a
skill-creator compatible grading.json report.
"""

from __future__ import annotations

import argparse
import json
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from graders import grade_directory, write_grading_report

EVALS_DIR = Path(__file__).resolve().parent
SKILL_ROOT = EVALS_DIR.parent
DEFAULT_EVALS_PATH = EVALS_DIR / "evals.json"
GRADING_FILENAME = "grading.json"
TEMP_DIR_PREFIX = "yft-code-megafix-eval-"


@dataclass(frozen=True)
class EvalCase:
    """Single eval case parsed from evals.json."""

    id: int
    prompt: str
    expected_output: str
    files: tuple[str, ...]
    expectations: tuple[str, ...]


@dataclass(frozen=True)
class EvalRunResult:
    """Result of executing and grading a single eval case."""

    eval_id: int
    workdir: Path
    returncode: int | None
    report: Mapping[str, Any]


def parse_eval_cases(evals_data: Mapping[str, Any]) -> tuple[EvalCase, ...]:
    """Parse eval case records from a loaded evals.json dictionary."""
    raw_evals = evals_data.get("evals", [])
    return tuple(
        EvalCase(
            id=int(entry["id"]),
            prompt=str(entry["prompt"]),
            expected_output=str(entry.get("expected_output", "")),
            files=tuple(entry.get("files", ())),
            expectations=tuple(entry.get("expectations", ())),
        )
        for entry in raw_evals
    )


def select_eval_cases(
    cases: Sequence[EvalCase],
    eval_id: int | None,
) -> tuple[EvalCase, ...]:
    """Filter eval cases by optional eval_id."""
    if eval_id is None:
        return tuple(cases)
    selected = tuple(case for case in cases if case.id == eval_id)
    if not selected:
        raise ValueError(f"No eval found with id={eval_id}")
    return selected


def format_runner_command(
    cmd_template: str,
    prompt: str,
    workdir: Path,
    skill_root: Path,
) -> str:
    """Substitute shell-quoted placeholders in a runner command template."""
    return cmd_template.format(
        prompt=shlex.quote(prompt),
        workdir=shlex.quote(str(workdir)),
        skill_dir=shlex.quote(str(skill_root)),
    )


def load_evals(evals_path: Path = DEFAULT_EVALS_PATH) -> tuple[EvalCase, ...]:
    """Load and parse eval cases from an evals.json file."""
    raw = json.loads(evals_path.read_text(encoding="utf-8"))
    return parse_eval_cases(raw)


def copy_eval_inputs(
    skill_root: Path,
    input_paths: Sequence[str],
    dest_dir: Path,
) -> None:
    """Copy eval input files or directories into dest_dir."""
    for rel_path in input_paths:
        src = skill_root / rel_path
        if not src.exists():
            raise FileNotFoundError(f"Eval input path does not exist: {src}")
        if src.is_dir():
            shutil.copytree(src, dest_dir, dirs_exist_ok=True)
        else:
            shutil.copy2(src, dest_dir / src.name)


def run_eval_case(
    case: EvalCase,
    skill_root: Path = SKILL_ROOT,
    cmd_template: str | None = None,
    output_dir: Path | None = None,
    keep_temp: bool = False,
) -> EvalRunResult:
    """Copy eval inputs to a temp dir, optionally run cmd, and grade outputs."""
    temp_dir = Path(tempfile.mkdtemp(prefix=f"{TEMP_DIR_PREFIX}{case.id}-"))
    try:
        copy_eval_inputs(skill_root, case.files, temp_dir)

        returncode: int | None = None
        if cmd_template is not None:
            command = format_runner_command(
                cmd_template=cmd_template,
                prompt=case.prompt,
                workdir=temp_dir,
                skill_root=skill_root,
            )
            completed = subprocess.run(
                command,
                shell=True,
                cwd=temp_dir,
                check=False,
            )
            returncode = completed.returncode

        report = grade_directory(temp_dir, case.expectations)

        if output_dir is not None:
            eval_out = output_dir / f"eval-{case.id}"
            write_grading_report(report, eval_out / GRADING_FILENAME)

        return EvalRunResult(
            eval_id=case.id,
            workdir=temp_dir,
            returncode=returncode,
            report=report,
        )
    finally:
        if not keep_temp:
            shutil.rmtree(temp_dir, ignore_errors=True)


def format_run_summary(result: EvalRunResult) -> str:
    """Render a human-readable summary for an eval run result."""
    summary = result.report["summary"]
    lines = [
        f"Eval {result.eval_id}: "
        f"{summary['passed']}/{summary['total']} passed "
        f"(pass_rate={summary['pass_rate']:.2%})",
    ]
    for exp in result.report["expectations"]:
        status = "PASS" if exp["passed"] else "FAIL"
        lines.append(f"  [{status}] {exp['text']}")
        lines.append(f"         {exp['evidence']}")
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run and grade yft-code-megafix skill evaluations.",
    )
    parser.add_argument(
        "--evals-file",
        type=Path,
        default=DEFAULT_EVALS_PATH,
        help="Path to evals.json (default: %(default)s)",
    )
    parser.add_argument(
        "--eval-id",
        type=int,
        default=None,
        help="Run only the eval with this integer ID.",
    )
    parser.add_argument(
        "--cmd",
        type=str,
        default=None,
        help=(
            "Shell command template to execute in the temp working directory. "
            "Supports {prompt}, {workdir}, and {skill_dir} placeholders. "
            "If omitted, grades the unmodified input copy (useful as a baseline)."
        ),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Directory where per-eval grading.json files will be written.",
    )
    parser.add_argument(
        "--keep-temp",
        action="store_true",
        help="Preserve the temporary working directory after grading.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    cases = select_eval_cases(load_evals(args.evals_file), args.eval_id)

    all_passed = True
    for case in cases:
        result = run_eval_case(
            case=case,
            skill_root=args.evals_file.resolve().parent.parent,
            cmd_template=args.cmd,
            output_dir=args.output_dir,
            keep_temp=args.keep_temp,
        )
        print(format_run_summary(result))
        if args.keep_temp:
            print(f"  Temp dir preserved at: {result.workdir}")
        if result.report["summary"]["failed"] > 0:
            all_passed = False

    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
