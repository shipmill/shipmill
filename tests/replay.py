"""GitHub as a write's test sees it: a `gh` that answers from a recording and keeps each write
(spec 171 section 4). In a test it stands in for gh in process (`Replay.run`); on `PATH`
(`Replay.install`) it answers a released shipmill too, which is how a write is compared with the
last release's.

A recording is GitHub's own JSON: the viewer's login, each item as REST gives it with its comments,
and any other read by its arguments. A read it lacks stops the command, naming the read. A write is
kept as its method, target and body, and later reads answer as if it landed.

Standard library alone: the `gh` on `PATH` runs this file by itself. It needs `jq` for `--jq`"""

import json
import re
import shlex
import subprocess
import sys
from collections.abc import Mapping, Sequence
from itertools import pairwise
from pathlib import Path
from typing import Any, Self
from urllib.parse import parse_qsl, unquote

NOW = "2026-12-24T12:00:00Z"
COMMENTS = re.compile(r"repos/([^/]+/[^/]+)/issues/(\d+)/comments(?:\?.*)?")
SUBS = re.compile(r"repos/[^/]+/[^/]+/issues/(\d+)/sub_issues")
COMMENT = re.compile(r"repos/([^/]+/[^/]+)/issues/comments/(\d+)")
REVIEWS = re.compile(r"repos/([^/]+/[^/]+)/pulls/(\d+)/reviews(?:\?.*)?")
PULLS = re.compile(r"repos/([^/]+/[^/]+)/pulls\?(.*)")
PULL = re.compile(r"repos/([^/]+/[^/]+)/pulls/(\d+)")
ITEM = re.compile(r"repos/([^/]+/[^/]+)/(?:issues|pulls)/(\d+)")
CALL = re.compile(r"\n[^\n]*\n<!-- shipmill:call [^\n]*-->\s*\Z")
NEW_ID = 9_000_000_000
REPO_LABELS = re.compile(r"repos/([^/]+/[^/]+)/labels(?:\?.*)?")
_NONE: dict[str, Any] = {"issue": {}}
LABELS = re.compile(r"repos/([^/]+/[^/]+)/issues/(\d+)/labels(?:/([^/]+))?")
REPO = re.compile(r"repos/([^/]+/[^/]+)")
ASKED = re.compile(
    r"(?:(\w+): )?repository\(owner: \$(\w+), name: \$(\w+)\)\s*\{[^(]*?issueOrPullRequest\(number: \$(\w+)\)"
)
MUTATION = re.compile(r"(add|remove)(BlockedBy|SubIssue)\(input: \{issueId: \$(\w+), \w+: \$(\w+)\}")
STATE = re.compile(r"(i\d+): issueOrPullRequest\(number: (\d+)\) \{ \.\.\. on Issue \{ state \}")
COUNTED = "rateLimit { cost } }"  # how a pool command's query ends, which counts what it costs
OBJECT = re.compile(r'(c\d+): object\(oid: "([0-9a-f]{40})"\)')
TYPED = ("comment", "create", "new", "close", "reopen", "review")
"""The words of `gh issue` and `gh pr` whose writes are kept as typed"""


class Unrecorded(AssertionError):
    """A call the recording can't answer"""


