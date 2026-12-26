const target = typeof args.target === "string" ? args.target.trim() : "";
if (!target) {
  throw new Error("yft-pr-megafix workflow requires args.target (PR ref or local target description).");
}

const cwd = typeof args.cwd === "string" && args.cwd.trim() ? args.cwd.trim() : undefined;
if (!cwd) {
  throw new Error("yft-pr-megafix workflow requires args.cwd (local working directory).");
}

const logFile = typeof args.logFile === "string" && args.logFile.trim() ? args.logFile.trim() : "";
if (!logFile) {
  throw new Error("yft-pr-megafix workflow requires args.logFile (path to shared findings log file).");
}

const canFix = args.canFix !== false;
const focus = typeof args.focus === "string" && args.focus.trim()
  ? args.focus.trim()
  : "None specified (review the full PR or local change).";
const ghHost = typeof args.ghHost === "string" && args.ghHost.trim() ? args.ghHost.trim() : "";
const repo = typeof args.repo === "string" && args.repo.trim() ? args.repo.trim() : "";
const maxIterations = typeof args.maxIterations === "number" && args.maxIterations > 0
  ? Math.floor(args.maxIterations)
  : 12;
const passTimeoutMs = typeof args.passTimeoutMs === "number" && args.passTimeoutMs > 0
  ? Math.floor(args.passTimeoutMs)
  : 15 * 60 * 1000;

function buildGhHints(ghHostValue, repoValue) {
  const hints = [];
  if (ghHostValue) {
    hints.push("Use GH_HOST=" + ghHostValue + " for gh commands.");
  }
  if (repoValue) {
    hints.push("Target repo: " + repoValue + " (pass -R " + repoValue + " if needed).");
  }
  return hints.length > 0 ? hints.join(" ") : "Use standard `gh pr view` / `gh pr diff` if reviewing a PR.";
}

const ghHints = buildGhHints(ghHost, repo);

const models = [
  { key: "sol", label: "openai-gpt-6.1-sol", model: "locksmith/openai/gpt-6.1-sol:medium" },
  { key: "neon", label: "gemini-4-neon", model: "locksmith/vertex/gemini-4-neon:medium" },
];

function buildPassTask(iteration, spec) {
  const modeInstructions = canFix
    ? [
        "3. Fix any real issues you find directly in `" + cwd + "`.",
        "   - For any disagreement found via `/skill:yft-code-matches-design-intent`, align the code with your intended-change decision (or note if the PR description/comments need updating).",
        "   - Follow the verification/formatter guardrails in `/skill:yft-code-review` (run auto-formatters/fixers before targeted tests; never run full-repo test or typecheck sweeps).",
        "   - If you modified any files, commit your changes locally (do NOT push) with a Conventional Commit message like `fix(megafix): pass " + iteration + " <short summary>` so the next pass starts from a clean working tree.",
        "4. Append a clear entry to `" + logFile + "` for Pass " + iteration + " (" + spec.label + "):",
        "   - If you found and fixed issues: list each issue (`file:line`, severity, root cause, regression risk or disagreement decision, commit SHA, and exact fix applied).",
        "   - If you found NO issues: append `## Pass " + iteration + " (" + spec.label + ")\\nNo issues found.\\n`.",
      ]
    : [
        "3. READ-ONLY MODE on repository code (this is not the user's own code): do NOT edit repository source files, commit, or push.",
        "   - Only append your findings to `" + logFile + "`.",
        "   - Check `" + logFile + "` first and do NOT re-report issues already logged by earlier passes.",
        "4. Append a clear entry to `" + logFile + "` for Pass " + iteration + " (" + spec.label + "):",
        "   - If you found new issues not yet in `" + logFile + "`: list each issue (`file:line`, severity, root cause, regression risk or disagreement decision, and suggested fix).",
        "   - If you found NO new issues: append `## Pass " + iteration + " (" + spec.label + ")\\nNo new issues found.\\n`.",
      ];

  return [
    "You are Pass " + iteration + " (" + spec.label + ") in a sequential megafix review loop.",
    "",
    "Target: " + target,
    "Working directory: " + cwd,
    "Shared findings log file: " + logFile,
    "GH / Repo context: " + ghHints,
    "Focus areas: " + focus,
    "",
    "Steps:",
    "0. Note the current UTC time (`date -u`). You have a 10-minute soft budget: by 8–10 minutes, stop all exploration, commit any completed fixes, write down everything you found to `" + logFile + "`, output `MEGAFIX_RESULT`, and exit immediately.",
    "1. Read `" + logFile + "` first to see all issues found, fixed, and decisions made in previous passes.",
    "2. Read `/home/yusuke.tsutsumi/.agents/skills/yft-code-review/SKILL.md` (`/skill:yft-code-review`) and review the target following its process, guidelines, and guardrails (including `/skill:yft-code-matches-design-intent` at `/home/yusuke.tsutsumi/.agents/skills/yft-code-matches-design-intent/SKILL.md`). Skip the interactive wait-for-user-comment-confirmation step.",
    ...modeInstructions,
    "5. At the very end of your final response, output a single-line JSON verdict in this exact format:",
    "MEGAFIX_RESULT: {\"issuesFound\": true, \"issuesCount\": 1, \"fixedCount\": 1}",
    "   (Use `\"issuesFound\": false, \"issuesCount\": 0, \"fixedCount\": 0` if no issues were found.)",
  ].join("\n");
}

