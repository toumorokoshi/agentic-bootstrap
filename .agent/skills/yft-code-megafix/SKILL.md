---
name: yft-pr-megafix
description: Cycle through multiple Gemini model agents (Gemini Helium, Gemini Neon) to review a PR or local code, fix any issues if it is the user's own code, log findings to a shared file, and stop once two agents in a row find no issues. Use whenever the user invokes /yft-pr-megafix or asks for a multi-agent megafix review-and-fix loop.
---

# yft-pr-megafix

Orchestrate a sequential multi-model review-and-fix loop over a PR or local code until **two consecutive agents find no issues**, logging all findings and fixes to a shared file and reporting everything at the end.

## Architecture

Cycles sequentially through `worker` sub-agents using medium thinking effort:
1. `Gemini Helium (Medium)`
2. `Gemini Neon (Medium)`

On each pass, the sub-agent:
1. Reads the shared findings log file to see what prior passes already found, fixed, and decided.
2. Reads and follows `/skill:yft-code-review` (which also invokes `/skill:yft-code-matches-design-intent` and defines the review criteria and search/test guardrails) to review the target:
   - **PR target**: review the PR diff (changed files/hunks and relevant surrounding context).
   - **Directory target**: review all code files in the directory directly (not limited to a git diff, and without requiring a git repository).
3. If `canFix` is true (the user's own code), fixes any issues found, runs **targeted** tests (after running auto-formatters/fixers per `/skill:yft-code-review`), and **commits** its fixes locally (without pushing) when inside a git repository so the next pass sees a clean tree.
4. Appends all issues found (and fixes applied, or "No issues found") to the shared findings log file.
5. Emits a structured `MEGAFIX_RESULT` verdict.

Each pass has a 10-minute soft time budget (and a 15-minute hard `passTimeoutMs` cap, overridable via `args.passTimeoutMs`): the pass prompt instructs the agent to wrap up at 10 minutes, commit completed fixes, write down what it found to `logFile`, emit `MEGAFIX_RESULT`, and exit. If a pass times out or errors anyway, the workflow catches the error, resets the consecutive-clean streak, records the failure, and moves on to the next model instead of aborting.

The loop stops when **two consecutive passes report no issues found** (or when `maxIterations` is reached as a safety cap).

## Inputs

Extract from the user's request:
- `target` (required): PR URL, `owner/repo#123`, PR number, a directory path (to review all code in that directory), or `"local"` (or a description of local branch/uncommitted changes) if reviewing local code.
- `cwd` (required when fixing code): Local checkout directory. Defaults to the current working directory.
- `ghHost` (optional): GitHub host if using GitHub Enterprise (e.g., `github.example.com`).
- `repo` (optional): `owner/repo` if known.
- `focus` (optional): Specific files, functions, or concerns noted by the user.
- `logFile` (optional): Path to the shared findings file. Defaults to `<cwd>/.megafix/findings-<timestamp>.md`.
- `canFix` (optional boolean): Override whether agents may edit files. Determined automatically if omitted.
- `maxIterations` (optional number): Maximum loop passes before stopping (default `12`).

## Process

1. **Resolve target, review scope, and ownership (`canFix`)**:
   - **If `target` is a PR**:
     - Review scope: **the PR diff**.
     - Run `gh pr view <target> --json url,title,author,headRefName,baseRefName` (with `GH_HOST` if enterprise) and `gh api user --jq .login`.
     - If `author.login === currentUser`: set `canFix = true`. Ensure `cwd` is checked out to `headRefName` (if not, switch or mount a `cfs` workspace / git worktree at `headRefName` before launching).
     - If `author.login !== currentUser`: set `canFix = false` (not the user's own code; agents will review and log findings without modifying source files).
   - **If `target` is a directory**:
     - Review scope: **all code files in that directory** (no git diff or git repository required).
     - Set `canFix = true` (unless the user explicitly asked for read-only) and default `cwd` to that directory.
   - **If `target` is local branch / uncommitted changes**:
     - Review scope: the local git diff.
     - Set `canFix = true` (unless the user explicitly asked for read-only).

2. **Initialize the shared log file**:
   - Unless `logFile` was explicitly provided, create `<cwd>/.megafix/.gitignore` containing `*` (if not already present) and create `<cwd>/.megafix/findings-<YYYYMMDD-HHMMSS>.md` with a header noting the target, timestamp, and `canFix` mode.

3. **Run the sequential megafix loop via `invoke_subagent`**:
   - Alternate sequentially between `Gemini Helium (Medium)` and `Gemini Neon (Medium)` using `invoke_subagent` (one pass at a time, waiting for each subagent to complete before starting the next; do not `sleep` or poll).
   - Each pass prompt must include:
     - `target`, review scope (`PR diff`, `all code in directory`, or `local git diff`), `cwd`, `logFile`, `canFix`, and any `focus` / `ghHost` / `repo`.
     - Instructions to read `logFile`, follow `/skill:yft-code-review`, apply fixes and run targeted tests if `canFix` is true (committing locally only when inside a git repository), append findings/fixes to `logFile`, and return a structured `MEGAFIX_RESULT` (`issuesFound: true|false`, `fixedCount`).
     - A 10-minute soft time budget to wrap up, record findings to `logFile`, and exit.
   - Track consecutive clean passes (`issuesFound: false`). Reset the streak to `0` whenever a pass finds issues or errors/times out.
   - Stop once **two consecutive passes report no issues found** or when `maxIterations` is reached.

4. **Report all findings**:
   - When the workflow finishes, read `logFile` in full.
   - Present a clear summary to the user including:
     - **Stop condition**: whether it stopped after 2 consecutive clean passes (naming the two models) or hit `maxIterations`.
     - **Pass-by-pass summary**: each iteration's model, issues found, and fixes applied.
     - **All findings & fixes**: full list of issues, regression flags, description/comment/implementation disagreement decisions, and changes made (from `logFile`).
     - **Errors / next steps**: any failed pass or remaining verification needed (e.g., running full tests or committing/pushing changes).