class Replay:
    """state holds the recording and grows with the writes: `viewer`, `repo`, `items` by number
    (`{"issue": ..., "comments": [...]}`), a pull request's `reviews` by its number, `refs` by name and
    `commits` by sha, `reads` by the arguments joined, `labels`, the repo's own, the numbers `closed`,
    `writes`, `calls` and `unknown`. An item's `subs` are its sub-issues as REST gives them, and `edited` its
    body's last edit.
    An item of another repo is keyed `owner/name#N`; `private` names the private repos. `blocked_by` and
    `children` hold pairs of references: the item that waits and the one it waits on, a parent and its
    sub-issue; `linked` is who made a wait, by its two references joined with a space. `refused` is
    GitHub's error for a relation by its mutation's name, such as `addBlockedBy`.
    A pull request's `pull_request` holds its `head` and `base`, and a `sha` where `pulls/<n>` answers.
    `fail` breaks a write by its place, from 0: `{"0": {"stderr": ..., "landed": bool}}`"""

    def __init__(self, state: dict[str, Any]) -> None:
        self.state = state
        for name in ("items", "reviews", "refs", "commits", "reads", "fail", "refused", "linked"):
            state.setdefault(name, {})
        for name in ("closed", "writes", "calls", "unknown", "labels", "private", "blocked_by", "children"):
            state.setdefault(name, [])

    @classmethod
    def of(cls, path: Path) -> Self:
        return cls(json.loads(path.read_text(encoding="utf-8")))

    @property
    def writes(self) -> list[dict[str, Any]]:
        return self.state["writes"]  # type: ignore[no-any-return]

    def gh(self, args: list[str], env: Mapping[str, str], stdin: str | None) -> subprocess.CompletedProcess[str]:
        """gh as `forge.writer.Writer` calls it, in process; a write keeps the `token` it went out with"""
        before = len(self.writes)
        code, out, err = self.answer(args, stdin)
        for write in self.writes[before:]:
            write["token"] = env.get("GH_TOKEN")
        return subprocess.CompletedProcess(["gh", *args], code, out, err)

    def sent(self) -> list[dict[str, Any]]:
        """Each write in order, its body without the call pair `forge` ends a comment with, whose id is
        new each time"""
        return [
            {"method": w["method"], "target": w["target"], "body": {k: _uncalled(v) for k, v in w["body"].items()}}
            for w in self.writes
        ]

    def answer(self, args: Sequence[str], stdin: str | None = None) -> tuple[int, str, str]:
        """gh's exit code, stdout and stderr"""
        words = list(args)
        self.state["calls"].append(words)
        if words[:1] == ["api"]:
            code, out, err = self._api([w for w in words if w != "--include"], stdin)
            return code, ("HTTP/2.0 200 OK\r\n\r\n" + out if "--include" in words and code == 0 else out), err
        if (
            words[:1] in (["issue"], ["pr"])
            and words[1:2] == ["edit"]
            and (self.state.get("typed") or not _filed(words))
        ):
            return self._edit(words)
        if self.state.get("typed") and words[:1] in (["issue"], ["pr"]) and words[1:2] and words[1] in TYPED:
            return self._typed(words, stdin)
        if words[:2] == ["issue", "close"] and words[3:] == ["-R", self.state["repo"], "--reason", "not planned"]:
            route = f"repos/{self.state['repo']}/issues/{words[2]}"
            fields = {"state": "closed", "state_reason": "not_planned"}
            return self._api(
                ["api", "-X", "PATCH", route, *(w for f in fields.items() for w in ("-f", "=".join(f)))], None
            )
        filing = words[:4] == ["issue", "create", "-R", self.state["repo"]]
        if filing and "--body" in words:  # a release before 0.411.0 files so
            flags = list(zip(words[4::2], words[5::2], strict=True))
            named = [value for flag, value in flags if flag == "--label"]
            filed = {"title": dict(flags)["--title"], "body": dict(flags)["--body"], "labels": named}
            code, out, err = self._api(["api", f"repos/{self.state['repo']}/issues", "--input", "-"], json.dumps(filed))
            return code, json.loads(out)["html_url"] + "\n" if code == 0 else "", err
        if words[:2] == ["issue", "comment"] and words[3:4] == ["-R"] and words[5:6] == ["--body"]:
            route = f"repos/{words[4]}/issues/{words[2]}/comments"
            said = json.dumps({"body": words[6]})
            return self._api(["api", "-X", "POST", route, "--input", "-", "--jq", ".html_url"], said)
        if words[:2] == ["issue", "reopen"] and words[3:] == ["-R", self.state["repo"]]:
            route = f"repos/{self.state['repo']}/issues/{words[2]}"
            return self._api(["api", "-X", "PATCH", route, "-f", "state=open"], None)
        if words[:2] in (["issue", "create"], ["issue", "comment"]) or (
            words[:2] == ["issue", "edit"] and _filed(words)
        ):
            return self._told(words)
        if words[:2] == ["label", "create"]:
            return self._write("LABEL", words[2], {}, lambda: self.state["labels"].append(words[2]), "")
        if words[:2] == ["pr", "create"]:
            return self._pull(words[2:], stdin)
        return self._recorded(words)

    def _recorded(self, words: list[str]) -> tuple[int, str, str]:
        key = shlex.join(words)
        if key not in self.state["reads"]:
            self.state["unknown"].append(key)
            return 1, "", f"replay: the recording has no answer to: gh {key}\n"
        return 0, self.state["reads"][key], ""

    def _api(self, words: list[str], stdin: str | None) -> tuple[int, str, str]:
        route, method, jq, fields = _parsed(words, stdin)
        route = route.replace("{owner}/{repo}", self.state["repo"])
        if route == "graphql" and (found := MUTATION.search(str(fields.get("query")))):
            return self._relate(found[1], found[2], fields[found[3]], fields[found[4]])
        if route == "graphql" and str(fields.get("query")).rstrip().endswith(COUNTED):
            return 0, json.dumps({"data": self._pool(fields) | {"rateLimit": {"cost": 1}}}), ""
        if route == "graphql" and "BLOCKED_BY_ADDED_EVENT" in str(fields.get("query")):
            return 0, json.dumps({"data": {"repository": {"issue": self._links(fields)}}}), ""
        if route == "graphql" and "node(id: $id)" in str(fields.get("query")):
            return 0, json.dumps({"data": {"node": self.node(fields["id"].removeprefix("I_"))}}), ""
        credit = "fragment filed" in str(fields.get("query"))  # the credit's, which a case records itself
        if route == "graphql" and not credit and (asked := ASKED.findall(str(fields.get("query")))):
            return self._asked([(alias, f"{fields[o]}/{fields[n]}#{fields[k]}") for alias, o, n, k in asked])
        if route.startswith(f"repos/{self.state['repo']}/git/") or (route == "graphql" and _of_git(fields)):
            return self._git(route.partition("/git/")[2], method, jq, fields)
        if route == "graphql" and "viewer{login}" in re.sub(r"\s", "", str(fields.get("query"))):
            return 0, _jq({"data": {"viewer": {"login": self.state["viewer"]}}}, jq), ""
        if route == "graphql" and "rateLimit" in str(fields.get("query")):
            limit = {"cost": 1, "limit": 5000, "remaining": 4999, "used": 1, "resetAt": NOW}
            return 0, _jq({"data": {"rateLimit": limit}}, jq), ""
        query = str(fields.get("query"))
        if route == "graphql" and (asked := STATE.findall(query)):
            closed = self.state["closed"]
            states = {alias: {"state": "CLOSED" if int(n) in closed else "OPEN"} for alias, n in asked}
            return 0, _jq({"data": {"repository": states}}, jq), ""
        if route == "graphql" and "issueOrPullRequest" in query and not credit:
            item = self._item(str(fields["number"]))
            if item is not None and f"{fields['owner']}/{fields['name']}" == self.state["repo"]:
                return 0, _jq({"data": {"repository": {"issueOrPullRequest": _texts(item)}}}, jq), ""
        if route == "graphql" and "lastEditedAt" in str(fields.get("query")):
            edited = (self._item(str(fields["number"])) or {}).get("edited")
            return 0, _jq({"data": {"repository": {"issue": {"lastEditedAt": edited}}}}, jq), ""
        if REPO_LABELS.fullmatch(route) and method == "GET":
            return 0, _jq([{"name": name} for name in self.state["labels"]], jq), ""
        if (found := SUBS.fullmatch(route)) and method == "GET":
            return 0, _jq((self._item(found[1]) or {}).get("subs", []), jq), ""
        if route == "user":
            return 0, _jq({"login": self.state["viewer"]}, jq), ""
        if method == "GET" and (found := REPO.fullmatch(route)):
            seen = "private" if found[1] in self.state["private"] else "public"
            return 0, _jq({"visibility": seen, "full_name": found[1]}, jq), ""
        if (found := LABELS.fullmatch(route)) and method in ("POST", "DELETE"):
            labels = self._item(found[2], found[1])["issue"]["labels"]  # type: ignore[index]
            name = found[3] or fields["labels[]"]

            def land() -> None:
                labels[:] = [label for label in labels if label["name"] != name]
                if method == "POST":
                    labels.append({"name": name})

            return self._write(method, route, fields, land, "")
        if found := COMMENTS.fullmatch(route):
            item = self._item(found[2], found[1])
            if method == "GET" and item is not None:
                return 0, _jq(item["comments"], jq), ""
            if method == "POST" and item is not None:
                made = self._comment(found[1], found[2], str(fields["body"]))
                return self._write(method, route, fields, lambda: item["comments"].append(made), _jq(made, jq))
        elif found := REVIEWS.fullmatch(route):
            held = self.state["reviews"].setdefault(found[2], [])
            if method == "GET":
                return 0, _jq(held, jq), ""
            made = self._review(found[1], found[2], len(held), fields)
            return self._write(method, route, fields, lambda: held.append(made), _jq(made, jq))
        elif found := COMMENT.fullmatch(route):
            every = [c for item in self.state["items"].values() for c in item["comments"]]
            one = next((c for c in every if str(c["id"]) == found[2]), None)
            if one is not None and method == "GET":
                return 0, _jq(one, jq), ""
            if one is not None and method == "PATCH":
                after = {**one, "body": fields["body"], "updated_at": NOW}
                return self._write(method, route, fields, lambda: one.update(after), _jq(after, jq))
            if one is not None and method == "DELETE":
                held = next(i["comments"] for i in self.state["items"].values() if one in i["comments"])
                return self._write(method, route, fields, lambda: held.remove(one), "")
        elif (found := PULLS.fullmatch(route)) and method == "GET":
            wanted = dict(parse_qsl(found[2]))
            head, state = wanted["head"].partition(":")[2], wanted.get("state", "open")
            return 0, _jq(self._pulls(head, wanted.get("base"), state), jq), ""
        elif (found := PULL.fullmatch(route)) and "sha" in (self._item(found[2], found[1]) or _NONE)["issue"].get(
            "pull_request", {}
        ):
            pull = self._item(found[2], found[1])["issue"]  # type: ignore[index]
            ends = {"head": {"sha": pull["pull_request"]["sha"]}, "base": {"ref": pull["pull_request"]["base"]}}
            if method == "GET":
                return 0, _jq({**pull, **ends}, jq), ""
            return self._write(method, route, fields, lambda: pull.update(fields), "")
        elif (found := ITEM.fullmatch(route)) and ("/issues/" in route or self.state.get("typed")):
            item = self._item(found[2], found[1])
            if item is not None and method == "GET":
                return 0, _jq(item["issue"], jq), ""
            if item is not None and method == "PATCH":
                ended: dict[str, Any] = {"closed_at": NOW, "closed_by": {"login": self.state["viewer"]}}
                if fields.get("state") == "open":
                    ended = {"closed_at": None}
                after = {**item["issue"], **fields, **ended}
                return self._write(method, route, fields, lambda: item["issue"].update(after), _jq(after, jq))
        elif route.startswith(f"repos/{self.state['repo']}/issues?state=open&") and method == "GET":
            whose = unquote(route.partition("&creator=")[2])
            every = [item["issue"] for key, item in self.state["items"].items() if key.isdigit()]
            return 0, _jq([i for i in every if i["state"] == "open" and whose in ("", i["user"]["login"])], jq), ""
        elif route == f"repos/{self.state['repo']}/issues" and method == "POST":
            number = max((int(key) for key in self.state["items"] if key.isdigit()), default=0) + 1
            filed = self._issue(number, fields)
            new = {"issue": filed, "comments": []}
            return self._write(
                method, route, fields, lambda: self.state["items"].update({str(number): new}), _jq(filed, jq)
            )
        return self._recorded(words)

    def _told(self, words: list[str]) -> tuple[int, str, str]:
        """`gh issue create`, `edit` and `comment` with a body, kept as the REST write each stands for"""
        flags = dict(pairwise(words))
        text = Path(flags["--body-file"]).read_text(encoding="utf-8") if "--body-file" in flags else flags["--body"]
        where = f"repos/{self.state['repo']}/issues"
        if words[1] == "create":
            fields = ["title=" + flags["--title"], "body=" + text]
            code, out, err = self._api(["api", where, *(w for f in fields for w in ("-f", f))], None)
            if code == 0:
                filed = self.state["items"][str(json.loads(out)["number"])]["issue"]
                filed["labels"] = [{"name": flags["--label"]}]
                self.writes[-1]["body"]["labels"] = [flags["--label"]]
            return code, json.loads(out)["html_url"] + "\n" if code == 0 else "", err
        if words[1] == "comment":
            code, out, err = self._api(["api", f"{where}/{words[2]}/comments", "-f", f"body={text}"], None)
            return code, json.loads(out)["html_url"] + "\n" if code == 0 else "", err
        code, _, err = self._api(["api", "-X", "PATCH", f"{where}/{words[2]}", "-f", f"body={text}"], None)
        return code, "", err

    def _pool(self, fields: Mapping[str, Any]) -> dict[str, Any]:
        """The queries of the pool commands: the record with its comments, the list, or every item in full"""
        query, repo = str(fields["query"]), f"{fields['owner']}/{fields['name']}"
        nodes: dict[bool, list[dict[str, Any]]] = {True: [], False: []}
        closed: list[dict[str, Any]] = []
        for key, found in self.state["items"].items():
            issue = found["issue"]
            if key != str(issue["number"]) or repo != self.state["repo"]:
                continue
            node = self.node(f"{repo}#{key}") | {"updatedAt": issue.get("updated_at") or issue["created_at"]}
            for said in node["comments"]["nodes"]:
                said["editor"] = None
            node |= {"editor": None, "headRefOid": "a" * 40, "commits": _page([]), "closingIssuesReferences": _page([])}
            for blocker in node["blockedBy"]["nodes"]:
                blocker["closedAt"] = None
            (nodes["pull_request" in issue] if issue["state"] == "open" else closed).append(node)
        if "viewer { login }" in query:
            login = self.state["viewer"]
            records = {"issues": nodes[False], "closed": closed}
            named = {
                name: _page([n for n in found if "shipmill-pool-review" in [x["name"] for x in n["labels"]["nodes"]]])
                for name, found in records.items()
            }
            return {"viewer": {"login": login}, "repository": named}
        if "closingIssuesReferences" in query:
            return {"repository": {"pullRequests": _page(nodes[True])}}
        return {"repository": {"issues": _page(nodes[False]), "pulls": _page(nodes[True])}}

    def _links(self, fields: Mapping[str, Any]) -> dict[str, Any]:
        """Who made each wait of an issue, as its timeline names them"""
        repo = f"{fields['owner']}/{fields['name']}"
        events = [
            {"actor": {"login": by.removesuffix("[bot]"), "__typename": "Bot" if by.endswith("[bot]") else "User"}}
            | {"blockingIssue": self._end(blocker)}
            for pair, by in self.state["linked"].items()
            for item, blocker in [pair.split(" ")]
            if item == f"{repo}#{fields['number']}"
        ]
        return {"timelineItems": {"nodes": events}}

    def _asked(self, asked: list[tuple[str, str]]) -> tuple[int, str, str]:
        """Items by GraphQL, each under its alias; a missing one is GitHub's NOT_FOUND"""
        data, errors = {}, []
        for alias, ref in asked:
            repo, _, number = ref.partition("#")
            node = self.node(ref) if self._item(number, repo) else None
            private = repo in self.state["private"]
            data[alias or "repository"] = {"nameWithOwner": repo, "isPrivate": private, "issueOrPullRequest": node}
            if node is None:
                why = f"Could not resolve to an issue or pull request with the number of {number}."
                path = [alias or "repository", "issueOrPullRequest"]
                errors.append({"type": "NOT_FOUND", "path": path, "message": why})
        if errors:
            return 1, json.dumps({"data": data, "errors": errors}), f"gh: {errors[0]['message']}"
        return 0, json.dumps({"data": data}), ""

    def node(self, ref: str) -> dict[str, Any]:
        """The item as GraphQL gives it, every field the reads of a link ask for"""
        repo, _, number = ref.partition("#")
        found = self._item(number, repo)
        if found is None:
            raise Unrecorded(f"the recording has no item {ref}")
        issue = found["issue"]
        relations = {
            "blockedBy": [self._end(b) for a, b in self.state["blocked_by"] if a == ref],
            "blocking": [self._end(a) for a, b in self.state["blocked_by"] if b == ref],
            "subIssues": [self._end(b) for a, b in self.state["children"] if a == ref],
        }
        nodes = [
            _said(c) | {"databaseId": c["id"], "createdAt": c["created_at"], "lastEditedAt": None}
            for c in found["comments"]
        ]
        return {
            "__typename": "PullRequest" if "pull_request" in issue else "Issue",
            "id": f"I_{ref}",
            "number": issue["number"],
            "title": issue["title"],
            "state": issue["state"].upper(),
            "stateReason": None,
            "createdAt": issue["created_at"],
            "updatedAt": issue["created_at"],
            "lastEditedAt": None,
            **_said(issue),
            "repository": {"nameWithOwner": repo},
            "milestone": None,
            "labels": _page(issue["labels"]),
            "assignees": _page(list(issue.get("assignees", []))),
            "closedByPullRequestsReferences": _page([]),
            "comments": _page(nodes),
            **{name: _page(ends) for name, ends in relations.items()},
            "parent": next((self._end(a) for a, b in self.state["children"] if b == ref), None),
        }

    def _end(self, ref: str) -> dict[str, Any]:
        """An item as a relation of another names it"""
        repo, _, number = ref.partition("#")
        issue = (self._item(number, repo) or {}).get("issue") or {
            "state": "open",
            "title": "",
            "body": "",
            "labels": [],
        }
        told = {"state": issue["state"].upper(), "stateReason": None, "title": issue["title"], "body": issue["body"]}
        there = {"repository": {"nameWithOwner": repo}, "labels": _page(issue["labels"])}
        return {"id": f"I_{ref}", "number": int(number), **told, **there}

    def _relate(self, verb: str, kind: str, one: str, other: str) -> tuple[int, str, str]:
        """A relation's mutation; one GitHub refuses writes nothing, and gh prints the errors and exits 1"""
        name = verb + kind
        pair = [one.removeprefix("I_"), other.removeprefix("I_")]
        held = self.state["blocked_by" if kind == "BlockedBy" else "children"]
        if name in self.state["refused"]:
            error = self.state["refused"][name]
            return 1, json.dumps({"data": {name: None}, "errors": [error]}), f"gh: {error['message']}"

        def land() -> None:
            if verb == "remove":
                held.remove(pair)
                return
            held.append(pair)
            if kind == "BlockedBy":
                self.state["linked"][" ".join(pair)] = self.state["viewer"]

        done = json.dumps({"data": {name: {"issue": {"id": one}}}})
        return self._write("RELATE", name, {"issue": pair[0], "other": pair[1]}, land, done)

    def _git(self, route: str, method: str, jq: str | None, fields: dict[str, Any]) -> tuple[int, str, str]:
        """git's commits and refs; a commit's sha is its place, so two runs with the same writes agree"""
        refs, commits = self.state["refs"], self.state["commits"]
        where = f"repos/{self.state['repo']}/git/{route}"
        if route == "commits":
            sha = f"{len(commits) + 1:040x}"
            return self._write(method, where, fields, lambda: commits.update({sha: fields}), json.dumps({"sha": sha}))
        if route == "refs":
            ref = fields["ref"]
            if ref in refs:
                return 1, "", "gh: Reference already exists (HTTP 422)"
            return self._write(method, where, fields, lambda: refs.update({ref: fields["sha"]}), json.dumps(fields))
        if route.startswith("ref/"):
            ref = "refs/" + route.removeprefix("ref/")
            if ref not in refs:
                return 1, "", "gh: Not Found (HTTP 404)"
            return 0, _jq(_ref(ref, refs[ref]), jq), ""
        if route.startswith("matching-refs/"):
            prefix = "refs/" + route.removeprefix("matching-refs/").partition("?")[0]
            return 0, _jq([_ref(ref, sha) for ref, sha in refs.items() if ref.startswith(prefix)], jq), ""
        if "updateRefs" in fields["query"]:
            moves = fields["variables"]["input"]["refUpdates"]
            if any(refs.get(m["name"]) != m["beforeOid"] for m in moves):
                return 1, "", "gh: Something went wrong while executing your query"

            def land() -> None:
                refs.update({m["name"]: m["afterOid"] for m in moves})
                for ref in [ref for ref, sha in refs.items() if sha == "0" * 40]:
                    del refs[ref]

            return self._write("MOVE", "updateRefs", {"refUpdates": moves}, land, '{"data": {"updateRefs": {}}}')
        asked = {alias: commits.get(sha) for alias, sha in OBJECT.findall(fields["query"])}
        found = {alias: commit and {"message": commit["message"]} for alias, commit in asked.items()}
        return 0, json.dumps({"data": {"repository": found or {"id": "R_1"}}}), ""

    def _edit(self, words: list[str]) -> tuple[int, str, str]:
        """`gh issue|pr edit <n>` with labels, or a pull request's body, kept as the route that sets it"""
        item = self._item(words[2])
        flags = dict(zip(words[3::2], words[4::2], strict=False))
        target = flags.pop("-R", None)
        if item is not None and target is None:
            return self._typed(words, None)
        if words[0] == "pr" and set(flags) == {"--body"}:
            fields = json.dumps({"body": flags["--body"]})
            return self._api(["api", f"repos/{target}/pulls/{words[2]}", "-X", "PATCH", "--input", "-"], fields)
        if item is None or target != self.state["repo"] or not set(flags) <= {"--add-label", "--remove-label"}:
            return self._recorded(words)
        labels = item["issue"]["labels"]

        def land() -> None:
            labels[:] = [label for label in labels if label["name"] != flags.get("--remove-label")]
            labels.extend({"name": name} for name in flags.get("--add-label", "").split(",") if name)

        return self._write("EDIT", f"{words[0]} {words[2]}", flags, land, "")

    def _pulls(self, head: str, base: str | None, state: str = "open") -> list[dict[str, Any]]:
        """The pull requests of a head and a base, any base when None, as the pulls route gives them"""
        every = [item["issue"] for item in self.state["items"].values() if "pull_request" in item["issue"]]
        ends = [(p, p["pull_request"]) for p in every if p["state"] == state]
        return [p for p, at in ends if at.get("head") == head and base in (None, at.get("base"))]

    def _pull(self, words: list[str], stdin: str | None) -> tuple[int, str, str]:
        """`gh pr create`, its body in the call, in a file or on stdin; the write is kept as what it opens"""
        given: dict[str, Any] = {"labels": [], "draft": False}
        rest = iter(words)
        for word in rest:
            if word == "--draft":
                given["draft"] = True
            elif word == "--label":
                given["labels"].append(next(rest))
            elif word == "--body-file":
                path = next(rest)
                given["body"] = (stdin or "") if path == "-" else Path(path).read_text(encoding="utf-8")
            elif word in ("-R", "--head", "--base", "--title", "--body"):
                given[word.strip("-")] = next(rest)
            else:
                return self._recorded(["pr", "create", *words])
        if given.pop("R") != self.state["repo"]:
            return self._recorded(["pr", "create", *words])
        number = max(map(int, self.state["items"]), default=0) + 1
        pull = self._issue(number, given) | {"html_url": f"https://github.com/{self.state['repo']}/pull/{number}"}
        pull["pull_request"] = {"head": given["head"], "base": given["base"]}
        if self._pulls(given["head"], given["base"]):
            return 1, "", f'a pull request for branch "{given["head"]}" into branch "{given["base"]}" already exists'
        held = {str(number): {"issue": pull, "comments": []}}
        return self._write("CREATE", "pulls", given, lambda: self.state["items"].update(held), pull["html_url"] + "\n")

    def _typed(self, words: list[str], stdin: str | None) -> tuple[int, str, str]:
        """A write in gh's own words, kept as given, with what gh fed it: a comment, a create, a close, a
        reopen or a review. It answers with the URL gh prints; the item is left as it was"""
        named = next((w for w in words[2:] if w.isdigit() or w.startswith("https://github.com/")), "")
        number = named.rpartition("/")[2] or str(max(map(int, self.state["items"]), default=0) + 1)
        page = f"https://github.com/{self.state['repo']}/issues/{number}"
        out = f"{page}#issuecomment-{NEW_ID}\n" if words[1] == "comment" else f"{page}\n" if not named else ""
        return self._write("GH", " ".join(words[:2]), {"words": words, "stdin": stdin}, lambda: None, out)

    def _write(self, method: str, target: str, body: Any, land: Any, out: str) -> tuple[int, str, str]:
        broken = self.state["fail"].pop(str(len(self.writes)), None)
        self.writes.append({"method": method, "target": target, "body": body, "landed": broken is None})
        if broken is None or broken.get("landed"):
            land()
        return (0, out, "") if broken is None else (1, "", broken["stderr"])

    def _item(self, number: str, repo: str | None = None) -> dict[str, Any] | None:
        key = number if repo in (None, self.state["repo"]) else f"{repo}#{number}"
        return self.state["items"].get(key)  # type: ignore[no-any-return]

    def _comment(self, repo: str, number: str, body: str) -> dict[str, Any]:
        id_ = NEW_ID + sum(c["id"] >= NEW_ID for item in self.state["items"].values() for c in item["comments"])
        viewer = self.state["viewer"]
        return {
            "id": id_,
            "user": {"login": viewer, "type": "Bot" if viewer.endswith("[bot]") else "User"},
            "author_association": "NONE",
            "body": body,
            "created_at": NOW,
            "updated_at": NOW,
            "html_url": f"https://github.com/{repo}/issues/{number}#issuecomment-{id_}",
        }

    def _review(self, repo: str, number: str, before: int, fields: dict[str, Any]) -> dict[str, Any]:
        id_ = NEW_ID + before
        return {
            "id": id_,
            "user": {"login": self.state["viewer"]},
            "commit_id": fields["commit_id"],
            "body": fields["body"],
            "html_url": f"https://github.com/{repo}/pull/{number}#pullrequestreview-{id_}",
        }

    def _issue(self, number: int, fields: dict[str, Any]) -> dict[str, Any]:
        viewer = self.state["viewer"]
        return {
            "number": number,
            "state": "open",
            "title": fields["title"],
            "body": fields.get("body", ""),
            "labels": [{"name": name} for name in fields.get("labels", [])],
            "user": {"login": viewer, "type": "Bot" if viewer.endswith("[bot]") else "User"},
            "author_association": "NONE",
            "created_at": NOW,
            "html_url": f"https://github.com/{self.state['repo']}/issues/{number}",
        }

    def install(self, folder: Path) -> Path:
        """A `gh` in folder/bin that answers from folder/state.json, where every call is kept; the
        bin folder, to be put first on `PATH`"""
        (folder / "bin").mkdir(parents=True)
        self.save(folder)
        gh = folder / "bin" / "gh"
        here, state = shlex.quote(str(Path(__file__).resolve())), shlex.quote(str(folder / "state.json"))
        gh.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -I {here} {state} "$@"\n', encoding="utf-8")
        gh.chmod(0o755)
        return gh.parent

    def save(self, folder: Path) -> None:
        (folder / "state.json").write_text(json.dumps(self.state, indent=1), encoding="utf-8")


