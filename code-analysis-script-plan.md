# Code Analysis Script — Plan.md

## 1. Goal

A Python script that:
1. Pulls a user's commits from GitHub over the past 7 days.
2. Analyzes, per commit and in aggregate:
   - **Code quality** (readability, structure, risk, test coverage signals, etc.)
   - **Estimated hours spent writing the code**
3. Uses Claude Haiku 4.5 with a carefully tuned prompt to make both estimates as accurate as possible.

---

## 2. Environment

- Python, using the existing venv:
  ```bash
  source ~/.pyenv/versions/fhadli/bin/activate
  ```
- LLM: Claude Haiku 4.5 (`claude-haiku-4-5-20251001`) via `anthropic` Python SDK.
- GitHub access: GitHub REST API (`PyGithub` or raw `requests` + a personal access token) — read-only scope (`repo` for private repos, or none needed for public).

---

## 3. Dependencies

```
anthropic
PyGithub          # or requests, if we want to stay lightweight
python-dotenv      # load GITHUB_TOKEN / ANTHROPIC_API_KEY from .env
gitpython          # optional, if analyzing a local clone instead of API-only
rich               # nice terminal output
pydantic           # structured output validation for LLM responses
```

`.env`:
```
GITHUB_TOKEN=...
ANTHROPIC_API_KEY=...
GITHUB_USERNAME=...
GITHUB_REPOS=owner/repo1,owner/repo2   # or "auto" to discover all repos user pushed to
```

---

## 4. Data Pull Strategy

1. **Discover repos**: use GitHub's Events API (`/users/{user}/events`) or Search API (`search/commits?q=author:{user}+committer-date:>{date}`) to find all commits by the user across repos in the last 7 days — avoids having to hardcode repo names.
2. **Fetch commit details** for each commit SHA found:
   - `GET /repos/{owner}/{repo}/commits/{sha}` → gives full diff stats, files changed, patch text, timestamps, parent commit.
3. **Group commits**:
   - By repo
   - By day (for the "hours worked" heuristic — see §6)
4. **Pull diffs**: for each commit, retrieve the actual patch/diff text (`files[].patch` field from the commit API response). Truncate/summarize very large diffs before sending to the LLM (see §7).

---

## 5. What Gets Measured

### A. Code Quality (per commit, then aggregated)
Signals to compute programmatically (cheap, no LLM needed) *before* invoking the LLM:
- Lines added/removed, files touched
- Ratio of test files touched vs. non-test files
- Commit message quality (length, conventional-commit format adherence)
- Churn (files edited multiple times in the week — possible sign of rework)

Signals from the LLM (on the actual diff):
- Readability / naming / structure
- Whether error handling is present where needed
- Whether the change looks tested
- Whether the diff looks like a clean, atomic change vs. a sprawling mixed-concern commit
- A 1–10 quality score with justification

### B. Hours Estimation
This is the harder, more speculative part. Two complementary approaches, combined:

**Heuristic layer (deterministic, not LLM):**
- Cluster commits by timestamp gaps: consecutive commits within N minutes = same working session.
- Sum session durations across the week using timestamp deltas between first and last commit in each session, with a floor (e.g., min 15 min per session) and a cap (e.g., max 4 hours per session, since long gaps likely mean the person stepped away).
- This gives a **lower-bound, evidence-based hours estimate** from commit cadence alone.

**LLM layer (diff-complexity based):**
- For each commit (or session-grouped diff), ask Claude to estimate how long a competent engineer would take to write *this specific diff*, given:
  - Diff size and complexity
  - Whether it's boilerplate/generated vs. novel logic
  - Whether it involves debugging-shaped changes (small fixes scattered across files often = longer debugging time than raw line count suggests)
- Combine: use the heuristic session-time as a sanity-check ceiling/floor against the LLM's per-commit estimate; flag large discrepancies rather than silently picking one.

Final weekly report shows **both** numbers (session-based and diff-complexity-based) plus a reconciled estimate, so the user can see the reasoning rather than trusting a black box.

---

## 6. Prompt Design (accuracy-focused)

Key techniques to tighten accuracy, per Anthropic's prompting guidance:

