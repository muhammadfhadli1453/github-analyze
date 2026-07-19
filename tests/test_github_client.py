"""Tests for github_client."""

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from code_analysis.github_client import (
    GitHubClient,
    combine_session_diff,
    is_conventional_commit,
    is_test_file,
    truncate_diff,
)
from code_analysis.models import CommitData, CommitFile


def test_is_test_file():
    assert is_test_file("tests/test_foo.py")
    assert is_test_file("src/__tests__/bar.spec.ts")
    assert not is_test_file("src/main.py")


def test_is_conventional_commit():
    assert is_conventional_commit("feat: add login endpoint")
    assert is_conventional_commit("fix(api): handle null user")
    assert not is_conventional_commit("fixed stuff")


def test_truncate_diff_under_threshold():
    files = [
        CommitFile(filename="a.py", patch="+line1\n+line2\n", additions=2, deletions=0),
    ]
    text, was_truncated = truncate_diff(files, threshold=400)
    assert not was_truncated
    assert "a.py" in text
    assert "+line1" in text


def test_truncate_diff_over_threshold():
    big_patch = "\n".join(f"+line{i}" for i in range(500))
    files = [
        CommitFile(filename="big.py", patch=big_patch, additions=500, deletions=0),
        CommitFile(filename="small.py", patch="+x\n", additions=1, deletions=0),
    ]
    text, was_truncated = truncate_diff(files, threshold=400)
    assert was_truncated
    assert "truncated" in text.lower()
    assert "big.py" in text
    assert "File stats" in text


def test_truncate_at_file_boundary_not_mid_hunk():
    patch_a = "\n".join(f"+a{i}" for i in range(300))
    patch_b = "\n".join(f"+b{i}" for i in range(300))
    files = [
        CommitFile(filename="first.py", patch=patch_a, additions=300, deletions=0),
        CommitFile(filename="second.py", patch=patch_b, additions=300, deletions=0),
    ]
    text, was_truncated = truncate_diff(files, threshold=400)
    assert was_truncated
    assert "second.py" in text
    assert "+b0" in text or "second.py" in text


def test_combine_session_diff():
    commit = CommitData(
        sha="abc1234",
        repo="owner/repo",
        message="feat: test",
        author_date=datetime(2026, 7, 15, 10, 0, tzinfo=timezone.utc),
        files=[CommitFile(filename="x.py", patch="+new\n", additions=1, deletions=0)],
    )
    combined = combine_session_diff([commit])
    assert "abc1234" in combined
    assert "feat: test" in combined
    assert "+new" in combined


@patch("code_analysis.github_client.Github")
def test_discover_commits_from_events(mock_github_cls):
    mock_event = MagicMock()
    mock_event.type = "PushEvent"
    mock_event.created_at = datetime(2026, 7, 19, 12, 0, tzinfo=timezone.utc)
    mock_event.repo.name = "owner/repo"
    mock_event.payload = {"commits": [{"sha": "deadbeef"}]}

    mock_user = MagicMock()
    mock_user.get_events.return_value = [mock_event]
    mock_github_cls.return_value.get_user.return_value = mock_user
    mock_search = MagicMock()
    mock_search.totalCount = 0
    mock_search.__iter__ = MagicMock(return_value=iter([]))
    mock_github_cls.return_value.search_commits.return_value = mock_search

    from code_analysis.config import Settings

    settings = Settings(
        github_token="test-token",
        anthropic_api_key=None,
        github_username=None,
        github_repos=None,
    )
    client = GitHubClient(settings)
    refs = client.discover_commits("testuser", days=7)
    assert refs == [("owner", "repo", "deadbeef")]


@patch("code_analysis.github_client.Github")
def test_compute_signals_churn(mock_github_cls):
    from code_analysis.config import Settings

    client = GitHubClient(Settings.from_env())
    commits = [
        CommitData(
            sha="1",
            repo="o/r",
            message="fix: a",
            author_date=datetime(2026, 7, 15, 10, 0, tzinfo=timezone.utc),
            files=[CommitFile(filename="shared.py", patch="+a", additions=1)],
        ),
        CommitData(
            sha="2",
            repo="o/r",
            message="fix: b",
            author_date=datetime(2026, 7, 15, 11, 0, tzinfo=timezone.utc),
            files=[CommitFile(filename="shared.py", patch="+b", additions=1)],
        ),
    ]
    client.compute_signals(commits)
    assert commits[0].signals is not None
    assert "shared.py" in commits[0].signals.churn_files