def _filed(words: Sequence[str]) -> bool:
    """Whether a gh call carries a body"""
    return "--body-file" in words or "--body" in words


def _texts(item: Mapping[str, Any]) -> dict[str, Any]:
    """An item as GraphQL gives its texts, on one page, from what REST gave: a comment updated since it
    was made reads as edited then"""
    issue = item["issue"]
    nodes = [{**_text(c), "databaseId": c["id"]} for c in item["comments"]]
    comments = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": nodes}
    people = {} if "pull_request" in issue else {"assignees": {"nodes": issue.get("assignees", [])}}
    return {**_text(issue), "comments": comments, **people}


def _text(text: Mapping[str, Any]) -> dict[str, Any]:
    updated = text.get("updated_at") if "id" in text else None  # an issue's is any change of it
    return {
        "body": text["body"],
        "createdAt": text["created_at"],
        "lastEditedAt": None if updated == text["created_at"] else updated,
        "author": {"__typename": text["user"]["type"], "login": text["user"]["login"].removesuffix("[bot]")},
        "authorAssociation": text["author_association"],
    }


def differences(kept: Sequence[Mapping[str, Any]], now: Sequence[Mapping[str, Any]]) -> list[str]:
    """How the writes of a run differ from the ones kept, in order: a method, a target or a body field"""
    found = [
        f"write {at}: {name} is {new.get(name)!r}, was {old.get(name)!r}"
        for at, (old, new) in enumerate(zip(kept, now, strict=False))
        for name in ("method", "target", "body")
        if old.get(name) != new.get(name)
    ]
    if len(kept) != len(now):
        found.append(f"{len(now)} writes, were {len(kept)}")
    return found


