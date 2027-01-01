"""What the merge gate reads of a pull request itself: its fields, labels and assignees, its reviews and its
commits"""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from shipmill.domain.gate.documentation import builds_spec, documentation
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.gate.review_facts import GivenReview, PullCommit
from shipmill.domain.grammar import SESSION_TRAILER
from shipmill.forge.gate_files import all_files, files_api
from shipmill.forge.gate_gh import api, gh

FIELDS = (
    "state,isDraft,mergeable,baseRefName,headRefOid,statusCheckRollup,author,body,files,changedFiles,commits,title,"
    "updatedAt"
)
"""The fields the gate reads. updatedAt is what a stored verdict's key holds as the pull request's (S-159-1)"""


@dataclass(frozen=True, slots=True)
class Carried:
    """The labels and the assignees a pull request carries"""

    labels: tuple[str, ...]
    assignees: tuple[str, ...]


def author_of(entry: dict[str, Any]) -> str:
    """The login as REST and --bot-login spell it: gh prints an App's as `app/<slug>`"""
    login = str(entry.get("login") or "")
    if login.startswith("app/"):
        return login[len("app/") :] + "[bot]"
    if entry.get("is_bot") and not login.endswith("[bot]"):
        return login + "[bot]"
    return login


def _view(number: int, repo: str | None, fields: str) -> Any:
    cmd = ["gh", "pr", "view", str(number), "--json", fields]
    return json.loads(gh([*cmd, "-R", repo] if repo else cmd, number))


def fetch(number: int, repo: str | None) -> dict[str, Any]:
    data: dict[str, Any] = _view(number, repo, FIELDS)
    data["files"] = tuple(str(f["path"]) for f in data.get("files") or ())
    return data


def listed_messages(data: dict[str, Any]) -> tuple[str, ...]:
    """Each commit's message as fetch's `gh pr view --json commits` prints it, its headline and its body, so
    the gate, `state watch` and `items show` screen a pull request for a session's commit alike (#3956)"""
    return tuple(
        f"{commit.get('messageHeadline') or ''}\n\n{commit.get('messageBody') or ''}"
        for commit in data.get("commits") or ()
    )


def _names(data: object, field: str, key: str, number: int, fields: str) -> tuple[str, ...]:
    found = data.get(field) if isinstance(data, dict) else None
    if not isinstance(found, list) or not all(isinstance(e, dict) and isinstance(e.get(key), str) for e in found):
        raise GateError(f"gh pr view {number} --json {fields} printed no {field} list: {str(data)[:200]}")
    return tuple(e[key] for e in found)


def labels_of(number: int, repo: str | None) -> tuple[str, ...]:
    """The pull request's labels, read only on a base with [land.window] (spec 056)"""
    return _names(_view(number, repo, "labels"), "labels", "name", number, "labels")


def carried_by(number: int, repo: str | None) -> Carried:
    """What --park reads before it adds what a pull request lacks"""
    fields = "labels,assignees"
    data = _view(number, repo, fields)
    return Carried(
        _names(data, "labels", "name", number, fields),
        _names(data, "assignees", "login", number, fields),
    )


def _listed(number: int, repo: str | None, what: str, jq: str) -> Iterator[Any]:
    """Every entry of one of the pull request's lists, oldest first, every page: one read"""
    path = f"repos/{{owner}}/{{repo}}/pulls/{number}/{what}?per_page=100"
    cmd, env = api(["--paginate", path, "--jq", jq], repo)
    return (json.loads(line) for line in gh(cmd, number, env).splitlines() if line.strip())


def pull_commits(number: int, repo: str | None) -> tuple[PullCommit, ...]:
    jq = ".[] | {sha: .sha, message: .commit.message, parents: (.parents | length)}"
    found = []
    for commit in _listed(number, repo, "commits", jq):
        if (
            not isinstance(commit, dict)
            or not isinstance(commit.get("sha"), str)
            or not isinstance(commit.get("message"), str)
            or not isinstance(commit.get("parents"), int)
        ):
            raise GateError(f"a commit of #{number} is not {{sha, message, parents}}: {commit!r}")
        named = (SESSION_TRAILER.fullmatch(text.strip()) for text in commit["message"].splitlines())
        sessions = frozenset(match.group(1).lower() for match in named if match)
        found.append(PullCommit(commit["sha"], sessions, commit["parents"]))
    return tuple(found)


def reviews_of(number: int, repo: str | None) -> tuple[GivenReview, ...]:
    return tuple(_review(node, number) for node in _listed(number, repo, "reviews", ".[]"))


def _review(node: object, number: int) -> GivenReview:
    user = node.get("user") if isinstance(node, dict) else None
    if (
        not isinstance(node, dict)
        or not isinstance(node.get("state"), str)
        or not isinstance(node.get("body") or "", str)
        or not (user is None or isinstance(user, dict))
    ):
        raise GateError(f"a review of #{number} is not {{state, body, user, commit_id}}: {node!r}")
    who = user or {}
    commit, submitted = node.get("commit_id"), node.get("submitted_at")
    return GivenReview(
        node["state"],
        str(who.get("login") or ""),
        who.get("type") == "Bot",
        str(node.get("author_association")),
        str(node.get("body") or ""),
        commit if isinstance(commit, str) else None,
        submitted if isinstance(submitted, str) else None,
    )


def docs_only(data: dict[str, Any], number: int, repo: str | None) -> bool:
    """Whether every file the pull request touches is documentation: each path gh pr view lists, past its first
    hundred too, and, read from the files API once they all are, each renamed file's old path. A spec it sets
    to built is not (#1486), from the same read's patches, so no other pull request costs a call"""
    data["files"] = all_files(data, number, repo)
    if not all(documentation(path) for path in data["files"]):
        return False
    if "patch_of" not in data:
        data["statuses"] = files_api(data, number, repo)
    if not all(documentation(path) for path in data["previous"]):
        return False
    patches: dict[str, str | None] = data["patch_of"]
    return not any(builds_spec(path, patch) for path, patch in patches.items())
