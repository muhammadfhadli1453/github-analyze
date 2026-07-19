"""Tests for sessionizer."""

from datetime import datetime, timedelta, timezone

from code_analysis.models import CommitData, CommitFile
from code_analysis.sessionizer import sessionize_commits


def _commit(minute: int, hour: int = 10, day: int = 15) -> CommitData:
    return CommitData(
        sha=f"sha{minute}",
        repo="owner/repo",
        message=f"commit at {hour}:{minute}",
        author_date=datetime(2026, 7, day, hour, minute, tzinfo=timezone.utc),
    )


def test_single_commit_gets_floor():
    sessions = sessionize_commits([_commit(0)])
    assert len(sessions) == 1
    assert sessions[0].heuristic_hours == 0.25  # 15 min floor


def test_two_commits_ten_minutes_apart_one_session():
    sessions = sessionize_commits([_commit(0), _commit(10)])
    assert len(sessions) == 1
    # 10-minute span, but floor is 15 minutes
    assert sessions[0].heuristic_hours == 0.25


def test_gap_over_30_minutes_two_sessions():
    sessions = sessionize_commits([_commit(0), _commit(45)])
    assert len(sessions) == 2


def test_midnight_crossing_still_one_session():
    late = CommitData(
        sha="late",
        repo="owner/repo",
        message="late",
        author_date=datetime(2026, 7, 15, 23, 50, tzinfo=timezone.utc),
    )
    early = CommitData(
        sha="early",
        repo="owner/repo",
        message="early",
        author_date=datetime(2026, 7, 16, 0, 10, tzinfo=timezone.utc),
    )
    sessions = sessionize_commits([late, early])
    assert len(sessions) == 1


def test_five_hour_span_capped_at_four_hours():
    start = _commit(0, hour=9)
    commits = [start]
    t = start.author_date
    # Commits every 20 minutes for 5 hours — same session, span exceeds cap
    for _ in range(15):
        t = t + timedelta(minutes=20)
        commits.append(
            CommitData(
                sha=f"sha-{t.hour}-{t.minute}",
                repo="owner/repo",
                message="intermediate",
                author_date=t,
            )
        )
    sessions = sessionize_commits(commits)
    assert len(sessions) == 1
    assert sessions[0].heuristic_hours == 4.0
