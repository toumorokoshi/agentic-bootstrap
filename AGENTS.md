# Agent Guidelines

## Skill Evaluations

When creating, updating, or running evaluations for any skill in `.agent/skills/`, follow the walkthrough in [docs/evals.md](docs/evals.md).

Key rules:
- **Always run evals in a temporary directory outside the repository** (e.g., `/tmp` via `mktemp -d` / `tempfile.mkdtemp`) so raw experiment runs and scratch workspaces are never stored in git.
- **Only store the scorecard** (`.agent/skills/<skill-name>/evals/scorecard.md`) inside the skill's `evals/` directory.
- Do not create `*-workspace/` directories inside the repository.
- Skip `without_skill` baseline runs unless explicitly requested.
