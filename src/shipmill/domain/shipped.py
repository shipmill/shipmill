"""Which issues a release fixed (spec 021, D-25): the stage a tag is, the range a stable tag covers, and
the issues its commits and their merged pull requests close. Nothing here is commented on: shipmill posts
no notice on a fixed issue (D-69, #921)."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from shipmill.domain.closing import line_closes, title_closes
from shipmill.domain.errors import ShipmillError
from shipmill.domain.version import TAG_PREFIX, Version

PRE_RELEASE, STABLE = "pre-release", "stable"
STAGES = frozenset({PRE_RELEASE, STABLE})
"""The release's own stages, which no environment's name may read as"""


@dataclass(frozen=True, slots=True)
class Commit:
    """A commit and its whole message"""

    sha: str
    message: str


def version_of(tag: str) -> Version | None:
    """A version tag's version, its `v` or none before it; None for another tag, such as `nightly`"""
    try:
        return Version.parse(tag.removeprefix(TAG_PREFIX))
    except ShipmillError:
        return None


def stage_of(tag: str) -> str:
    """pre-release for a dev, a, b, or rc version tag; stable for any other tag"""
    version = version_of(tag)
    return STABLE if version is None or version.is_stable else PRE_RELEASE


def own_range(tag: str, tags: Iterable[str]) -> str | None:
    """A stable tag's own range for git log: from the newest stable version tag below it, or with only
    pre-release tags below it its whole history, so the fixes its oldest rc held count; None for a
    pre-release tag, another tag, or a first tag"""
    version = version_of(tag)
    if version is None or not version.is_stable:
        return None
    below = sorted((v, t) for t in tags if (v := version_of(t)) is not None and v < version)
    stable = [t for v, t in below if v.is_stable]
    if stable:
        return f"{stable[-1]}..{tag}"
    return tag if below else None


def pull_closes(repo: str, pull: Mapping[str, Any]) -> frozenset[int]:
    """The issues a merged pull request closes: GitHub's links in the repo, or a closing keyword in the
    title, the squash commit's subject (D-96); a body's keyword only as GitHub links it (spec 160)"""
    linked = {
        int(node["number"])
        for node in pull["closingIssuesReferences"]["nodes"]
        if node["repository"]["nameWithOwner"].lower() == repo.lower()
    }
    return title_closes(pull.get("title") or "") | linked


def named_issues(
    repo: str, commits: Sequence[Commit], pulls: Mapping[str, Sequence[Mapping[str, Any]]]
) -> dict[int, tuple[str, ...]]:
    """Each issue the commits close, by a keyword at the start of a message's line or by a merged pull
    request a commit belongs to, with where it was named: "abc1234" and "PR #12", sorted. pulls gives
    each commit's pull requests"""
    issues: dict[int, set[str]] = {}
    seen: set[int] = set()
    for commit in commits:
        for number in line_closes(commit.message):
            issues.setdefault(number, set()).add(commit.sha[:7])
        for pull in pulls[commit.sha]:
            own = int(pull["number"])
            if own in seen or not pull.get("mergedAt"):
                continue
            seen.add(own)
            for number in pull_closes(repo, pull):
                issues.setdefault(number, set()).add(f"PR #{own}")
    return {number: tuple(sorted(issues[number])) for number in sorted(issues)}