1. **Structured output**: force Claude to respond in a strict JSON schema (via Pydantic model + explicit schema in the prompt) so scores are parseable and consistent across commits — no free-text drift.
2. **Few-shot anchoring**: include 2–3 example diffs in the system prompt with hand-labeled "gold" quality scores and hour estimates, so Claude calibrates against a fixed reference rather than an arbitrary internal scale.
3. **Chain-of-thought before the score**: ask Claude to reason step-by-step about complexity, then output the final JSON — reasoning field included in the output for auditability, separate from the numeric fields the script parses.
4. **Give it real signal, not just the diff**: pass in commit message, file paths, lines changed, time since previous commit, and repo language/framework context (from a lightweight repo README/package manifest peek) — this context measurably improves both quality and time estimates versus diff-only.
5. **Batch by session, not just by commit**: for time estimation specifically, send the *whole session's* combined diff in one call rather than commit-by-commit, since splitting artificially fragments related work and biases hours downward.
6. **Explicit calibration instructions**: tell the model to assume a mid-level engineer, typical unfamiliarity with the codebase unless context suggests otherwise, and to bias toward the heuristic session-time when diff complexity is ambiguous.
7. **Consistency check pass**: after generating all commit/session scores, do one final LLM call showing the whole week's aggregated data and ask it to flag any individual estimate that looks inconsistent with the rest — cheap self-review step.

Example system prompt skeleton:
```
You are a senior engineering manager reviewing a developer's commits from the
past week to assess code quality and realistic time-on-task. You have seen the
following calibration examples: [few-shot examples with scores]...

For each session you receive:
- Repo name, language/framework
- Commit messages in the session
- Full diff
- Session wall-clock duration (heuristic estimate) as a REFERENCE, not ground truth
- Time since the previous commit/session

Respond only with JSON matching this schema: {...}
Think step by step in a "reasoning" field before assigning "quality_score" and
"estimated_hours".
```

---

## 7. Handling Large Diffs

- Set a diff-size threshold (e.g., 400 lines); above that, don't send the raw patch — send a summary: file list, +/- counts per file, and only the largest 1–2 file diffs in full.
- Never truncate mid-hunk; truncate at file boundaries so the model isn't shown broken diff syntax.

---

## 8. Script Structure

```
code_analysis/
  __init__.py
  config.py            # loads .env, defines constants (session gap threshold, etc.)
  github_client.py      # fetch commits/diffs from GitHub API
  sessionizer.py         # groups commits into work sessions, computes heuristic hours
  models.py               # Pydantic schemas: CommitAnalysis, SessionAnalysis, WeeklyReport
  prompts.py               # system prompt + few-shot examples, prompt builders
  llm_client.py             # Anthropic client wrapper, structured-output parsing, retries
  analyzer.py                # orchestrates: pull -> sessionize -> LLM analyze -> reconcile
  report.py                   # renders terminal report (rich) + optional markdown/JSON export
  main.py                      # CLI entrypoint

tests/
  test_sessionizer.py
  test_github_client.py (mocked)
  test_prompts.py

.env.example
requirements.txt
README.md
```

CLI usage:
```bash
source ~/.pyenv/versions/fhadli/bin/activate
python -m code_analysis.main --user fhadli --days 7 --export report.md
```

---

## 9. Output Format

Terminal (via `rich`) + optional exported Markdown/JSON report containing:
- Per-day summary table: commits, sessions, heuristic hours, LLM hours, quality avg
- Per-session detail: repo, files touched, reasoning snippet, quality score, hour estimate
- Weekly totals: total estimated hours (reconciled), average quality score, flagged inconsistencies
- Top strengths / recurring issues, aggregated across the week by the consistency-check pass

---

## 10. Milestones

1. **GitHub pull** — auth, discover commits across repos for the user in the last 7 days, fetch full commit/diff data. Verify against a real account.
2. **Sessionizer** — group commits into sessions, compute heuristic hours; unit test edge cases (single commit, huge gaps, midnight-crossing sessions).
3. **LLM analysis pipeline** — prompt + schema + few-shot calibration examples, structured JSON parsing with retries on malformed output.
4. **Reconciliation + consistency pass** — combine heuristic and LLM estimates, run the final review pass.
5. **Reporting** — terminal output via `rich`, Markdown/JSON export.
6. **Calibration pass** — run against a real week of commits, manually sanity-check quality scores and hours, adjust few-shot examples and prompt wording accordingly.

---

## 11. Open Questions / Assumptions

- Assumes commits are the only signal of work time — doesn't account for planning, meetings, or non-commit work (reading code, design docs). Worth stating clearly in the report as a caveat.
- Private repos require a `GITHUB_TOKEN` with `repo` scope; public-only analysis can run token-free with lower rate limits.
- Squash-merged PRs may undercount real work (many small commits become one) — consider also pulling PR-level data (`GET /repos/{owner}/{repo}/pulls`) as a secondary source if squash-merge workflows are common in the target repos.
