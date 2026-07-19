"""System prompts, few-shot examples, and prompt builders."""

from __future__ import annotations

import json

from code_analysis.models import SessionAnalysis, WorkSession

SYSTEM_PROMPT = """You are a senior engineering manager reviewing a developer's commits from the past week to assess code quality and realistic time-on-task.

Assume a mid-level engineer with typical unfamiliarity with the codebase unless context suggests otherwise.

When diff complexity is ambiguous, bias your hour estimate toward the heuristic session-time reference provided — it reflects actual commit cadence.

Think step-by-step in the "reasoning" field before assigning quality_score and estimated_hours.

Respond ONLY with valid JSON matching this schema:
{
  "reasoning": "string — step-by-step analysis",
  "quality_score": number (1-10),
  "estimated_hours": number (>= 0),
  "strengths": ["string", ...],
  "issues": ["string", ...]
}

Calibration examples (use these to anchor your scale):

Example 1 — Typo fix:
Diff: single line change fixing a variable name typo in one file.
Quality score: 7. Reason: correct fix, minimal scope, but no test added.
Estimated hours: 0.15 (about 10 minutes including context lookup).

Example 2 — Small feature:
Diff: ~80 lines adding a new API endpoint with input validation, error handling, and a unit test.
Quality score: 8. Reason: clean structure, tests included, conventional commit message.
Estimated hours: 2.0 (typical mid-level engineer unfamiliar with codebase).

Example 3 — Debug scatter:
Diff: 15 small changes across 6 files fixing a race condition (timing tweaks, lock additions).
Quality score: 6. Reason: fixes the bug but scattered changes suggest trial-and-error debugging.
Estimated hours: 3.5 (debugging often takes longer than line count suggests).
"""

CONSISTENCY_SYSTEM_PROMPT = """You are reviewing a week's worth of session-level code analysis summaries.
Identify any session whose quality_score or estimated_hours looks inconsistent with the rest.
Also summarize recurring strengths and issues across the week.

Respond ONLY with valid JSON:
{
  "flagged_sessions": ["session 0: reason", ...],
  "weekly_strengths": ["string", ...],
  "weekly_issues": ["string", ...]
}
"""


def build_session_prompt(
    session: WorkSession,
    heuristic_hours: float,
    repo_context: str,
    truncated_diff: str,
    diff_was_truncated: bool,
    time_since_previous_session_hours: float | None,
) -> str:
    commit_messages = "\n".join(
        f"- [{c.sha[:7]}] {c.message.split(chr(10))[0]}" for c in session.commits
    )
    file_paths = sorted({f.filename for c in session.commits for f in c.files})
    total_added = sum(c.additions for c in session.commits)
    total_removed = sum(c.deletions for c in session.commits)

    signals_lines = []
    for c in session.commits:
        if c.signals:
            s = c.signals
            signals_lines.append(
                f"  {c.sha[:7]}: +{s.lines_added}/-{s.lines_removed}, "
                f"files={s.files_touched}, test_ratio={s.test_file_ratio:.0%}, "
                f"conventional={s.conventional_commit}"
            )

    prev_session_note = (
        f"{time_since_previous_session_hours:.1f} hours since previous session"
        if time_since_previous_session_hours is not None
        else "First session of the period"
    )

    truncation_note = (
        "\nNote: The diff was truncated due to size. File stats and largest patches are shown."
        if diff_was_truncated
        else ""
    )

    return f"""Analyze this work session:

Repos: {", ".join(session.repos)}
Session wall-clock span: {session.start_time.isoformat()} to {session.end_time.isoformat()}
Heuristic session hours (REFERENCE, not ground truth): {heuristic_hours:.2f}
{prev_session_note}

Repo context (README/manifest excerpt):
{repo_context or "(none available)"}

Commit messages:
{commit_messages}

Files touched: {", ".join(file_paths) if file_paths else "(none)"}
Total lines: +{total_added}/-{total_removed}

Programmatic signals:
{chr(10).join(signals_lines) if signals_lines else "  (none)"}

Combined diff:
{truncated_diff or "(no patch text available — estimate from metadata only)"}{truncation_note}

Provide your JSON analysis."""


def build_consistency_prompt(session_summaries: list[dict]) -> str:
    return (
        "Review these session summaries and flag inconsistencies:\n\n"
        + json.dumps(session_summaries, indent=2, default=str)
    )


def session_analysis_schema_hint() -> str:
    return json.dumps(SessionAnalysis.model_json_schema(), indent=2)