function parseVerdict(output) {
  if (typeof output !== "string" || !output.trim()) {
    return null;
  }
  const matches = output.match(/MEGAFIX_RESULT:\s*(\{[^\n]*\})/gi);
  if (!matches || matches.length === 0) {
    return null;
  }
  const lastMatch = matches[matches.length - 1];
  const jsonPart = lastMatch.replace(/^MEGAFIX_RESULT:\s*/i, "");
  try {
    const parsed = JSON.parse(jsonPart);
    if (typeof parsed.issuesFound === "boolean") {
      return {
        issuesFound: parsed.issuesFound,
        issuesCount: typeof parsed.issuesCount === "number" ? parsed.issuesCount : (parsed.issuesFound ? 1 : 0),
        fixedCount: typeof parsed.fixedCount === "number" ? parsed.fixedCount : 0,
      };
    }
  } catch {
    return null;
  }
  return null;
}

let consecutiveClean = 0;
let iteration = 0;
const history = [];

while (consecutiveClean < 2 && iteration < maxIterations) {
  const spec = models[iteration % models.length];
  iteration += 1;
  const runKey = "pass-" + iteration + "-" + spec.key;

  let res;
  let runError = null;
  try {
    res = await runs.run(runKey, {
      label: "Megafix pass " + iteration + " (" + spec.label + ")",
      agent: "worker",
      model: spec.model,
      cwd,
      timeoutMs: passTimeoutMs,
      task: buildPassTask(iteration, spec),
    });
  } catch (err) {
    runError = err instanceof Error ? err.message : String(err);
  }

  const verdict = !runError && res && res.ok ? parseVerdict(res.output) : null;
  if (runError || !res || !res.ok || !verdict) {
    consecutiveClean = 0;
    history.push({
      iteration,
      key: spec.key,
      label: spec.label,
      model: spec.model,
      ok: false,
      runId: res && res.runId ? res.runId : null,
      issuesFound: null,
      issuesCount: 0,
      fixedCount: 0,
      error: runError || (res && res.ok ? "Missing or unparseable MEGAFIX_RESULT" : ((res && res.error) || "Subagent run failed or timed out")),
    });
    continue;
  }

  if (verdict.issuesFound === false) {
    consecutiveClean += 1;
  } else {
    consecutiveClean = 0;
  }

  history.push({
    iteration,
    key: spec.key,
    label: spec.label,
    model: spec.model,
    ok: true,
    runId: res.runId,
    issuesFound: verdict.issuesFound,
    issuesCount: verdict.issuesCount,
    fixedCount: verdict.fixedCount,
    consecutiveCleanAfter: consecutiveClean,
  });
}

const stopReason = consecutiveClean >= 2 ? "two_consecutive_clean" : "max_iterations_reached";

return {
  target,
  cwd,
  canFix,
  logFile,
  stopReason,
  totalIterations: iteration,
  consecutiveClean,
  history,
};
