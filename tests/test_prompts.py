"""Tests for prompts."""

from datetime import datetime, timezone

from code_analysis.models import CommitData, CommitFile, WorkSession
from code_analysis.prompts import SYSTEM_PROMPT, build_session_prompt


def _session() -> WorkSession:
    commit = CommitData(
        sha="abc1234",
        repo="owner/repo",
        message="feat: add feature",
        author_date=datetime(2026, 7, 15, 10, 0, tzinfo=timezone.utc),
        additions=10,
        deletions=2,
        files=[CommitFile(filename="src/main.py", patch="+code\n", additions=1)],
    )
    return WorkSession(
        session_id=0,
        commits=[commit],
        start_time=commit.author_date,
        end_time=commit.author_date,
        heuristic_hours=0.25,
    )


def test_system_prompt_has_few_shot_examples():
    assert "Example 1" in SYSTEM_PROMPT
    assert "Example 2" in SYSTEM_PROMPT
    assert "Example 3" in SYSTEM_PROMPT
    assert "quality_score" in SYSTEM_PROMPT
    assert "estimated_hours" in SYSTEM_PROMPT


def test_build_session_prompt_contains_schema_fields():
    prompt = build_session_prompt(
        session=_session(),
        heuristic_hours=0.25,
        repo_context="A Python project",
        truncated_diff="+code\n",
        diff_was_truncated=False,
        time_since_previous_session_hours=None,
    )
    assert "quality_score" not in prompt  # schema is in system prompt
    assert "Heuristic session hours" in prompt
    assert "owner/repo" in prompt
    assert "feat: add feature" in prompt
    assert "src/main.py" in prompt


def test_build_session_prompt_truncation_note():
    prompt = build_session_prompt(
        session=_session(),
        heuristic_hours=0.25,
        repo_context="",
        truncated_diff="[truncated]",
        diff_was_truncated=True,
        time_since_previous_session_hours=2.5,
    )
    assert "truncated due to size" in prompt
    assert "2.5 hours since previous session" in prompt