def recorded(repo: str, number: int, until: int | None = None) -> dict[str, Any]:
    """A public item and its comments as REST gives them now, the fields an operation reads alone: two
    reads or more of GitHub, no write. until cuts the thread after that comment"""
    issue = _live(f"repos/{repo}/issues/{number}")
    comments = _live(f"repos/{repo}/issues/{number}/comments?per_page=100")
    if until is not None:
        comments = comments[: [c["id"] for c in comments].index(until) + 1]
    kept = ("number", "state", "title", "body", "labels", "user", "author_association", "created_at", "pull_request")
    return {
        "issue": {name: _slim(issue[name]) for name in kept if name in issue},
        "comments": [{name: _slim(c[name]) for name in COMMENT_FIELDS} for c in comments],
    }


COMMENT_FIELDS = ("id", "user", "author_association", "body", "created_at", "updated_at", "html_url")


def _live(route: str) -> Any:
    ran = subprocess.run(["gh", "api", "--paginate", route], capture_output=True, text=True, check=True)
    return json.loads(ran.stdout)


def _slim(value: Any) -> Any:
    if isinstance(value, list):
        return [{"name": label["name"]} for label in value]
    if isinstance(value, dict):
        return {name: value[name] for name in ("login", "type") if name in value}
    return value


def _parsed(words: list[str], stdin: str | None) -> tuple[str, str, str | None, dict[str, Any]]:
    """A `gh api` call's route, method, `--jq` and fields, as gh reads them"""
    route, method, jq, fields = "", None, None, {}
    rest = iter(words[1:])
    for word in rest:
        if word in ("-X", "--method"):
            method = next(rest)
        elif word in ("--jq", "-q"):
            jq = next(rest)
        elif word in ("-H", "--header", "--hostname"):
            next(rest)
        elif word in ("-f", "-F", "--field", "--raw-field"):
            name, _, value = next(rest).partition("=")
            from_file = word in ("-F", "--field") and value.startswith("@")
            fields[name] = Path(value[1:]).read_text(encoding="utf-8") if from_file else value
        elif word == "--input":
            path = next(rest)
            fields |= json.loads((stdin or "") if path == "-" else Path(path).read_text(encoding="utf-8"))
        elif not word.startswith("-"):
            route = word
    given = method or ("POST" if fields and route != "graphql" else "GET")
    return route, given, jq, fields


