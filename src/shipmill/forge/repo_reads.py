"""Spec 169 slice 5 (S-169-15): `domain.RepoReads` read live from GitHub: a repo's tags, a compare's
files, the direction's history and the merged decided pull requests, each as GitHub answered, whole
or a ShipmillError. The direction and the two logins come through the readers the caller passes in,
since the checkout and the App's key are its own (D-208).

Every read is live, so `max_age` asks for nothing more here: `store.answers.KeptRepoReads` serves a
kept answer in front of this. Lifted from `state/triage.py`, which imports the queries back.
"""

import datetime as dt
import json
import subprocess
from collections.abc import Callable, Sequence
from typing import Any
from urllib.parse import quote

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import label_registry
from shipmill.domain.items.repo_reads import DECIDED_WINDOW, Answer
from shipmill.domain.marks import question_family
from shipmill.forge.graphql_pages import (
    ResourceLimitsExceeded,
    Runner,
    Sizes,
    Variables,
    advance,
    dig,
    gh_graphql,
    repository,
    run_process,
    sized,
)
from shipmill.forge.item_facts import COMMENT, COMMENTS_CAP, timestamp

type Execute = Callable[[list[str]], subprocess.CompletedProcess[str]]

COMPARE_PAGE = 100  # per_page of GitHub's compare
COMPARE_FILES_CAP = 300  # GitHub's compare lists at most this many changed files

TAG_NODES = "nodes { name target { ... on Tag { tagger { date } } ... on Commit { committedDate } } }"
TAGS_PAGE = (
    """
query($owner: String!, $name: String!, $size: Int!, $cursor: String!) {
  repository(owner: $owner, name: $name) {
    tags: refs(refPrefix: "refs/tags/", last: $size, before: $cursor,
               orderBy: {field: TAG_COMMIT_DATE, direction: ASC}) {
      pageInfo { hasPreviousPage startCursor }
      """
    + TAG_NODES
    + """
    }
  }
}
"""
)
TAGS_FIRST = TAGS_PAGE.replace(", $cursor: String!", "").replace(", before: $cursor", "")

# Spec 067: the merged pull requests labelled decided, most recently updated first, with the
# files each changed and its comments, read only when an open issue is a spec's build issue:
# one query for them all, never a call per issue
DECIDED_PRS_PAGE = (
    """
query($owner: String!, $name: String!, $size: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    decided: pullRequests(states: MERGED, labels: [\""""
    + label_registry.DECIDED
    + """\"], first: $size, after: $cursor,
                          orderBy: {field: UPDATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number mergedAt updatedAt
        files(first: 100) { pageInfo { hasNextPage endCursor } nodes { path } }
        comments(last: 50) { nodes { """
    + COMMENT
    + """ } }
      }
    }
  }
}
"""
)
PR_FILES_PAGE = """
query($owner: String!, $name: String!, $size: Int!, $number: Int!, $cursor: String!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      files(first: $size, after: $cursor) { pageInfo { hasNextPage endCursor } nodes { path } }
    }
  }
}
"""
PR_COMMENTS_PAGE = (
    """
query($owner: String!, $name: String!, $size: Int!, $number: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      comments(last: $size, before: $cursor) { pageInfo { hasPreviousPage startCursor } nodes { """
    + COMMENT
    + """ } }
    }
  }
}
"""
)

# The default branch's newest commit changing each direction path; GitHub's history path
# takes a directory, so "docs/product" is any file under it
DIRECTION_HISTORY = """
query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    defaultBranchRef {
      target {
        ... on Commit {
          file: history(first: 1, path: "docs/product.md") { nodes { oid committedDate } }
          folder: history(first: 1, path: "docs/product") { nodes { oid committedDate } }
        }
      }
    }
  }
}
"""

PAGE_SIZES: Sizes = {TAGS_FIRST: 100, TAGS_PAGE: 100, DECIDED_PRS_PAGE: 50, PR_FILES_PAGE: 100, PR_COMMENTS_PAGE: 100}


def compare_url(repo: str, base: str, head: str, page: int) -> str:
    where = f"{quote(base, safe='')}...{quote(head, safe='')}"
    return f"repos/{repo}/compare/{where}?per_page={COMPARE_PAGE}&page={page}"


def opens_window(pull: dict[str, Any]) -> bool:
    """Whether a comment of the pull request is an accepted spec's decided marker, which opens a veto
    window (spec 067); whose comment counts is the rules' to say, not this read's"""
    found = (question_family.decided(comment["body"]) for comment in pull["comments"]["nodes"])
    return any(d is not None and d.zone == "accepted-spec" for d in found)


def _base(repo: str) -> Variables:
    owner, _, name = repo.partition("/")
    return {"owner": owner, "name": name}


