# Code Analysis Script

Analyze a GitHub user's commits over the past week for **code quality** and **estimated hours spent**, using programmatic signals plus Claude Haiku 4.5.

## Setup

```bash
source ~/.pyenv/versions/fhadli/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env with your tokens
```

### Environment variables

| Variable | Required | Description |
|----------|----------|-------------|
| `GITHUB_TOKEN` | Recommended | Personal access token (`repo` scope for private repos) |
| `ANTHROPIC_API_KEY` | For LLM analysis | Anthropic API key |
| `GITHUB_USERNAME` | Optional | Default username if `--user` not passed |
| `GITHUB_REPOS` | Optional | Comma-separated `owner/repo` filter, or `auto` to discover from all push events |

## Usage

```bash
# Dry run: fetch commits and sessionize without LLM
python -m code_analysis.main --user fhadli --days 7 --no-llm

# Full analysis with terminal report
python -m code_analysis.main --user fhadli --days 7

# Export Markdown or JSON
python -m code_analysis.main --user fhadli --days 7 --export report.md
python -m code_analysis.main --user fhadli --days 7 --export report.json
```

## How it works

1. **Discover commits** via GitHub Events API for the past N days
2. **Compute signals** (lines changed, test ratio, commit message quality, file churn)
3. **Group into work sessions** by timestamp gaps (default 30 min)
4. **Heuristic hours** from session wall-clock time (15 min floor, 4 hr cap)
5. **LLM analysis** per session: quality score + diff-complexity hour estimate
6. **Reconcile** heuristic vs LLM hours; flag large discrepancies
7. **Consistency pass** — final LLM review of the week's estimates

## Caveats

- Estimates reflect **commit activity only** — not planning, meetings, or reading code
- **Squash-merged PRs** may undercount work (many commits become one)
- Hour estimates are approximations; both heuristic and LLM numbers are shown for transparency

## Calibration

After your first run, review quality scores and hour estimates against your own knowledge of the work. Adjust few-shot examples in `code_analysis/prompts.py` if scores seem miscalibrated.

## Tests

```bash
pytest tests/ -v
```

## Security

- **Never commit `.env`** — it holds your GitHub and Anthropic API keys. Only `.env.example` (empty placeholders) belongs in the repo.
- Generated reports (`report.md`, `report.json`) are gitignored because they contain personal commit history and analysis.
- If a token was ever exposed, rotate it immediately in GitHub Settings → Developer settings and in the Anthropic console.
