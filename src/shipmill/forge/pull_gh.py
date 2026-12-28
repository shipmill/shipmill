"""What classify and a merge read of a pull request (specs 030, 063, 067, 072 and 122), over gh: its change, the
runs its Proof: lines name, the issue and the plan it works for, and the merge methods its repo allows. An issue
GitHub doesn't have is `Missing`"""

import json
from typing import Any
from urllib.parse import quote

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.pull_change import FileChange, IssueParent, PullChange, RunAttempt, RunJob, SpecIssue
from shipmill.domain.grammar import SHA
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.release.workflow_run import Missing
from shipmill.forge import plan_reads
from shipmill.forge.merge_settings import MergeMethods
from shipmill.forge.repo_gh import Read, by_status, read_json

PARENT_QUERY = (
    "query($owner: String!, $name: String!, $number: Int!) { repository(owner: $owner, name: $name) { "
    "issue(number: $number) { parent { number state repository { nameWithOwner } "
    "labels(first: 100) { pageInfo { hasNextPage } nodes { name } } } } } }"
)
GH_PLACEHOLDERS = ("{owner}", "{repo}")  # gh api fills these in from the checkout's repository


class PullGh:
    def __init__(self, read: Read) -> None:
        self._gh = by_status(read)

    def _api(self, *args: str) -> Any:
        return read_json(self._gh, "api", *args)

    def pull_change(self, number: int) -> PullChange:
        """The pull request's merge base, head, every file it changes with its patch (spec 030),
        and its labels (S-030-23)"""
        pull = self._api(f"repos/{{owner}}/{{repo}}/pulls/{number}")
        head, tip = str(pull["head"]["sha"]), str(pull["base"]["sha"])
        labels = pull.get("labels")
        named = isinstance(labels, list) and all(isinstance(x, dict) and isinstance(x.get("name"), str) for x in labels)
        if not named:
            raise ShipmillError(f"gh api of pull request #{number} gave no list of named labels: {labels!r}")
        compare = f"repos/{{owner}}/{{repo}}/compare/{tip}...{head}"
        base = self._gh("api", compare, "--jq", ".merge_base_commit.sha").strip()
        if not SHA.fullmatch(base):
            raise ShipmillError(f"gh api {compare} named no merge base, got {base!r}")
        files_of = f"repos/{{owner}}/{{repo}}/pulls/{number}/files?per_page=100"
        listed = self._gh("api", "--paginate", files_of, "--jq", ".[]")  # one file per line, every page
        files = []
        for line in listed.splitlines():
            if not line.strip():
                continue
            entry = json.loads(line)
            patch = entry.get("patch")
            if patch is None and entry.get("changes") == 0:  # a rename without changes: an empty diff
                patch = ""
            files.append(
                FileChange(
                    str(entry["filename"]),
                    str(entry["status"]),
                    None if patch is None else str(patch),
                    None if entry.get("previous_filename") is None else str(entry["previous_filename"]),
                    _count(entry.get("additions"), entry.get("deletions")),
                )
            )
        names = tuple(str(label["name"]) for label in labels)
        # GitHub always names the base repo; a recorded answer may not, and then a run a Proof:
        # line names can't be placed (spec 063), which classify refuses only when there is one
        held = pull["base"].get("repo")
        repo = held.get("full_name") if isinstance(held, dict) else None
        if repo is not None and (not isinstance(repo, str) or repo.count("/") != 1):
            raise ShipmillError(f"gh api of pull request #{number} named no owner/name base repo, got {repo!r}")
        body = pull.get("body")
        text = "" if body is None else str(body)
        changed = _count(pull.get("changed_files"))
        return PullChange(number, base, head, tuple(files), names, text, repo, changed)

    def run_attempt(self, run: int, attempt: int | None) -> RunAttempt:
        """The run as of the attempt, or of its latest attempt for None (spec 063); a GET"""
        where = f"repos/{{owner}}/{{repo}}/actions/runs/{run}" + ("" if attempt is None else f"/attempts/{attempt}")
        found = self._api("-X", "GET", where)
        path, sha, number = found.get("path"), found.get("head_sha"), found.get("run_attempt")
        if not isinstance(path, str) or not isinstance(sha, str) or not isinstance(number, int):
            raise ShipmillError(f"gh api {where} gave no path, head_sha, and run_attempt: {str(found)[:300]}")
        return RunAttempt(run, number, path, sha)

    def attempt_jobs(self, run: int, attempt: int) -> tuple[RunJob, ...]:
        """Every job of the run's attempt, across its pages (spec 063); a GET"""
        where = f"repos/{{owner}}/{{repo}}/actions/runs/{run}/attempts/{attempt}/jobs?per_page=100"
        listed = self._gh("api", "-X", "GET", "--paginate", where, "--jq", ".jobs[]")
        found = [json.loads(line) for line in listed.splitlines() if line.strip()]
        return tuple(RunJob(str(j["name"]), str(j["status"]), j.get("conclusion")) for j in found)

    def blob_at(self, sha: str, path: str) -> str:
        """The file's blob sha at a commit, through the contents API (spec 063); a GET"""
        where = f"repos/{{owner}}/{{repo}}/contents/{quote(path)}?ref={sha}"
        blob = self._gh("api", "-X", "GET", where, "--jq", ".sha").strip()
        if not SHA.fullmatch(blob):
            raise ShipmillError(f"gh api {where} named no blob, got {blob!r}")
        return blob

    def text_at(self, sha: str, path: str) -> str:
        """The file's text at a commit, through the contents API; a missing file fails"""
        where = f"repos/{{owner}}/{{repo}}/contents/{quote(path)}?ref={sha}"
        return self._gh("api", "-H", "Accept: application/vnd.github.raw+json", where)

    def spec_issue(self, number: int) -> SpecIssue:
        """The issue a spec pull request's `Spec for #N` line names: its state, labels, author,
        and body (spec 067); a GET. Missing when GitHub has no such issue"""
        return spec_issue_of(self._api("-X", "GET", f"repos/{{owner}}/{{repo}}/issues/{number}"), number)

    def run_graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        """One GraphQL read with its variables, as intake_state.py's runner: an int goes as a
        number, gh's {owner} and {repo} placeholders as the repository's, any other value as a
        string; a failed call stops it"""
        args = ["api", "graphql", "-f", f"query={query}"]
        for key, value in variables.items():
            typed = isinstance(value, int) or value in GH_PLACEHOLDERS  # -F fills a placeholder in
            args += ["-F" if typed else "-f", f"{key}={value}"]
        found = read_json(self._gh, *args)
        if not isinstance(found, dict):
            raise ShipmillError(f"gh api graphql printed {str(found)[:300]}, not an answer")
        return found

    def issue_parent(self, number: int) -> IssueParent | None:
        """The issue's parent through GitHub's sub-issues field (spec 122); None with none. A read"""
        variables: dict[str, Any] = {"owner": "{owner}", "name": "{repo}", "number": number}
        return issue_parent_of(self.run_graphql(PARENT_QUERY, variables), number)

    def plan_state(self, repo: str, number: int, maintainers: frozenset[str]) -> str | None:
        """The goal-plan issue's state as `intake state` reads it (spec 122)"""
        try:
            return plan_reads.read_plan_state(self.run_graphql, repo, number, maintainers)
        except plan_reads.NoPlanIssue as exc:
            raise Missing(str(exc)) from exc

    def pull_of(self, selector: str | None) -> str:
        """The URL of the pull request gh resolves selector to (a branch; None for the current
        branch's), as `gh pr view` does for `gh pr merge`"""
        return self._gh("pr", "view", *([] if selector is None else [selector]), "--json", "url", "--jq", ".url")

    def merge_methods(self) -> MergeMethods:
        """The merge methods the repo's settings allow (spec 072); a GET"""
        return MergeMethods.parse(self._api("-X", "GET", "repos/{owner}/{repo}"))