class GitHubRepoReads:
    """`domain.RepoReads`, live. A page size GitHub refused stays halved for this reader's later
    pages, as in one run of the triage read"""

    def __init__(
        self,
        run: Runner = gh_graphql,
        execute: Execute = run_process,
        direction: Callable[[], Answer | None] = lambda: None,
        viewer: Callable[[], str] | None = None,
        app: Callable[[], str | None] = lambda: None,
    ) -> None:
        self._run, self._execute = run, execute
        self._direction, self._viewer, self._app = direction, viewer, app
        self._sizes = dict(PAGE_SIZES)

    def tags(self, repo: str, before: str | None = None, *, max_age: dt.timedelta) -> Answer:
        if before is None:
            found = sized(self._run, TAGS_FIRST, _base(repo), self._sizes, "the tags")
        else:
            found = sized(self._run, TAGS_PAGE, {**_base(repo), "cursor": before}, self._sizes, "older tags")
        return dig(found, ("tags",), repo)

    def compare(self, repo: str, base: str, head: str, *, max_age: dt.timedelta) -> tuple[str, ...] | None:
        files: list[str] = []
        listed = 0
        page = 1
        while True:
            url = compare_url(repo, base, head, page)
            proc = self._execute(["gh", "api", url])
            if proc.returncode != 0:
                why = " ".join(proc.stderr.split())
                raise ShipmillError(f"gh api {url} exited {proc.returncode}" + (f": {why}" if why else ""))
            try:
                answer = json.loads(proc.stdout)
            except ValueError:
                answer = None
            nodes = answer.get("files", []) if isinstance(answer, dict) else None
            if not isinstance(nodes, list) or not all(isinstance(f, dict) and f.get("filename") for f in nodes):
                raise ShipmillError(f"gh api {url} answered no compare with a list of files")
            listed += len(nodes)
            for f in nodes:
                files += [str(f["filename"])] + ([str(f["previous_filename"])] if f.get("previous_filename") else [])
            if listed >= COMPARE_FILES_CAP:
                return None
            # GitHub lists the files on the first page; a full page may still have more after it
            if len(nodes) < COMPARE_PAGE:
                return tuple(files)
            page += 1

    def direction_history(self, repo: str, *, max_age: dt.timedelta) -> tuple[dt.datetime, str] | None:
        try:
            data = repository(self._run, DIRECTION_HISTORY, _base(repo))
        except ResourceLimitsExceeded:
            raise ShipmillError(f"{repo}: GitHub's resource limits rejected the direction's history") from None
        if "defaultBranchRef" not in data:
            raise ShipmillError(f"{repo}: the direction's history answered no defaultBranchRef")
        ref = data["defaultBranchRef"]
        if ref is None:  # a repository with no default branch has no direction commit
            return None
        target = ref.get("target") if isinstance(ref, dict) else None
        found: list[tuple[dt.datetime, str]] = []
        for alias in ("file", "folder"):
            history = target.get(alias) if isinstance(target, dict) else None
            nodes = history.get("nodes") if isinstance(history, dict) else None
            if not isinstance(nodes, list):
                raise ShipmillError(f"{repo}: the direction's history answered no {alias} history")
            for node in nodes:
                oid, date = (node.get("oid"), node.get("committedDate")) if isinstance(node, dict) else (None, None)
                if not isinstance(oid, str) or not oid or not isinstance(date, str):
                    raise ShipmillError(f"{repo}: the direction's history answered a commit without oid or date")
                found.append((timestamp(date), oid))
        return max(found) if found else None

    def decided(self, repo: str, now: dt.datetime, *, max_age: dt.timedelta) -> Sequence[Answer]:
        base = _base(repo)
        since = now - DECIDED_WINDOW
        pulls: list[dict[str, Any]] = []
        seen: set[str] = set()
        variables = dict(base)
        while True:
            what = "the merged decided pull requests"
            page = sized(self._run, DECIDED_PRS_PAGE, variables, self._sizes, what)["decided"]
            recent = [p for p in page["nodes"] if timestamp(p["updatedAt"]) >= since]
            pulls += recent
            if len(recent) < len(page["nodes"]) or not page["pageInfo"]["hasNextPage"]:
                break
            variables = {**base, "cursor": advance(page["pageInfo"]["endCursor"], seen, "merged decided pull requests")}
        for pull in pulls:
            if len(pull["comments"]["nodes"]) >= COMMENTS_CAP:
                pull["comments"] = self._every_comment(base, pull["number"])
            if opens_window(pull):
                self._every_file(base, pull)
        return pulls

    def _every_comment(self, base: Variables, number: int) -> dict[str, Any]:
        comments = self._pull_page(PR_COMMENTS_PAGE, base, number, "comments", None)
        seen: set[str] = set()
        while comments["pageInfo"]["hasPreviousPage"]:
            cursor = advance(comments["pageInfo"]["startCursor"], seen, f"comments on pull request #{number}")
            page = self._pull_page(PR_COMMENTS_PAGE, base, number, "comments", cursor)
            comments["nodes"] = page["nodes"] + comments["nodes"]
            comments["pageInfo"] = page["pageInfo"]
        return comments

    def _every_file(self, base: Variables, pull: dict[str, Any]) -> None:
        number, files = pull["number"], pull["files"]
        seen: set[str] = set()
        while files["pageInfo"]["hasNextPage"]:
            cursor = advance(files["pageInfo"]["endCursor"], seen, f"files of pull request #{number}")
            page = self._pull_page(PR_FILES_PAGE, base, number, "files", cursor)
            files["nodes"] = files["nodes"] + page["nodes"]
            files["pageInfo"] = page["pageInfo"]

    def _pull_page(self, query: str, base: Variables, number: int, field: str, cursor: str | None) -> dict[str, Any]:
        """One page of a pull request's files or comments; with no cursor, its first (for comments,
        the newest)"""
        variables: Variables = {**base, "number": number}
        if cursor is not None:
            variables["cursor"] = cursor
        what = f"the {field} of pull request #{number}"
        pull = sized(self._run, query, variables, self._sizes, what).get("pullRequest")
        if pull is None:
            raise ShipmillError(f"pull request #{number} vanished while paging its {field}")
        page: dict[str, Any] = pull[field]
        return page

    def direction(self, repo: str, *, max_age: dt.timedelta) -> Answer | None:
        return self._direction()

    def viewer(self, *, max_age: dt.timedelta) -> str:
        if self._viewer is None:
            raise ShipmillError("the host's login is read by no reader here")
        return self._viewer()

    def app(self, *, max_age: dt.timedelta) -> str | None:
        return self._app()
