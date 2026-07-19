"""GitHub API client for commit discovery and fetching."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Callable

from github import Auth, Github, GithubException
from github.Commit import Commit

from code_analysis.config import (
    CONVENTIONAL_COMMIT_RE,
    DIFF_LINE_THRESHOLD,
    TEST_FILE_PATTERNS,
    Settings,
)
from code_analysis.models import CommitData, CommitFile, CommitSignals

LogFn = Callable[[str], None]


def _noop_log(_msg: str) -> None:
    pass


def is_test_file(filename: str) -> bool:
    lower = filename.lower()
    return any(p in lower for p in TEST_FILE_PATTERNS)


def is_conventional_commit(message: str) -> bool:
    first_line = message.split("\n", 1)[0].strip()
    return bool(re.match(CONVENTIONAL_COMMIT_RE, first_line))


def truncate_diff(files: list[CommitFile], threshold: int = DIFF_LINE_THRESHOLD) -> tuple[str, bool]:
    """Return diff text for LLM; truncate at file boundaries if over threshold."""
    parts: list[str] = []
    total_lines = 0
    for f in files:
        if f.patch:
            total_lines += f.patch.count("\n") + 1

    if total_lines <= threshold:
        for f in files:
            if f.patch:
                parts.append(f"--- {f.filename} (+{f.additions}/-{f.deletions}) ---\n{f.patch}")
        return "\n\n".join(parts), False

    summary_lines = [
        f"[Diff truncated: {total_lines} lines across {len(files)} files; "
        f"showing stats and largest file patches only]",
        "",
        "File stats:",
    ]
    for f in files:
        summary_lines.append(f"  {f.filename}: +{f.additions}/-{f.deletions}")

    files_with_patch = [f for f in files if f.patch]
    files_with_patch.sort(key=lambda f: f.additions + f.deletions, reverse=True)

    summary_lines.append("")
    summary_lines.append("Largest file diffs:")
    shown_lines = 0
    for f in files_with_patch[:2]:
        if shown_lines >= threshold:
            break
        header = f"--- {f.filename} (+{f.additions}/-{f.deletions}) ---"
        patch_lines = f.patch.split("\n") if f.patch else []
        remaining = threshold - shown_lines
        if len(patch_lines) <= remaining:
            summary_lines.append(f"{header}\n{f.patch}")
            shown_lines += len(patch_lines)
        else:
            truncated_patch = "\n".join(patch_lines[:remaining])
            summary_lines.append(f"{header}\n{truncated_patch}")
            shown_lines += remaining

    return "\n".join(summary_lines), True


def combine_session_diff(commits: list[CommitData]) -> str:
    parts: list[str] = []
    for commit in commits:
        header = f"=== Commit {commit.sha[:7]} ({commit.repo}) ===\n{commit.message.strip()}\n"
        file_parts: list[str] = []
        for f in commit.files:
            if f.patch:
                file_parts.append(f"--- {f.filename} (+{f.additions}/-{f.deletions}) ---\n{f.patch}")
        parts.append(header + "\n".join(file_parts))
    return "\n\n".join(parts)


class GitHubClient:
    def __init__(self, settings: Settings, log: LogFn = _noop_log):
        self.settings = settings
        self.log = log
        auth = Auth.Token(settings.github_token) if settings.github_token else None
        self.gh = Github(auth=auth)
        self._repo_context_cache: dict[str, str] = {}
        self._commit_cache: dict[tuple[str, str], CommitData] = {}

    def discover_commits(
        self,
        username: str,
        days: int,
        repo_filter: list[str] | None = None,
    ) -> list[tuple[str, str, str]]:
        """Return deduplicated (owner, repo_name, sha) tuples."""
        since = datetime.now(timezone.utc) - timedelta(days=days)
        seen: set[tuple[str, str, str]] = set()
        results: list[tuple[str, str, str]] = []

        from_events = self._discover_commits_from_events(username, days, since, repo_filter, seen)
        results.extend(from_events)

        if self.settings.github_token:
            from_search = self._discover_commits_via_search(username, since, repo_filter, seen)
            results.extend(from_search)

        self.log(f"Discovered {len(results)} commits in the last {days} days")
        return results

    def _discover_commits_from_events(
        self,
        username: str,
        days: int,
        since: datetime,
        repo_filter: list[str] | None,
        seen: set[tuple[str, str, str]],
    ) -> list[tuple[str, str, str]]:
        results: list[tuple[str, str, str]] = []

        try:
            user = self.gh.get_user(username)
            events = user.get_events()
        except GithubException as e:
            self.log(f"Failed to fetch events for {username}: {e}")
            return results

        push_count = 0
        filtered_repo_count = 0
        push_repos: list[str] = []

        for event in events:
            event_at = event.created_at.replace(tzinfo=timezone.utc)
            if event_at < since:
                break
            if event.type != "PushEvent":
                continue
            push_count += 1
            repo_full = event.repo.name
            push_repos.append(repo_full)
            if repo_filter and repo_full not in repo_filter:
                filtered_repo_count += 1
                continue
            owner, repo_name = repo_full.split("/", 1)
            payload_commits = event.payload.get("commits", [])
            if not payload_commits:
                head = event.payload.get("head")
                if head:
                    key = (owner, repo_name, head)
                    if key not in seen:
                        seen.add(key)
                        results.append(key)
                continue
            for commit_info in payload_commits:
                sha = commit_info.get("sha")
                if not sha:
                    continue
                key = (owner, repo_name, sha)
                if key not in seen:
                    seen.add(key)
                    results.append(key)

        if repo_filter and push_count and filtered_repo_count == push_count:
            self.log(
                "Warning: all recent push events were outside GITHUB_REPOS. "
                f"Recent pushes: {', '.join(sorted(set(push_repos)))}. "
                f"Configured repos: {', '.join(repo_filter)}"
            )

        return results

    def _discover_commits_via_search(
        self,
        username: str,
        since: datetime,
        repo_filter: list[str] | None,
        seen: set[tuple[str, str, str]],
    ) -> list[tuple[str, str, str]]:
        results: list[tuple[str, str, str]] = []
        since_str = since.strftime("%Y-%m-%d")
        repos = repo_filter or [None]

        for repo in repos:
            query = f"author:{username} committer-date:>{since_str}"
            if repo:
                query += f" repo:{repo}"
            try:
                search_results = self.gh.search_commits(query)
            except GithubException as e:
                self.log(f"Commit search failed for query '{query}': {e}")
                continue

            for item in search_results:
                repo_full = item.repository.full_name
                owner, repo_name = repo_full.split("/", 1)
                sha = item.sha
                key = (owner, repo_name, sha)
                if key not in seen:
                    seen.add(key)
                    results.append(key)

        return results

    def fetch_commit(self, owner: str, repo_name: str, sha: str) -> CommitData | None:
        cache_key = (f"{owner}/{repo_name}", sha)
        if cache_key in self._commit_cache:
            return self._commit_cache[cache_key]

        try:
            repo = self.gh.get_repo(f"{owner}/{repo_name}")
            commit: Commit = repo.get_commit(sha)
        except GithubException as e:
            self.log(f"Failed to fetch commit {owner}/{repo_name}@{sha[:7]}: {e}")
            return None

        files: list[CommitFile] = []
        for f in commit.files or []:
            files.append(
                CommitFile(
                    filename=f.filename,
                    patch=f.patch,
                    additions=f.additions or 0,
                    deletions=f.deletions or 0,
                )
            )

        author_date = commit.commit.author.date
        if author_date.tzinfo is None:
            author_date = author_date.replace(tzinfo=timezone.utc)

        data = CommitData(
            sha=sha,
            repo=f"{owner}/{repo_name}",
            message=commit.commit.message,
            author_date=author_date,
            additions=commit.stats.additions if commit.stats else 0,
            deletions=commit.stats.deletions if commit.stats else 0,
            files=files,
        )
        self._commit_cache[cache_key] = data
        return data

    def fetch_commits(
        self,
        username: str,
        days: int,
        repo_filter: list[str] | None = None,
    ) -> list[CommitData]:
        refs = self.discover_commits(username, days, repo_filter)
        commits: list[CommitData] = []
        for owner, repo_name, sha in refs:
            data = self.fetch_commit(owner, repo_name, sha)
            if data:
                commits.append(data)
        commits.sort(key=lambda c: c.author_date)
        return commits

    def compute_signals(self, commits: list[CommitData]) -> None:
        """Compute programmatic signals and attach to each commit."""
        file_commit_count: dict[str, int] = {}
        for commit in commits:
            for f in commit.files:
                file_commit_count[f.filename] = file_commit_count.get(f.filename, 0) + 1

        churn_files = {f for f, count in file_commit_count.items() if count >= 2}

        for commit in commits:
            test_count = sum(1 for f in commit.files if is_test_file(f.filename))
            total_files = len(commit.files)
            commit.signals = CommitSignals(
                lines_added=commit.additions,
                lines_removed=commit.deletions,
                files_touched=total_files,
                test_file_ratio=test_count / total_files if total_files else 0.0,
                message_length=len(commit.message),
                conventional_commit=is_conventional_commit(commit.message),
                churn_files=[f.filename for f in commit.files if f.filename in churn_files],
            )

    def get_repo_context(self, repo: str) -> str:
        if repo in self._repo_context_cache:
            return self._repo_context_cache[repo]

        context = ""
        for path in ("README.md", "package.json", "pyproject.toml", "go.mod"):
            try:
                r = self.gh.get_repo(repo)
                content_file = r.get_contents(path)
                if hasattr(content_file, "decoded_content"):
                    raw = content_file.decoded_content.decode("utf-8", errors="replace")
                    context = raw[:500]
                    break
            except GithubException:
                continue

        self._repo_context_cache[repo] = context
        return context
