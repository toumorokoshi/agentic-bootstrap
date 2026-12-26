# Skill Evaluation Walkthrough

This guide describes how to author, run, and grade evaluations for any skill in this repository (`.agent/skills/<skill-name>/`).

## Directory Structure

Each skill's evaluations live inside its own `evals/` directory:

```text
.agent/skills/<skill-name>/
├── SKILL.md
└── evals/
    ├── evals.json          # Eval cases in /skill-creator schema
    ├── files/              # Input fixtures copied into a tmpdir before each run
    │   └── <case-name>/
    ├── graders.py          # Optional programmatic graders
    ├── run_evals.py        # Optional CLI runner
    └── scorecard.md        # Committed summary of the latest eval results
```

## `evals.json` Schema

Follow the `/skill-creator` `evals.json` schema:

```json
{
  "skill_name": "<skill-name>",
  "evals": [
    {
      "id": 1,
      "prompt": "Task prompt to execute with the skill",
      "expected_output": "Human-readable description of expected outcome",
      "files": [
        "evals/files/<case-name>"
      ],
      "expectations": [
        "Objectively verifiable assertion 1",
        "Objectively verifiable assertion 2"
      ]
    }
  ]
}
```

- `files`: Paths relative to `.agent/skills/<skill-name>/`. Directories are copied recursively into the run's temporary directory; individual files are copied directly.
- `expectations`: Clear, verifiable pass/fail criteria used to grade the run.

## Isolation Rule: Always Use a Temporary Directory Outside the Repo

All eval executions **must** run in a temporary directory outside this git repository (for example, created with `mktemp -d` or Python's `tempfile.mkdtemp` under `/tmp`).

- **Do not** create `<skill-name>-workspace/` directories inside the repository.
- **Do not** commit raw experiment workspaces, modified fixture copies, transcripts, or scratch artifacts to git.
- **Only** write the resulting **scorecard** (`.agent/skills/<skill-name>/evals/scorecard.md`) into the skill's `evals/` directory.

## Running Evaluations

1. **Read `evals/evals.json`** for the target skill.
2. **Create a temporary directory outside the repo** for each eval case:
   ```bash
   TMPDIR_RUN=$(mktemp -d -t "<skill-name>-eval-<id>-XXXXXX")
   ```
3. **Copy input fixtures** listed in `evals[].files` into `$TMPDIR_RUN` so the fixtures in `evals/files/` are never modified in place.
4. **Execute the skill** against `$TMPDIR_RUN` using the eval's `prompt` (e.g., via `invoke_subagent` or the skill's `run_evals.py` script).
   - Skip `without_skill` baseline runs unless explicitly requested.
5. **Grade the results** in `$TMPDIR_RUN` against every entry in `evals[].expectations`:
   - Prefer programmatic graders (e.g., `evals/graders.py`) whenever expectations can be checked deterministically.
   - Use `/skill-creator`'s `grading.json` structure (`expectations[].{text, passed, evidence}` and `summary.{passed, failed, total, pass_rate}`) if writing intermediate grading files inside `$TMPDIR_RUN`.
6. **Update the scorecard** at `.agent/skills/<skill-name>/evals/scorecard.md`.
7. **Clean up** `$TMPDIR_RUN` after grading completes.

## Scorecard Format

Save only the concise scorecard to `.agent/skills/<skill-name>/evals/scorecard.md`:

```markdown
# <skill-name> Eval Scorecard

- **Last Run:** YYYY-MM-DD
- **Overall Pass Rate:** X/Y (Z%)

| Eval ID | Name | Pass Rate | Status | Notes |
| --- | --- | --- | --- | --- |
| 1 | `case-name` | 2/2 (100%) | PASS | Brief summary of outcome |

## Expectation Details

### Eval 1: `case-name`
- [x] Expectation 1 — evidence
- [x] Expectation 2 — evidence
```
