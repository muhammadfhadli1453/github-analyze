"""Configuration and environment loading."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

SESSION_GAP_MINUTES = 30
MIN_SESSION_MINUTES = 15
MAX_SESSION_HOURS = 4
DIFF_LINE_THRESHOLD = 400
MODEL_ID = "claude-haiku-4-5-20251001"
DEFAULT_DAYS = 7
MAX_LLM_RETRIES = 3
REPO_CONTEXT_MAX_CHARS = 500

CAVEAT = (
    "These estimates are based on commit activity only. They do not account for "
    "planning, meetings, code review, or other work that does not produce commits. "
    "Squash-merged PRs may undercount work when many small commits are combined."
)

CONVENTIONAL_COMMIT_RE = (
    r"^(?P<type>build|chore|ci|docs|feat|fix|perf|refactor|revert|style|test)"
    r"(\([^\)]+\))?!?: .+"
)

TEST_FILE_PATTERNS = ("test", "spec", "__tests__")


@dataclass
class Settings:
    github_token: str | None
    anthropic_api_key: str | None
    github_username: str | None
    github_repos: list[str] | None

    @classmethod
    def from_env(cls) -> Settings:
        repos_raw = os.getenv("GITHUB_REPOS", "").strip()
        repos: list[str] | None = None
        if repos_raw and repos_raw.lower() != "auto":
            repos = [r.strip() for r in repos_raw.split(",") if r.strip()]
        return cls(
            github_token=os.getenv("GITHUB_TOKEN") or None,
            anthropic_api_key=os.getenv("ANTHROPIC_API_KEY") or None,
            github_username=os.getenv("GITHUB_USERNAME") or None,
            github_repos=repos,
        )
