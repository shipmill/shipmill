"""A branch's merges from GitHub: its first-parent history, the newest tags, the pull request a commit is the
merge of, and whether `revert open` may revert it (S-079-4): merged by the App's bot and in no tag"""

from datetime import datetime
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.merge_verdict import moment
from shipmill.domain.gate.red_base import BlamedMerge, OpenItem, Suspect
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.pull_text import repairs_of
from shipmill.domain.marks import pool_marks
from shipmill.forge.branch_gh import BranchReads, int_of, list_of, str_of

OPEN_ITEMS = "repos/{owner}/{repo}/issues?state=open&per_page=100"
TAGS_READ = 100
"""The newest tags by their commit's date a commit is checked against"""
TAGS_QUERY = """
query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    refs(refPrefix: "refs/tags/", first: 100, orderBy: {field: TAG_COMMIT_DATE, direction: DESC}) {
      nodes {
        name
        target {
          __typename
          oid
          ... on Commit { committedDate }
          ... on Tag { target { __typename oid ... on Commit { committedDate } } }
        }
      }
    }
  }
}
"""


class History:
    """The branch's first-parent history from the head, read a page at a time as a walk needs"""

    def __init__(self, gh: BranchReads, head: str, limit: int) -> None:
        self._gh = gh
        self._limit = limit
        self._commits: dict[str, dict[str, Any]] = {}
        self.path = [head]
        self._read_from(head)

    def _read_from(self, sha: str) -> None:
        path = f"repos/{{owner}}/{{repo}}/commits?sha={sha}&per_page={min(self._limit, 100)}"
        listed = self._gh.json([path])
        if not isinstance(listed, list) or not listed:
            raise ShipmillError(f"the commits from {sha[:7]} are not a list: {str(listed)[:200]}")
        for commit in listed:
            self._commits[str_of(commit, "sha", "a commit")] = commit

    def at(self, index: int) -> str | None:
        """The index-th commit back from the head on the first-parent path, None past the branch's first
        commit or the limit"""
        while len(self.path) <= index < self._limit:
            last = self.path[-1]
            if last not in self._commits:
                self._read_from(last)
            parents = list_of(self._commits[last], "parents", f"commit {last[:7]}")
            if not parents:
                return None
            self.path.append(str_of(parents[0], "sha", f"commit {last[:7]}'s parent"))
        return self.path[index] if index < len(self.path) else None

    def date(self, sha: str) -> datetime:
        found: object = self._commits.get(sha)
        for key in ("commit", "committer", "date"):
            found = found.get(key) if isinstance(found, dict) else None
        return moment(found, f"commit {sha[:7]}'s date")


class Tags:
    """The newest tags by their commit's date, read once, in one GraphQL query"""

    def __init__(self, gh: BranchReads) -> None:
        self._gh = gh
        self._read: list[tuple[str, str, datetime]] | None = None

    def all(self) -> list[tuple[str, str, datetime]]:
        """Each its name, its commit and that commit's date"""
        if self._read is None:
            self._read = self._listed()
        return self._read

    def _listed(self) -> list[tuple[str, str, datetime]]:
        variables = ("-f", f"owner={self._gh.owner}", "-f", f"name={self._gh.name}")
        data = self._gh.json(["graphql", "-f", f"query={TAGS_QUERY}", *variables])
        nodes: object = data
        for key in ("data", "repository", "refs", "nodes"):
            nodes = nodes.get(key) if isinstance(nodes, dict) else None
        if not isinstance(nodes, list):
            raise ShipmillError(f"the tags query answered {str(data)[:200]}")
        found = []
        for node in nodes:
            target = node.get("target") if isinstance(node, dict) else None
            if isinstance(target, dict) and target.get("__typename") == "Tag":
                target = target.get("target")
            if not isinstance(target, dict) or target.get("__typename") != "Commit":
                continue
            name = str_of(node, "name", "a tag")
            when = moment(target.get("committedDate"), f"tag {name}'s commit date")
            found.append((name, str_of(target, "oid", f"tag {name}"), when))
        return found

    def holding(self, commit: Suspect, history: History) -> str | None:
        """The oldest tag holding the commit: a tag on the walked path at or after it, or another tag no
        older than it that GitHub's compare finds ahead of it"""
        since = history.date(commit.sha)
        tags = self.all()
        newer = [t for t in tags if t[2] >= since]
        if len(tags) >= TAGS_READ and len(newer) == len(tags):
            raise ShipmillError(f"more than {TAGS_READ} tags are newer than {commit.sha[:7]}; none is judged")
        held = None
        for name, sha, _ in newer:  # newest first: the last one found is the oldest
            if sha in history.path:
                if history.path.index(sha) <= commit.index:
                    held = name
                continue
            compared = self._gh.json([f"repos/{{owner}}/{{repo}}/compare/{commit.sha}...{sha}"])
            status = compared.get("status") if isinstance(compared, dict) else None
            if not isinstance(status, str):
                raise ShipmillError(f"the compare of {commit.sha[:7]} and {name} has no status")
            if status in ("ahead", "identical"):
                held = name
        return held


def pulls_args(sha: str) -> list[str]:
    """The read of the pull requests a commit belongs to, `merged_pull`'s first"""
    return [f"repos/{{owner}}/{{repo}}/commits/{sha}/pulls"]


def merged_pull(gh: BranchReads, sha: str) -> tuple[int | None, str | None]:
    """The pull request whose merge commit the commit is, and who merged it"""
    pulls = gh.json(pulls_args(sha))
    if not isinstance(pulls, list):
        raise ShipmillError(f"the pull requests of {sha[:7]} are not a list: {str(pulls)[:200]}")
    for pull in pulls:
        if isinstance(pull, dict) and pull.get("merged_at") and pull.get("merge_commit_sha") == sha:
            number = int_of(pull, "number", "a pull request")
            full = gh.json([f"repos/{{owner}}/{{repo}}/pulls/{number}"])
            merger = full.get("merged_by") if isinstance(full, dict) else None
            login = merger.get("login") if isinstance(merger, dict) else None
            return number, login if isinstance(login, str) else None
    return None, None


def candidate(gh: BranchReads, commit: Suspect, bot: str | None, tags: Tags, history: History) -> BlamedMerge:
    """The commit's pull request, and why it can't be reverted"""
    pull, merged_by = merged_pull(gh, commit.sha)
    reason = None
    if pull is None:
        reason = "no pull request"
    elif bot is None or (merged_by or "").lower() != bot.lower():
        reason = "merged by a person"
    elif (tag := tags.holding(commit, history)) is not None:
        reason = f"released in {tag}"
    return BlamedMerge(commit.sha, pull, merged_by, reason is None, reason, commit.unjudged, commit.rerun)


def open_items(gh: BranchReads) -> list[OpenItem]:
    """The repo's open issues and pull requests"""
    return [open_item(node) for node in gh.lines(OPEN_ITEMS, ".[]")]


def open_item(node: dict[str, Any]) -> OpenItem:
    """One item of the repo's list"""
    user = node.get("user")
    login = user.get("login") if isinstance(user, dict) else None
    author = login if isinstance(login, str) else None
    body = str(node.get("body") or "")
    number = int_of(node, "number", "an open item")
    kind = Kind.PULL if "pull_request" in node else Kind.ISSUE
    return OpenItem(number, author, kind, tuple(repairs_of(body)), pool_marks.base_red(body))
