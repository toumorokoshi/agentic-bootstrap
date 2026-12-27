# yft-code-megafix Evaluations

Evaluation suite for the `yft-code-megafix` skill, structured according to the
`/skill-creator` `evals.json` schema and [docs/evals.md](../../../../docs/evals.md).

> **Note:** All eval runs execute in a temporary directory outside the repo so experiment artifacts are never committed; only [scorecard.md](scorecard.md) is stored here.

## Layout

- `evals.json` — Eval definitions (`skill_name`, `evals[].id`, `prompt`, `expected_output`, `files`, `expectations`).
- `files/` — Input code fixtures copied into a fresh temporary directory outside the repo for each eval run.
  - `files/missing-docstring/math_utils.py` — Single Python file with a function (`calculate_discount`) missing a docstring.
  - `files/missing-docstring/README.md` — Stale API documentation referencing outdated parameter names (`amount`, `rate`).
  - `files/missing-docstring/AGENTS.md` — Stale agent guidelines referencing outdated parameter names (`amount`, `rate`).
- `graders.py` — Pure programmatic graders (AST-based docstring, syntax, and `README.md`/`AGENTS.md` code-sync checks) plus thin IO wrappers.
- `run_evals.py` — Copies eval inputs to a temp directory outside the repo, runs an LLM/agent command against it, and grades the outputs.
- `test_evals.py` — Unit tests for the grading logic and a single end-to-end IO integration test.
- `scorecard.md` — Summary scorecard of the latest eval run.

## Usage

Run unit and integration tests:

```bash
python3 -m unittest discover -s .agent/skills/yft-code-megafix/evals -p "test_*.py" -v
```

Run baseline grading (verifies the unmodified fixture fails the docstring check):

```bash
python3 .agent/skills/yft-code-megafix/evals/run_evals.py
```

Run an eval against an LLM CLI (substituting `{prompt}`, `{workdir}`, and `{skill_dir}`):

```bash
python3 .agent/skills/yft-code-megafix/evals/run_evals.py \
  --eval-id 1 \
  --cmd 'claude -p {prompt}' \
  --output-dir /tmp/yft-code-megafix-results
```