def _of_git(fields: Mapping[str, Any]) -> bool:
    query = str(fields.get("query"))
    return "updateRefs" in query or "object(oid" in query or "{ id }" in query


def _said(text: Mapping[str, Any]) -> dict[str, Any]:
    """A body or a comment's text and author, as GraphQL gives them"""
    login = text["user"]["login"]
    kind = "Bot" if login.endswith("[bot]") else "User"
    author = {"__typename": kind, "login": login.removesuffix("[bot]")}
    return {"body": text["body"], "author": author, "authorAssociation": text["author_association"]}


def _page(nodes: list[dict[str, Any]]) -> dict[str, Any]:
    ends = {"hasNextPage": False, "endCursor": None, "hasPreviousPage": False, "startCursor": None}
    return {"pageInfo": ends, "nodes": nodes}


def _ref(ref: str, sha: str) -> dict[str, Any]:
    return {"ref": ref, "object": {"sha": sha, "type": "commit"}}


def _uncalled(value: Any) -> Any:
    if isinstance(value, list):
        return [_uncalled(one) for one in value]
    return CALL.sub("", value).rstrip() if isinstance(value, str) else value


def _jq(value: Any, program: str | None) -> str:
    if program is None:
        return json.dumps(value)
    ran = subprocess.run(["jq", "-r", "-c", program], input=json.dumps(value), capture_output=True, text=True)
    if ran.returncode != 0:
        raise Unrecorded(f"jq refused {program!r}: {ran.stderr}")
    return ran.stdout


def main(state: str, *args: str) -> int:
    """gh on `PATH`: one call answered, and the state written back"""
    path = Path(state)
    replay = Replay.of(path)
    reads_stdin = any(arg == "-" or arg.endswith("=@-") for arg in args)
    code, out, err = replay.answer(args, sys.stdin.read() if reads_stdin else None)
    replay.save(path.parent)
    sys.stdout.write(out)
    sys.stderr.write(err)
    return code


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