def _count(*parts: object) -> int | None:
    """The sum of counts GitHub gives, None when one isn't a count from 0, so a change whose
    size can't be read never passes for a small one (spec 083)"""
    if not all(isinstance(p, int) and not isinstance(p, bool) and p >= 0 for p in parts):
        return None
    return sum(p for p in parts if isinstance(p, int))


def spec_issue_of(found: Any, number: int) -> SpecIssue:
    """The issue as `gh api repos/{owner}/{repo}/issues/N` prints it; output that is no JSON
    object stops it, a field that doesn't read is None"""
    if not isinstance(found, dict):
        raise ShipmillError(f"gh api of issue #{number} printed {str(found)[:300]}, not an issue")
    state = found.get("state")
    raw = found.get("labels")
    labels = (
        Labels.of(str(x["name"]) for x in raw)
        if isinstance(raw, list) and all(isinstance(x, dict) and isinstance(x.get("name"), str) for x in raw)
        else None
    )
    user = found.get("user")
    login = user.get("login") if isinstance(user, dict) else None
    kind = user.get("type") if isinstance(user, dict) else None
    association = found.get("author_association")
    body = "" if "body" in found and found["body"] is None else found.get("body")
    return SpecIssue(
        number,
        state if isinstance(state, str) else None,
        labels,
        login if isinstance(login, str) else None,
        kind == "Bot" if isinstance(kind, str) else None,
        association if isinstance(association, str) else None,
        body if isinstance(body, str) else None,
        Kind.PULL if "pull_request" in found else Kind.ISSUE,
    )


def issue_parent_of(found: Any, number: int) -> IssueParent | None:
    """The parent PARENT_QUERY's answer names for issue #number; None with none. An answer that
    names no issue, or a parent with no number, stops it; any other field that doesn't read is None"""
    data = found.get("data") if isinstance(found, dict) else None
    repository = data.get("repository") if isinstance(data, dict) else None
    issue = repository.get("issue") if isinstance(repository, dict) else None
    if not isinstance(issue, dict):
        raise ShipmillError(f"gh api graphql of issue #{number}'s parent printed {str(found)[:300]}, no issue")
    parent = issue.get("parent")
    if parent is None:
        return None
    if not isinstance(parent, dict) or not isinstance(parent.get("number"), int):
        raise ShipmillError(f"gh api graphql gave issue #{number} a parent with no number: {str(parent)[:300]}")
    repo = parent.get("repository")
    name = repo.get("nameWithOwner") if isinstance(repo, dict) else None
    state = parent.get("state")
    raw = parent.get("labels")
    nodes = raw.get("nodes") if isinstance(raw, dict) else None
    more = raw.get("pageInfo", {}).get("hasNextPage") if isinstance(raw, dict) else None
    labels = (
        Labels.of(str(x["name"]) for x in nodes)
        if more is False
        and isinstance(nodes, list)
        and all(isinstance(x, dict) and isinstance(x.get("name"), str) for x in nodes)
        else None
    )
    return IssueParent(
        int(parent["number"]),
        name if isinstance(name, str) else None,
        state.lower() if isinstance(state, str) else None,  # GraphQL's OPEN, as REST's open
        labels,
    )
