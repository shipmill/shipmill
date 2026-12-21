"""chains.py link: a dependency written as GitHub's native relation, and where the forge refuses it
recorded where only shipmill writes (S-160-23): the `item depends=` pair of shipmill's own issue, or
the App's waits-on comment, through `shipmill wait`, on a person's"""

import ast
import functools
import importlib.util
import inspect
import itertools
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill import command_marks, item_marks
from shipmill.agent_marker import marked
from shipmill.model import ItemRef
from shipmill.scripts import chains

from . import items
from .in_process import script_run

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "github-issue-triage" / "scripts"


@pytest.fixture(scope="module")
def ch() -> ModuleType:
    sys.path.insert(0, str(SCRIPTS))  # chains imports triage_state, as when run from its folder
    try:
        spec = importlib.util.spec_from_file_location("chains", SCRIPTS / "chains.py")
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(SCRIPTS))
    return module


# The body edit as the fake forge records it: REST's PATCH, never a GraphQL mutation (spec
# 050), classed with the writes as the mutations are
EDIT = "rest mutation: PATCH repos/<owner>/<repo>/issues/<n>"
COMMENT = "rest mutation: POST repos/<owner>/<repo>/issues/<n>/comments"
# S-160-23: a waits-on comment through `shipmill wait`, and unlink's delete of one
WAIT = "shipmill wait <n> -R <repo> --on <M> --why <why>"
DELETE = "rest mutation: DELETE repos/<owner>/<repo>/issues/comments/<id>"
# spec 126: the text-wait label's write, REST's POST or DELETE on the issue's labels
LABEL = "rest mutation: POST or DELETE repos/<owner>/<repo>/issues/<n>/labels"


def edited(variables: dict[str, Any]) -> str:
    """The body an EDIT sets: given, or read byte for byte from its file while the edit runs"""
    if "body" in variables:
        return str(variables["body"])
    return Path(variables["file"]).read_text(encoding="utf-8", newline="")


def error(message: str, kind: str | None = None) -> dict[str, Any]:
    return {"message": message, **({"type": kind} if kind else {})}


class Forge:
    """A fake GitHub behind the GraphQL runner: issues, the native relations between them,
    and what it refuses. Every call is recorded"""

    def __init__(self, ch: ModuleType) -> None:
        self.ch = ch
        self.issues: dict[tuple[str, str, int], dict[str, str]] = {}
        self.blocked: set[tuple[str, str]] = set()  # (issue id, blocking issue id)
        self.parents: dict[str, str] = {}  # child id: parent id
        self.refuse_read: str | None = None  # the forge has no relation fields
        self.refuse_write: str | None = None  # the forge refuses the mutation
        self.rate_limited = False
        # ("read" or "write", the error) any relation query or mutation gets
        self.relation_error: tuple[str, dict[str, Any]] | None = None
        self.page = 100
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.comments: list[tuple[str, str]] = []  # (ref, body) unlink posted
        self.carried: dict[str, set[str]] = {}  # issue id: its label names
        self.threads: dict[str, list[dict[str, Any]]] = {}  # a pull request's ref: its comments (S-160-23)
        self.ids = itertools.count()  # each comment's databaseId, never one again after a delete

    def wait(self, ref: str, on: str, *, login: str = "shipmill", association: str = "NONE") -> None:
        """A comment the waits-on pair naming on opens, posted on the pull request ref as `shipmill
        wait` and link post it, by login (shipmill's App, unless a test names another)"""
        repo = ref.partition("#")[0]
        pair = command_marks.wait_pair(command_marks.WaitMark(ItemRef.parse(on, home=repo)), repo)
        self.said(ref, marked(pair), login=login, association=association)

    def said(self, ref: str, body: str, *, login: str = "shipmill", association: str = "NONE") -> None:
        nodes = self.threads.setdefault(ref, [])
        bot = association == "NONE"
        nodes.append(
            {
                "databaseId": 700 + next(self.ids),
                "body": body,
                "createdAt": "2026-01-02T00:00:00Z",
                "lastEditedAt": None,
                "author": {"__typename": "Bot" if bot else "User", "login": login},
                "authorAssociation": association,
            }
        )

    def pull(self, found: dict[str, str]) -> dict[str, Any]:
        """An item's fields pull_depends and item_depends read (S-160-23): its body, as its author (alice,
        an OWNER, unless add named another) wrote it, and its comments"""
        number = int(found["ref"].partition("#")[2])
        login, typename, association = found.get("author", "alice User OWNER").split(" ")
        author = {"author": {"__typename": typename, "login": login}, "authorAssociation": association}
        times = {"createdAt": "2026-01-01T00:00:00Z", "lastEditedAt": None}
        comments = {"comments": {"nodes": list(self.threads.get(found["ref"], []))}}
        return {"number": number, "body": found["body"]} | author | times | comments

    def add(
        self,
        ref: str,
        body: str = "",
        kind: str = "Issue",
        state: str = "OPEN",
        labels: tuple[str, ...] = (),
        author: tuple[str, str, str] = ("alice", "User", "OWNER"),
    ) -> str:
        """An item, its body by author (login, __typename, authorAssociation)"""
        repo, _, number = ref.partition("#")
        owner, _, name = repo.partition("/")
        node_id = f"I_{ref}"
        found = {"id": node_id, "body": body, "type": kind, "ref": ref, "state": state, "author": " ".join(author)}
        self.issues[(owner.lower(), name.lower(), int(number))] = found
        self.carried[node_id] = set(labels)
        return node_id

    def write_label(self, ref: Any, name: str, add: bool) -> None:
        """chains.py's Label: the text-wait label set through REST"""
        response = self(LABEL, {"ref": (*ref.repo.split("/"), ref.number), "name": name, "add": add})
        assert not response.get("errors"), response

    def labelled(self, ref: str) -> set[str]:
        return self.carried[f"I_{ref}"]

    def related(self, node_id: str, states: bool = True) -> dict[str, Any]:
        found = next(i for i in self.issues.values() if i["id"] == node_id)
        repo, _, number = found["ref"].partition("#")
        node: dict[str, Any] = {"number": int(number), "repository": {"nameWithOwner": repo}}
        return node | ({"state": found["state"], "stateReason": None} if states else {})

    def item(self, found: dict[str, str], native: bool) -> dict[str, Any]:
        """An item as chains.py's walk (show's query) reads it"""
        repo, _, number = found["ref"].partition("#")
        base = {"__typename": found["type"], "number": int(number), "title": "t", "state": found["state"]}
        base["repository"] = {"nameWithOwner": repo}
        if found["type"] != "Issue":  # a pull request: what it depends on holds it (S-160-23)
            return base | self.pull(found)
        none = {"pageInfo": {"hasNextPage": False}, "nodes": []}
        fields = base | self.pull(found) | {"stateReason": None, "labels": none, "assignees": none}
        fields |= {"updatedAt": "2026-01-01T00:00:00Z", "milestone": None, "closedByPullRequestsReferences": none}
        if not native:
            return fields

        def linked(ids: list[str], states: bool = True) -> dict[str, Any]:
            return {"pageInfo": {"hasNextPage": False}, "nodes": [self.related(i, states) for i in sorted(ids)]}

        me = found["id"]
        parent = self.parents.get(me)
        return fields | {
            "blockedBy": linked([b for a, b in self.blocked if a == me]),
            "subIssues": linked([c for c, p in self.parents.items() if p == me]),
            "blocking": linked([a for a, b in self.blocked if b == me], states=False),
            "parent": self.related(parent, states=False) if parent else None,
        }

    def items(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        """show's item query, which link's cycle walk reads with"""
        count = sum(1 for k in variables if k.startswith("o"))
        native = query == self.ch.items_query(count)
        assert native or query == self.ch.items_query(count, native=False), f"unexpected query {query}"
        if native and self.refuse_read:
            undefined = {"code": "undefinedField", "typeName": "Issue", "fieldName": "blockedBy"}
            return {"errors": [{**error(self.refuse_read), "extensions": undefined}]}
        data: dict[str, Any] = {}
        errors = []
        for i in range(count):
            asked = (str(variables[f"o{i}"]).lower(), str(variables[f"n{i}"]).lower(), variables[f"k{i}"])
            found = self.issues.get(asked)
            if found is None:
                data[f"i{i}"] = None
                errors.append({"type": "NOT_FOUND", "path": [f"i{i}"], "message": "Could not resolve"})
            else:
                data[f"i{i}"] = {"issueOrPullRequest": self.item(found, native)}
        return {"data": data, **({"errors": errors} if errors else {})}

    def body(self, ref: str) -> str:
        return next(i["body"] for i in self.issues.values() if i["id"] == f"I_{ref}")

    def writes(self) -> list[str]:
        mutations = {self.ch.ADD_BLOCKED_BY: "addBlockedBy", self.ch.ADD_SUB_ISSUE: "addSubIssue"}
        mutations |= {self.ch.REMOVE_BLOCKED_BY: "removeBlockedBy", self.ch.REMOVE_SUB_ISSUE: "removeSubIssue"}
        mutations[EDIT] = "PATCH"
        mutations[COMMENT] = "comment"
        mutations[WAIT] = "wait"
        mutations[DELETE] = "delete"
        return [
            ("+" if v["add"] else "-") + v["name"] if q == LABEL else mutations[q]
            for q, v in self.calls
            if q in mutations or q == LABEL
        ]

    def edit(self, ref: Any, body: str) -> None:
        """chains.py's Edit: the body set through REST"""
        response = self(EDIT, {"ref": (*ref.repo.split("/"), ref.number), "body": body})
        assert not response.get("errors"), response

    def comment(self, ref: Any, body: str) -> None:
        """chains.py's Comment: unlink's comment, through REST; on a pull request, in its thread"""
        self.calls.append((COMMENT, {"ref": str(ref), "body": body}))
        self.comments.append((str(ref), body))
        owner, _, name = ref.repo.partition("/")
        if self.issues[(owner.lower(), name.lower(), ref.number)]["type"] != "Issue":
            self.said(str(ref), body)

    def post_wait(self, ref: Any, on: Any, why: str) -> None:
        """chains.py's Wait: `shipmill wait`, whose comment the waits-on pair naming on opens, by
        the App"""
        self.calls.append((WAIT, {"ref": str(ref), "on": str(on), "why": why}))
        self.wait(str(ref), str(on))

    def delete(self, ref: Any, comment_id: int) -> None:
        """chains.py's Delete: a comment on ref's thread deleted through REST (S-160-23)"""
        self.calls.append((DELETE, {"ref": str(ref), "id": comment_id}))
        nodes = self.threads[str(ref)]
        assert any(n["databaseId"] == comment_id for n in nodes), comment_id
        self.threads[str(ref)] = [n for n in nodes if n["databaseId"] != comment_id]

    def __call__(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((query, variables))
        ch = self.ch
        if self.rate_limited:
            return {"errors": [error("API rate limit exceeded", "RATE_LIMITED")]}
        if query == ch.RESOLVE:
            key = (str(variables["owner"]).lower(), str(variables["name"]).lower(), variables["number"])
            found = self.issues.get(key)
            if found is None:
                missing = f"Could not resolve to an issue or pull request with the number of {variables['number']}."
                return {"data": {"repository": {"issueOrPullRequest": None}}, "errors": [error(missing, "NOT_FOUND")]}
            node: dict[str, Any] = {"__typename": found["type"], "id": found["id"]} | self.pull(found)
            if found["type"] == "Issue":
                node["labels"] = {"nodes": [{"name": n} for n in sorted(self.carried[found["id"]])]}
            return {"data": {"repository": {"issueOrPullRequest": node}}}
        if query == EDIT:
            owner, name, number = variables["ref"]
            self.issues[(owner.lower(), name.lower(), number)]["body"] = edited(variables)
            return {"data": {}}
        if query == LABEL:
            owner, name, number = variables["ref"]
            held = self.carried[self.issues[(owner.lower(), name.lower(), number)]["id"]]
            if variables["add"]:
                held.add(variables["name"])
            elif variables["name"] in held:
                held.remove(variables["name"])
            else:  # GitHub's DELETE of a label the issue doesn't carry
                return {"errors": [error("Label does not exist", "NOT_FOUND")]}
            return {"data": {}}
        reads = (ch.BLOCKED_BY, ch.BLOCKERS, ch.PARENT)
        writes = (ch.ADD_BLOCKED_BY, ch.ADD_SUB_ISSUE, ch.REMOVE_BLOCKED_BY, ch.REMOVE_SUB_ISSUE)
        if self.relation_error and query in {"read": reads, "write": writes}[self.relation_error[0]]:
            return {"data": None, "errors": [self.relation_error[1]]}
        if query in reads and self.refuse_read:
            # GitHub's shape for a field its schema doesn't have
            field = "parent" if query == ch.PARENT else "blockedBy"
            undefined = {"code": "undefinedField", "typeName": "Issue", "fieldName": field}
            return {"errors": [{**error(self.refuse_read), "extensions": undefined}]}
        if query in (ch.BLOCKED_BY, ch.BLOCKERS):
            ids = sorted(b for a, b in self.blocked if a == variables["id"])
            start = int(variables.get("cursor") or 0)
            end = start + self.page
            more = end < len(ids)
            info = {"hasNextPage": more, "endCursor": str(end) if more else None}
            if query == ch.BLOCKED_BY:
                nodes = [{"id": i} for i in ids[start:end]]
            else:
                nodes = [self.related(i, states=False) for i in ids[start:end]]
            return {"data": {"node": {"blockedBy": {"pageInfo": info, "nodes": nodes}}}}
        if query == ch.PARENT:
            parent = self.parents.get(str(variables["id"]))
            return {"data": {"node": {"parent": {"id": parent} if parent else None}}}
        if query in writes and self.refuse_write:
            return {"data": None, "errors": [error(self.refuse_write, "UNPROCESSABLE")]}
        if query == ch.ADD_BLOCKED_BY:
            self.blocked.add((str(variables["issue"]), str(variables["blocking"])))
            return {"data": {"addBlockedBy": {"issue": {"id": variables["issue"]}}}}
        if query == ch.ADD_SUB_ISSUE:
            self.parents[str(variables["sub"])] = str(variables["issue"])
            return {"data": {"addSubIssue": {"issue": {"id": variables["issue"]}}}}
        if query == ch.REMOVE_BLOCKED_BY:
            self.blocked.discard((str(variables["issue"]), str(variables["blocking"])))
            return {"data": {"removeBlockedBy": {"issue": {"id": variables["issue"]}}}}
        if query == ch.REMOVE_SUB_ISSUE:
            self.parents.pop(str(variables["sub"]), None)
            return {"data": {"removeSubIssue": {"issue": {"id": variables["issue"]}}}}
        return self.items(query, variables)


@pytest.fixture
def forge(ch: ModuleType) -> Forge:
    return Forge(ch)


def link(ch: ModuleType, forge: Forge, *argv: str) -> int:
    result: int = ch.main(
        ["link", *argv],
        run=forge,
        write=forge,
        edit=forge.edit,
        comment=forge.comment,
        label=forge.write_label,
        wait=forge.post_wait,
        delete=forge.delete,
    )
    return result


def test_s017_6_blocked_by_writes_the_relation_alone_and_again_changes_nothing(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    a = forge.add("o/r#5", "Build the page.\n")
    b = forge.add("o/r#4")
    assert link(ch, forge, "o/r#5", "--blocked-by", "o/r#4") == 0
    assert (a, b) in forge.blocked
    assert forge.body("o/r#5") == "Build the page.\n"  # S-160-23: the relation is the link, no line
    out = capsys.readouterr().out
    assert "linked: o/r#5 is blocked by o/r#4" in out and "added to" not in out

    forge.calls.clear()
    assert link(ch, forge, "o/r#5", "--blocked-by", "o/r#4") == 0
    assert forge.writes() == []
    assert capsys.readouterr().out.strip() == "already linked"


def test_s017_6_the_body_is_kept_byte_for_byte(ch: ModuleType, forge: Forge) -> None:
    """S-160-23: a refused link on shipmill's own issue writes its pair, the rest of the body
    byte for byte: taking the ref off again gives the body back"""
    for text in ("", "Text without a newline", "Windows\r\nlines  \r\n", "Ends blank\n\n"):
        # a marked body with no pair: one is inserted on top (with no text the agent line opens it)
        for body in (items.body(text, builds="docs/specs/001-page.md"), *([marked(text)] if text else [])):
            forge = Forge(ch)
            forge.refuse_write = "Issues must belong to the same owner"
            forge.add("o/r#5", body)
            forge.add("x/y#4")
            assert link(ch, forge, "o/r#5", "--blocked-by", "x/y#4") == 0
            assert item_marks.depends(forge.body("o/r#5"), "o/r") == (ItemRef("x/y", 4),)
            assert item_marks.with_depends(forge.body("o/r#5"), "o/r", ()) == body


def test_s017_6_a_relation_in_place_is_already_linked_and_a_line_is_no_link(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    # The relation is there (set in the UI): nothing is written
    a = forge.add("o/r#5", "Body")
    b = forge.add("o/r#4")
    forge.blocked.add((a, b))
    assert link(ch, forge, "o/r#5", "--blocked-by", "o/r#4") == 0
    assert forge.writes() == []
    assert capsys.readouterr().out.strip() == "already linked"

    # A Depends on line names it, the relation isn't there: the relation is added (S-160-23)
    forge = Forge(ch)
    forge.add("o/r#5", "Depends on #4 and #9\n")
    forge.add("O/R#4")
    assert link(ch, forge, "o/r#5", "--blocked-by", "o/r#4") == 0
    assert forge.writes() == ["addBlockedBy"]
    assert forge.body("o/r#5") == "Depends on #4 and #9\n"
    out = capsys.readouterr().out
    assert "linked: o/r#5 is blocked by o/r#4" in out and "added to" not in out


def test_s017_6_a_plain_number_of_another_repo_or_a_pair_pasted_by_a_person_does_not_count(
    ch: ModuleType, forge: Forge
) -> None:
    forge.refuse_write = "Issues must belong to the same owner"
    pasted = items.body("See other/r#4 too", depends=("#4",))  # #4 is o/r's own
    forge.add("o/r#5", pasted)
    forge.add("other/r#4")
    assert link(ch, forge, "o/r#5", "--blocked-by", "other/r#4") == 0
    assert item_marks.depends(forge.body("o/r#5"), "o/r") == (ItemRef("o/r", 4), ItemRef("other/r", 4))


def test_s017_6_blocked_by_is_paged(ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]) -> None:
    forge.page = 2
    a = forge.add("o/r#5", "Depends on o/r#4")
    b = forge.add("o/r#4")
    for n in range(10, 15):
        forge.blocked.add((a, forge.add(f"o/r#{n}")))
    forge.blocked.add((a, b))
    assert link(ch, forge, "o/r#5", "--blocked-by", "o/r#4") == 0
    assert forge.writes() == []
    assert capsys.readouterr().out.strip() == "already linked"


def test_s017_7_child_adds_a_sub_issue_alone(ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]) -> None:
    p = forge.add("o/r#1", "The feature\n")
    c = forge.add("o/other#2")
    assert link(ch, forge, "o/r#1", "--child", "o/other#2") == 0
    assert forge.parents[c] == p
    assert forge.body("o/r#1") == "The feature\n"  # S-160-23: the sub-issue is the link
    assert "linked: o/other#2 is a sub-issue of o/r#1" in capsys.readouterr().out

    assert link(ch, forge, "o/r#1", "--child", "o/other#2") == 0
    assert capsys.readouterr().out.strip() == "already linked"


def test_s017_8_a_forge_without_the_relation_still_gets_the_record(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.refuse_read = "Field 'blockedBy' doesn't exist on type 'Issue'\nmore detail"
    forge.add("o/r#5", "Body\n")
    forge.add("o/r#4")
    assert link(ch, forge, "o/r#5", "--blocked-by", "o/r#4") == 0
    assert forge.writes() == ["wait", "+text-wait"]  # S-160-23: the App's waits-on comment on a person's issue
    assert forge.body("o/r#5") == "Body\n"
    out = capsys.readouterr().out
    assert "text only: Field 'blockedBy' doesn't exist on type 'Issue'\n" in out + "\n"
    assert "more detail" not in out and "already linked" not in out


def test_s017_8_a_refused_cross_owner_link_still_gets_the_record(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.refuse_write = "Issues must belong to the same owner"
    forge.add("o/r#1", items.body("The feature"))
    forge.add("someone/else#2")
    assert link(ch, forge, "o/r#1", "--blocked-by", "someone/else#2") == 0
    assert forge.blocked == set()
    assert item_marks.depends(forge.body("o/r#1"), "o/r") == (ItemRef("someone/else", 2),)
    assert "text only: Issues must belong to the same owner" in capsys.readouterr().out

    # Again: the pair holds it, the forge still refuses; nothing is written twice
    forge.calls.clear()
    assert link(ch, forge, "o/r#1", "--blocked-by", "someone/else#2") == 0
    assert forge.writes() == ["addBlockedBy"]
    assert capsys.readouterr().out.strip() == "text only: Issues must belong to the same owner"


def test_s017_8_s160_23_a_refused_child_link_exits_2_with_no_record(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    """#3037 F-6: a parent is its sub-issue relation alone, so a refused --child writes no wait
    (no pair, no `shipmill wait`, no text-wait) and names --blocked-by for one"""
    forge.refuse_write = "Issues must belong to the same owner"
    forge.add("o/r#1", items.body("The feature"))
    forge.add("someone/else#2")
    with pytest.raises(SystemExit) as exit_:
        link(ch, forge, "o/r#1", "--child", "someone/else#2")
    assert exit_.value.code == 2
    err = capsys.readouterr().err
    assert "the forge refused the sub-issue relation" in err and "--blocked-by someone/else#2" in err
    assert forge.writes() == ["addSubIssue"] and forge.body("o/r#1") == items.body("The feature")


@pytest.mark.parametrize(
    ("argv", "named"),
    [
        (["o/r5", "--blocked-by", "o/r#4"], "'o/r5'"),
        (["o/r#5", "--blocked-by", "#4"], "'#4'"),
        (["o/r#5", "--child", "o/r#0"], "'o/r#0'"),
        (["o/r#5", "--blocked-by", "o/r#404"], "no issue o/r#404"),
        (["o/r#5", "--blocked-by", "o/r#7"], "o/r#7 is a pull request"),
        (["o/r#7", "--child", "o/r#4"], "o/r#7 is a pull request"),
        (["o/r#5", "--blocked-by", "O/R#5"], "o/r#5 can't be linked to itself"),
        (["o/r#5", "--child", "o/r#5"], "o/r#5 can't be linked to itself"),
    ],
)
def test_s017_9_bad_references_exit_2_naming_them_before_any_write(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str], argv: list[str], named: str
) -> None:
    forge.add("o/r#5", "Body")
    forge.add("o/r#4")
    forge.add("o/r#7", kind="PullRequest")
    with pytest.raises(SystemExit) as exit_:
        link(ch, forge, *argv)
    assert exit_.value.code == 2
    assert named in capsys.readouterr().err
    assert forge.writes() == []
    assert forge.body("o/r#5") == "Body"


def test_a_rate_limit_is_a_gh_failure_not_a_refusal(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.add("o/r#5")
    forge.add("o/r#4")
    forge.rate_limited = True
    with pytest.raises(SystemExit) as exit_:
        link(ch, forge, "o/r#5", "--blocked-by", "o/r#4")
    assert exit_.value.code == 2
    assert "rate limit" in capsys.readouterr().err
    assert forge.writes() == []


TIMEOUT = error("Something went wrong while executing your query. This may be the result of a timeout")
NOT_FOUND = error("Could not resolve to a node with the global id of 'I_o/r#4'", "NOT_FOUND")
INTERNAL = error("Internal server error", "INTERNAL")


@pytest.mark.parametrize(
    ("on", "failure", "how"),
    [
        ("read", TIMEOUT, "--blocked-by"),
        ("read", NOT_FOUND, "--blocked-by"),
        ("read", INTERNAL, "--blocked-by"),
        ("write", TIMEOUT, "--blocked-by"),
        ("write", INTERNAL, "--blocked-by"),
        ("write", NOT_FOUND, "--child"),  # a sub-issue's write is as before (#2477)
    ],
)
def test_a_transient_error_on_the_relation_is_a_gh_failure_not_a_refusal(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str], failure: dict[str, Any], on: str, how: str
) -> None:
    # Only the forge refusing the relation goes text only; a timeout or an internal error
    # exits 2 with nothing written, so a rerun adds both halves. NOT_FOUND on a blocked-by
    # write is the writing token not reading the other issue, a refusal (S-126-20)
    forge.add("o/r#5", "Body")
    forge.add("o/r#4")
    forge.relation_error = (on, failure)
    with pytest.raises(SystemExit) as exit_:
        link(ch, forge, "o/r#5", how, "o/r#4")
    assert exit_.value.code == 2
    assert failure["message"] in capsys.readouterr().err
    mutation = "addSubIssue" if how == "--child" else "addBlockedBy"
    assert forge.writes() == ([] if on == "read" else [mutation])
    assert forge.body("o/r#5") == "Body"


def test_s126_20_not_found_on_the_blocked_by_write_goes_text_only(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    # Both issues resolved, so NOT_FOUND on the write is the writing token not reading the
    # other issue (#2477): the record holds it, with text-wait (S-160-23: the App's comment)
    forge.add("o/r#5", "Body")
    forge.add("o/r#4")
    forge.relation_error = ("write", NOT_FOUND)
    assert link(ch, forge, "o/r#5", "--blocked-by", "o/r#4") == 0
    assert forge.body("o/r#5") == "Body"
    assert "text only: the writing token can't read o/r#4 or o/r#5\n" in capsys.readouterr().out
    assert forge.writes() == ["addBlockedBy", "wait", "+text-wait"]
    assert forge.labelled("o/r#5") == {"text-wait"}

    # --no-text has no record to fall back on: it exits 2 naming the unread issue
    forge = Forge(ch)
    forge.add("o/r#5", "Body")
    forge.add("o/r#4")
    forge.relation_error = ("write", NOT_FOUND)
    with pytest.raises(SystemExit) as exit_:
        link(ch, forge, "o/r#5", "--blocked-by", "o/r#4", "--no-text")
    assert exit_.value.code == 2
    assert "the writing token can't read o/r#4 or o/r#5\n" in capsys.readouterr().err
    assert forge.body("o/r#5") == "Body" and forge.writes() == ["addBlockedBy"]


def test_a_forbidden_relation_is_a_refusal(ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]) -> None:
    forge.add("o/r#1")
    forge.add("someone/else#2")
    forge.relation_error = ("write", error("Resource not accessible by integration", "FORBIDDEN"))
    assert link(ch, forge, "o/r#1", "--blocked-by", "someone/else#2") == 0
    assert forge.writes() == ["addBlockedBy", "wait", "+text-wait"]
    assert "text only: Resource not accessible by integration" in capsys.readouterr().out


@pytest.mark.parametrize("child", [True, False])
def test_s028_15_no_text_writes_the_relation_alone_and_leaves_the_body(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str], child: bool
) -> None:
    # An accepted plan's body must stay as accepted: the relation, and no Depends on line
    plan = "<!-- shipmill:goal-plan G-1 rev 1 -->\n## Milestone\nv2\n"
    p, c = forge.add("o/r#1", plan), forge.add("o/r#2")
    how = "--child" if child else "--blocked-by"
    assert link(ch, forge, "o/r#1", how, "o/r#2", "--no-text") == 0
    assert (forge.parents.get(c) == p) if child else ((p, c) in forge.blocked)
    assert forge.body("o/r#1") == plan
    assert forge.writes() == ["addSubIssue" if child else "addBlockedBy"]
    relation = "o/r#2 is a sub-issue of o/r#1" if child else "o/r#1 is blocked by o/r#2"
    assert capsys.readouterr().out.strip() == f"linked: {relation}"

    forge.calls.clear()  # again: the relation is there, nothing is written
    assert link(ch, forge, "o/r#1", how, "o/r#2", "--no-text") == 0
    assert forge.writes() == []
    assert forge.body("o/r#1") == plan
    assert capsys.readouterr().out.strip() == "already linked"


@pytest.mark.parametrize(
    ("refuse", "named"),
    [
        ("write", "Issues must belong to the same owner"),
        ("read", "Field 'parent' doesn't exist on type 'Issue'"),
        ("forbidden", "Resource not accessible by integration"),
    ],
)
def test_s028_15_no_text_fails_when_the_forge_refuses_the_relation(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str], refuse: str, named: str
) -> None:
    # No text fallback: a refusal exits 2 with the forge's error and writes nothing
    forge.add("o/r#1", "Plan\n")
    forge.add("someone/else#2")
    if refuse == "write":
        forge.refuse_write = named
    elif refuse == "read":
        forge.refuse_read = named
    else:
        forge.relation_error = ("write", error(named, "FORBIDDEN"))
    with pytest.raises(SystemExit) as exit_:
        link(ch, forge, "o/r#1", "--child", "someone/else#2", "--no-text")
    assert exit_.value.code == 2
    captured = capsys.readouterr()
    assert named in captured.err and "--no-text" in captured.err
    assert "text only" not in captured.out
    assert forge.body("o/r#1") == "Plan\n"
    assert "PATCH" not in forge.writes()


def test_s028_15_no_text_with_product_writes_the_sub_issue_alone_through_the_product_token(
    ch: ModuleType, forge: Forge, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    p, c = forge.add("acme/api#3", "The report\n"), forge.add("acme/web#7")
    argv = ("--product", "acme/api#3", "--child", "acme/web#7", "--no-text")
    code, git = run_link(ch, forge, tmp_path, COORDINATOR, "acme/product", *argv)
    assert code == 0
    assert forge.parents[c] == p and forge.body("acme/api#3") == "The report\n"
    top = (tmp_path / "repo").resolve()
    assert git.writes() == [[*UVX, "--repo", str(top), "gh", "--product", "acme/api"]]  # the sub-issue alone
    assert forge.writes() == ["addSubIssue"]
    assert capsys.readouterr().out.strip() == "linked: acme/web#7 is a sub-issue of acme/api#3"


@pytest.mark.parametrize("how", ["--child", "--blocked-by"])
def test_s028_15_no_text_in_a_component_still_refuses_another_repo_before_any_write(
    ch: ModuleType, forge: Forge, tmp_path: Path, capsys: pytest.CaptureFixture[str], how: str
) -> None:
    # --no-text drops the Depends on line, never the component's same-repo rule (D-47)
    forge.add("acme/api#5", "Plan\n")
    forge.add("acme/web#4")
    with pytest.raises(SystemExit) as exit_:
        run_link(ch, forge, tmp_path, COMPONENT, "acme/api", "acme/api#5", how, "acme/web#4", "--no-text")
    assert exit_.value.code == 2
    assert "a component of acme/product" in capsys.readouterr().err
    assert forge.calls == []


def test_the_script_runs_from_its_folder_and_refuses_a_malformed_reference_before_gh(tmp_path: Path) -> None:
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "chains.py"), "link", "nope", "--blocked-by", "o/r#4"],
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": str(tmp_path)},  # no gh at all: it must not be reached
    )
    assert proc.returncode == 2
    assert "malformed reference 'nope'" in proc.stderr


# -- #526: with [agents] app_id set, link writes as the App (D-14)

APP_CONFIG = '[agents]\nprompt = "Triage the repo"\napp_id = 123\n'
# the plugin's pinned CLI, never a shipmill from PATH (spec 031, D-43)
UVX = [
    "uvx",
    f"shipmill=={json.loads((ROOT / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))['version']}",
]


def checkout(root: Path, config: str | None) -> Path:
    (root / ".git").mkdir(parents=True)
    if config is not None:
        (root / ".github").mkdir()
        (root / ".github" / "shipmill.toml").write_text(config, encoding="utf-8")
    return root


def gh_call(cmd: list[str]) -> tuple[str, dict[str, Any]]:
    """The query and variables of a `gh api graphql` command line as chains.py builds it; its
    REST body edit, `gh api -X PATCH repos/<owner>/<repo>/issues/<n> -F body=@<file>`, as EDIT
    with the issue and the file, which is gone once the edit ran"""
    if cmd[:3] == ["api", "-X", "PATCH"]:
        _, owner, name, kind, number = cmd[3].split("/")
        assert kind == "issues" and cmd[4] == "-F" and cmd[5].startswith("body=@") and len(cmd) == 6, cmd
        return EDIT, {"ref": (owner, name, int(number)), "file": cmd[5].removeprefix("body=@")}
    if cmd[:4] in (["api", "--silent", "-X", "POST"], ["api", "--silent", "-X", "DELETE"]):
        add = cmd[3] == "POST"
        _, owner, name, kind, number, labels, *rest = cmd[4].split("/")
        assert kind == "issues" and labels == "labels", cmd
        if add:
            assert rest == [] and cmd[5] == "-f" and cmd[6].startswith("labels[]=") and len(cmd) == 7, cmd
            label = cmd[6].removeprefix("labels[]=")
        else:
            assert len(rest) == 1 and len(cmd) == 5, cmd
            label = rest[0]
        return LABEL, {"ref": (owner, name, int(number)), "name": label, "add": add}
    assert cmd[:3] == ["api", "graphql", "-f"] and cmd[3].startswith("query="), cmd
    query, variables = cmd[3].removeprefix("query="), {}
    for flag, pair in zip(cmd[4::2], cmd[5::2], strict=True):
        key, _, value = pair.partition("=")
        variables[key] = int(value) if flag == "-F" else value
    return query, variables


class AppGh:
    """`shipmill gh` in front of the fake forge: each command it is given, and its exit code
    (gh's on success, 2 when the App's identity can't be had)"""

    def __init__(self, forge: Forge, prefix: list[str], code: int = 0) -> None:
        self.forge, self.prefix, self.code = forge, prefix, code
        self.ran: list[list[str]] = []

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        self.ran.append(cmd)
        assert cmd[: len(self.prefix)] == self.prefix, cmd
        if self.code == 2:
            return subprocess.CompletedProcess(cmd, 2, "", "error: the App's private key is missing\n")
        response = self.forge(*gh_call(cmd[len(self.prefix) :]))
        return subprocess.CompletedProcess(cmd, 1 if response.get("errors") else 0, json.dumps(response), "")


# proves: S-050-7
def test_526_the_writer_is_shipmill_gh_with_agents_and_plain_gh_without(ch: ModuleType, tmp_path: Path) -> None:
    app = checkout(tmp_path / "app", APP_CONFIG)
    no_app = checkout(tmp_path / "no_app", '[agents]\nprompt = "Triage the repo"\n')
    no_agents = checkout(tmp_path / "no_agents", 'mode = "release"\n')
    bare = checkout(tmp_path / "bare", None)
    assert ch.writer(app) == [*UVX, "--repo", str(app.resolve()), "gh"]
    assert ch.writer(app / ".github") == [*UVX, "--repo", str(app.resolve()), "gh"]  # from a subfolder too
    # [agents] without app_id: shipmill gh still, which marks or refuses the write (spec 050, D-54)
    assert ch.writer(no_app) == [*UVX, "--repo", str(no_app.resolve()), "gh"]
    assert ch.writer(no_agents) == ["gh"]
    assert ch.writer(bare) == ["gh"]


def test_526_a_config_with_app_id_it_cannot_read_exits_2(
    ch: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    broken = checkout(tmp_path, "[agents]\napp_id = \n")
    with pytest.raises(SystemExit) as exit_:
        ch.writer(broken)
    assert exit_.value.code == 2
    assert "error:" in capsys.readouterr().err


@pytest.mark.parametrize("child", [False, True])
def test_526_with_app_id_the_relation_and_the_body_edit_go_through_shipmill_gh(
    ch: ModuleType, forge: Forge, tmp_path: Path, capsys: pytest.CaptureFixture[str], child: bool
) -> None:
    body = items.body("Build the page.\r\n")
    a = forge.add("o/r#5", body)
    b = forge.add("o/r#4")
    prefix = ch.writer(checkout(tmp_path, APP_CONFIG))
    app = AppGh(forge, prefix)
    how = "--child" if child else "--blocked-by"
    write, edit = ch.gh_runner(prefix, app), ch.gh_editor(prefix, app)
    assert ch.main(["link", "o/r#5", how, "o/r#4"], run=forge, write=write, edit=edit) == 0
    assert (forge.parents[b] == a) if child else ((a, b) in forge.blocked)
    assert forge.body("o/r#5") == body  # the relation alone (S-160-23)
    written = [gh_call(cmd[len(prefix) :])[0] for cmd in app.ran]
    assert written == [ch.ADD_SUB_ISSUE if child else ch.ADD_BLOCKED_BY]
    reads = [q for q, _ in forge.calls if q not in written]
    assert reads and len(forge.calls) == len(reads) + 1  # the reads stayed on the plain runner
    capsys.readouterr()

    # refused, on shipmill's own issue: the pair's body edit goes through shipmill gh too
    forge = Forge(ch)
    forge.refuse_write = "Issues must belong to the same owner"
    forge.add("o/r#5", body)
    forge.add("x/y#4")
    app = AppGh(forge, prefix)
    write, edit = ch.gh_runner(prefix, app), ch.gh_editor(prefix, app)
    argv = ["link", "o/r#5", how, "x/y#4"]
    if child:  # a refused sub-issue relation has no record (#3037 F-6)
        with pytest.raises(SystemExit):
            ch.main(argv, run=forge, write=write, edit=edit, label=forge.write_label)
        assert [gh_call(cmd[len(prefix) :])[0] for cmd in app.ran] == [ch.ADD_SUB_ISSUE]
        return
    assert ch.main(argv, run=forge, write=write, edit=edit, label=forge.write_label) == 0
    written = [gh_call(cmd[len(prefix) :])[0] for cmd in app.ran]
    assert written[:2] == [ch.ADD_BLOCKED_BY, EDIT]  # the relation, then the pair's body edit
    assert "added to o/r#5: depends=x/y#4 in its item pair" in capsys.readouterr().out


def test_s160_23_the_waits_on_comment_goes_through_shipmill_wait(
    ch: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`shipmill gh` refuses a waits-on pair a session posts by hand (WAIT_BY_OPERATION), so the
    waiter runs `shipmill wait` in place of `shipmill gh`; plain gh, which guards nothing, posts
    the comment `shipmill wait` composes; `--product`'s token has no wait and exits 2"""
    ran: list[list[str]] = []

    def execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        ran.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "{}", "")

    prefix = ch.writer(checkout(tmp_path, APP_CONFIG))
    ch.gh_waiter(prefix, execute)(ItemRef("o/r", 1), ItemRef("someone/else", 2), "refused")
    assert ran == [[*prefix[:-1], "wait", "1", "-R", "o/r", "--on", "someone/else#2", "--why", "refused", "--linked"]]

    ran.clear()
    ch.gh_waiter(["gh"], execute)(ItemRef("o/r", 1), ItemRef("someone/else", 2), "refused")
    [cmd] = ran
    assert cmd[:5] == ["gh", "api", "-X", "POST", "repos/o/r/issues/1/comments"]

    with pytest.raises(SystemExit) as exit_:
        ch.gh_waiter([*prefix, "--product", "acme/web"], execute)(ItemRef("acme/web", 1), ItemRef("x/y", 2), "r")
    assert exit_.value.code == 2
    assert "wait 1 --on x/y#2" in capsys.readouterr().err


def test_526_an_exit_2_from_shipmill_gh_stops_the_link_with_no_fallback(
    ch: ModuleType, forge: Forge, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.add("o/r#5", "Body")
    forge.add("o/r#4")
    prefix = ch.writer(checkout(tmp_path, APP_CONFIG))
    app = AppGh(forge, prefix, code=2)
    with pytest.raises(SystemExit) as exit_:
        ch.main(
            ["link", "o/r#5", "--blocked-by", "o/r#4"],
            run=forge,
            write=ch.gh_runner(prefix, app),
            edit=ch.gh_editor(prefix, app),
        )
    assert exit_.value.code == 2
    assert "the App's private key is missing" in capsys.readouterr().err
    assert len(app.ran) == 1  # the relation's mutation, not retried, and no body edit after it
    assert forge.writes() == []
    assert forge.body("o/r#5") == "Body"


def test_the_body_edit_is_a_rest_patch_with_the_body_byte_for_byte_from_a_file(
    ch: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec 050: `shipmill gh` refuses GraphQL's updateIssue, so link edits through REST"""
    ran: list[tuple[list[str], str]] = []

    def execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        ran.append((cmd, edited(gh_call(cmd[1:])[1])))
        return subprocess.CompletedProcess(cmd, 0, "{}", "")

    body = "Plan\r\n\r\nDepends on o/r#4 — é" + "x" * 300_000  # past any argument limit
    ch.gh_editor(["gh"], execute)(ItemRef("O/r", 5), body)
    [(cmd, sent)] = ran
    assert cmd[:6] == ["gh", "api", "-X", "PATCH", "repos/O/r/issues/5", "-F"] and cmd[6].startswith("body=@")
    assert sent == body
    assert not Path(cmd[6].removeprefix("body=@")).exists()  # the file is gone once the edit ran

    def refuse(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 1, "", "gh: Not Found (HTTP 404)\n")

    with pytest.raises(SystemExit) as exit_:
        ch.gh_editor(["gh"], refuse)(ItemRef("o/r", 5), "x")
    assert exit_.value.code == 2
    err = capsys.readouterr().err
    assert "gh: Not Found (HTTP 404)" in err and "editing the body of o/r#5 failed" in err


def test_main_takes_write_and_edit_together(ch: ModuleType, forge: Forge) -> None:
    with pytest.raises(ValueError, match="together"):
        ch.main(["link", "o/r#5", "--blocked-by", "o/r#4"], run=forge, write=forge)


def answer_gh(args: list[str]) -> str:
    """The stand-in gh's stdout for args, link's reads and writes: the run in process calls it, and
    FAKE_GH, the script on PATH, runs this same text (#3141)"""
    query = args[3]
    if "mutation" in query:
        return json.dumps({"data": {"wrote": True}})
    if "i0: repository" in query:  # link's cycle walk: an open issue holding nothing
        var = dict(a.split("=", 1) for a in args[4:] if "=" in a)
        none = {"pageInfo": {"hasNextPage": False}, "nodes": []}
        return json.dumps({"data": {"i0": {"issueOrPullRequest": {
            "__typename": "Issue", "number": int(var["k0"]), "title": "t", "state": "OPEN", "stateReason": None,
            "body": "Body", "author": {"__typename": "User", "login": "alice"}, "authorAssociation": "OWNER",
            "createdAt": "2026-01-01T00:00:00Z", "lastEditedAt": None, "comments": {"nodes": []},
            "repository": {"nameWithOwner": var["o0"] + "/" + var["n0"]}, "labels": none, "assignees": none,
            "updatedAt": "2026-01-01T00:00:00Z", "milestone": None, "closedByPullRequestsReferences": none,
            "blockedBy": none, "subIssues": none, "blocking": none, "parent": None}}}})  # fmt: skip
    if "issueOrPullRequest" in query:
        number = next(a for a in args if a.startswith("number=")).partition("=")[2]
        return json.dumps({"data": {"repository": {"issueOrPullRequest": {
            "__typename": "Issue", "id": "I_" + number, "number": int(number), "body": "Body",
            "author": {"__typename": "User", "login": "alice"}, "authorAssociation": "OWNER",
            "createdAt": "2026-01-01T00:00:00Z", "lastEditedAt": None, "comments": {"nodes": []}}}}})  # fmt: skip
    return json.dumps(
        {"data": {"node": {"blockedBy": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}}}}
    )


UVX_REFUSAL = "error: the App's private key is missing\n"
FAKE_GH = (
    """#!{python}
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(["gh", *args]) + "\\n")
"""
    + inspect.getsource(answer_gh).replace("{", "{{").replace("}", "}}")
    + "print(answer_gh(args))\n"
)
FAKE_UVX = """#!{python}
import json, os, sys
with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(["uvx", *sys.argv[1:]]) + "\\n")
sys.stderr.write("error: the App's private key is missing\\n")
sys.exit({code})
"""


def run_script(
    tmp_path: Path, config: str | None, code: int = 2, process: bool = False
) -> tuple[subprocess.CompletedProcess[str], list[Any]]:
    """chains.py link run from a checkout: its main in this process with a stand-in gh and uvx as
    its runner (#3141), or with process, the script as a process with them on PATH"""
    repo = checkout(tmp_path / "repo", config)
    argv = ["link", "o/r#5", "--blocked-by", "o/r#4"]
    if not process:
        calls: list[Any] = []

        def execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
            if cmd[0] == "git":  # no git on the process's PATH: no origin
                return subprocess.CompletedProcess(cmd, 1, "", "git: not found")
            if cmd[0] == "uvx":
                calls.append(cmd)
                return subprocess.CompletedProcess(cmd, code, "", UVX_REFUSAL)
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, answer_gh(cmd[1:]) + "\n", "")

        run = functools.partial(chains.gh_graphql, execute=execute)
        main = functools.partial(chains.main, run=run, checkout=repo, execute=execute)
        return script_run("chains.py", main, *argv), calls
    bin_dir, log = tmp_path / "bin", tmp_path / "log.jsonl"
    bin_dir.mkdir()
    for name, text in (("gh", FAKE_GH), ("uvx", FAKE_UVX)):
        (bin_dir / name).write_text(text.format(python=sys.executable, code=code), encoding="utf-8")
        (bin_dir / name).chmod(0o700)
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "chains.py"), *argv],
        capture_output=True,
        text=True,
        check=False,
        cwd=repo,
        env={"PATH": str(bin_dir), "FAKE_LOG": str(log), "XDG_STATE_HOME": str(tmp_path / "host-state")},
    )
    logged = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    return proc, logged


def test_526_run_from_a_checkout_with_app_id_the_script_writes_through_shipmill_gh(tmp_path: Path) -> None:
    # the script as a process, the writer's command line as uvx gets it: the one e2e run
    proc, calls = run_script(tmp_path, APP_CONFIG, process=True)
    assert proc.returncode == 2
    assert "the App's private key is missing" in proc.stderr
    shipmill = [c for c in calls if c[0] == "uvx"]
    top = str((tmp_path / "repo").resolve())
    assert len(shipmill) == 1 and shipmill[0][1:7] == [UVX[1], "--repo", top, "gh", "api", "graphql"]
    assert "addBlockedBy" in shipmill[0][8]
    assert all("mutation" not in c[4] for c in calls if c[0] == "gh")  # reads only, never a plain-gh write


# proves: S-050-7
def test_s050_7_run_from_a_checkout_with_agents_but_no_app_id_the_write_stops_at_shipmill_gh(tmp_path: Path) -> None:
    # neither app_id nor identity = "host": shipmill gh exits 2 (D-54), never a plain-gh write
    proc, calls = run_script(tmp_path, '[agents]\nprompt = "Triage the repo"\n')
    assert proc.returncode == 2
    shipmill = [c for c in calls if c[0] == "uvx"]
    top = str((tmp_path / "repo").resolve())
    assert len(shipmill) == 1 and shipmill[0][1:5] == [UVX[1], "--repo", top, "gh"]
    assert all("mutation" not in c[4] and c[1:4] != ["api", "-X", "PATCH"] for c in calls if c[0] == "gh")


def test_526_run_from_a_checkout_without_agents_the_script_writes_with_plain_gh(tmp_path: Path) -> None:
    proc, calls = run_script(tmp_path, 'mode = "release"\n')
    assert proc.returncode == 0, proc.stderr
    assert [c[0] for c in calls] == ["gh"] * len(calls)
    assert sum("mutation" in c[4] for c in calls) == 1  # the relation
    assert [c for c in calls if c[1:4] == ["api", "-X", "PATCH"]] == []  # no body edit (S-160-23)


# -- spec 038: a component links within its repo; the coordinator links with --product (D-47)

PRODUCT_APP = '[agents]\nprompt = "Triage the repo"\napp_id = 123\n'
COMPONENT = PRODUCT_APP + '\n[product]\nhome = "acme/product"\n'
APP_AUTHOR = ("shipmill", "Bot", "NONE")  # the App, as GraphQL names a Bot
COORDINATOR = PRODUCT_APP + '\n[product]\nrepos = ["acme/api", "Acme/Web"]\n'


class Checkout:
    """git and the writes' gh in front of the fake forge, for a checkout whose origin is origin
    (None: no origin remote): every command run, and each write's gh prefix"""

    def __init__(self, forge: Forge, origin: str | None, code: int = 0) -> None:
        self.forge, self.origin, self.code = forge, origin, code
        self.ran: list[list[str]] = []

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        self.ran.append(cmd)
        if cmd[0] == "git":
            assert cmd[3:] == ["remote", "get-url", "origin"], cmd
            if self.origin is None:
                return subprocess.CompletedProcess(cmd, 2, "", "error: No such remote 'origin'\n")
            return subprocess.CompletedProcess(cmd, 0, f"git@github.com:{self.origin}.git\n", "")
        if self.code == 2:  # `shipmill gh` without the App's identity
            return subprocess.CompletedProcess(cmd, 2, "", "error: the App's private key is missing\n")
        response = self.forge(*gh_call(cmd[cmd.index("api") :]))
        return subprocess.CompletedProcess(cmd, 1 if response.get("errors") else 0, json.dumps(response), "")

    def gh(self, mutations: bool) -> list[list[str]]:
        """The prefix of each gh call run here that is a write (mutations) or a read"""
        calls = [cmd for cmd in self.ran if cmd[0] != "git"]
        return [
            cmd[: cmd.index("api")] for cmd in calls if ("mutation" in gh_call(cmd[cmd.index("api") :])[0]) is mutations
        ]

    def writes(self) -> list[list[str]]:
        return self.gh(mutations=True)

    def reads(self) -> list[list[str]]:
        """The reads run here, not on the plain runner: a listed repo's, through the product token"""
        return self.gh(mutations=False)


def run_link(
    ch: ModuleType, forge: Forge, tmp_path: Path, config: str | None, origin: str | None, *argv: str
) -> tuple[int, Checkout]:
    """chains.py link from a checkout (from its .github subfolder when it has a config)"""
    git = Checkout(forge, origin)
    top = checkout(tmp_path / "repo", config)
    here = top / ".github" if config is not None else top
    code: int = ch.main(["link", *argv], run=forge, checkout=here, execute=git)
    return code, git


def prepare(forge: Forge, parent: str, other: str, state: str, child: bool) -> None:
    """Two issues, linked already, or with the forge refusing the relation"""
    p, o = forge.add(parent, "Body"), forge.add(other)
    if state == "already linked":
        if child:
            forge.parents[o] = p
        else:
            forge.blocked.add((p, o))
    if state == "text only":
        forge.refuse_write = "Issues must belong to the same owner"


STATES = ["new", "already linked", "text only"]


@pytest.mark.parametrize(
    "argv",
    [
        ["acme/api#5", "--blocked-by", "acme/web#4"],
        ["acme/api#5", "--blocked-by", "acme/product#4"],  # waits on its home's item
        ["acme/product#4", "--blocked-by", "acme/api#5"],  # the other way round
        ["acme/api#5", "--child", "acme/web#4"],
        ["Acme/API#5", "--child", "acme/api-old#4"],
    ],
)
@pytest.mark.parametrize("state", STATES)
def test_s038_11_a_component_refuses_another_repo_s_reference_before_any_write(
    ch: ModuleType, forge: Forge, tmp_path: Path, capsys: pytest.CaptureFixture[str], argv: list[str], state: str
) -> None:
    prepare(forge, argv[0], argv[2], state, argv[1] == "--child")
    with pytest.raises(SystemExit) as exit_:
        run_link(ch, forge, tmp_path, COMPONENT, "acme/api", *argv)
    assert exit_.value.code == 2
    err = capsys.readouterr().err
    assert "a component of acme/product" in err and "D-47" in err and "upstream" in err
    assert forge.calls == []  # not one read, so not one write


def test_s038_11_a_component_without_a_known_origin_refuses_every_link(
    ch: ModuleType, forge: Forge, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.add("acme/api#5")
    forge.add("acme/api#4")
    with pytest.raises(SystemExit) as exit_:
        run_link(ch, forge, tmp_path, COMPONENT, None, "acme/api#5", "--blocked-by", "acme/api#4")
    assert exit_.value.code == 2
    assert "the checkout's origin, which can't be told" in capsys.readouterr().err
    assert forge.calls == []


def test_s038_11_a_component_links_within_its_own_repo_as_before(
    ch: ModuleType, forge: Forge, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    a = forge.add("acme/api#5", "Body\n")
    r = forge.add("acme/api#9")
    code, git = run_link(ch, forge, tmp_path, COMPONENT, "Acme/Api", "ACME/api#5", "--blocked-by", "acme/API#9")
    assert code == 0  # GitHub ignores case, and so does the check
    assert (a, r) in forge.blocked and forge.body("acme/api#5") == "Body\n"
    top = str((tmp_path / "repo").resolve())
    assert git.writes() == [[*UVX, "--repo", top, "gh"]]  # the session's App, as before
    assert "linked: ACME/api#5 is blocked by acme/API#9" in capsys.readouterr().out


def through(top: Path, repo: str) -> list[str]:
    """The gh prefix a coordinator's call on repo runs with: the session's `shipmill gh` for
    the home repo (acme/product), `shipmill gh --product <repo>` for a listed one"""
    session = [*UVX, "--repo", str(top), "gh"]
    return session if repo.lower() == "acme/product" else [*session, "--product", repo]


def written(top: Path, parent: str, child: str) -> list[str]:
    """The gh prefix the coordinator's link writes with (S-038-29, #1032): a listed parent's
    token; for a home-repo parent, the token of a listed child's repo, which covers the home
    too, else the session's own `shipmill gh`"""
    return through(top, child if parent.lower() == "acme/product" else parent)


@pytest.mark.parametrize(
    ("parent", "child"),
    [
        ("acme/api#3", "acme/web#7"),
        ("ACME/Web#3", "acme/product#7"),
        ("acme/api#3", "acme/api#7"),
        ("acme/product#3", "acme/web#7"),  # a report in the home repo itself (#596), its child's token (#1032)
        ("Acme/Product#3", "acme/product#7"),
    ],
)
def test_s038_29_product_child_writes_through_the_session_or_the_product_token_and_reads_a_listed_repo_with_it(
    ch: ModuleType, forge: Forge, tmp_path: Path, capsys: pytest.CaptureFixture[str], parent: str, child: str
) -> None:
    p, c = forge.add(parent, "The report\n"), forge.add(child)
    code, git = run_link(ch, forge, tmp_path, COORDINATOR, "acme/product", "--product", parent, "--child", child)
    assert code == 0
    assert forge.parents[c] == p and forge.body(parent) == "The report\n"
    top = (tmp_path / "repo").resolve()
    p_repo, c_repo = parent.partition("#")[0], child.partition("#")[0]
    assert git.writes() == [written(top, p_repo, c_repo)]  # the sub-issue: one token sees both
    assert forge.writes() == ["addSubIssue"]
    # resolving P, resolving C, the cycle walk reading C (spec 041), C's parent: a listed
    # repo's through the product token, never plain gh
    reads = [through(top, p_repo), through(top, c_repo), through(top, c_repo), through(top, c_repo)]
    listed = [r for r in reads if "--product" in r]
    assert git.reads() == listed
    on_plain_gh = len(forge.calls) - len(git.reads()) - len(git.writes())  # the runner main was given
    assert on_plain_gh == len(reads) - len(listed)  # the home repo's reads alone
    assert f"linked: {child} is a sub-issue of {parent}" in capsys.readouterr().out

    git.ran.clear()  # again: already linked, nothing written, the same reads
    assert ch.main(["link", "--product", parent, "--child", child], run=forge, checkout=top, execute=git) == 0
    assert git.writes() == [] and git.reads() == listed
    assert capsys.readouterr().out.strip() == "already linked"


@pytest.mark.parametrize(
    ("issue", "blocker"),
    [
        ("acme/api#5", "acme/web#4"),  # a listed issue: its repo's token
        ("acme/product#5", "acme/web#4"),  # a home issue on a listed blocker: the blocker's token (D-83)
    ],
)
def test_s126_19_product_blocked_by_writes_through_the_product_token_and_reads_a_listed_repo_with_it(
    ch: ModuleType, forge: Forge, tmp_path: Path, capsys: pytest.CaptureFixture[str], issue: str, blocker: str
) -> None:
    n, m = forge.add(issue, "The work\n"), forge.add(blocker)
    code, git = run_link(ch, forge, tmp_path, COORDINATOR, "acme/product", "--product", issue, "--blocked-by", blocker)
    assert code == 0
    assert (n, m) in forge.blocked and forge.body(issue) == "The work\n"
    top = (tmp_path / "repo").resolve()
    n_repo, m_repo = issue.partition("#")[0], blocker.partition("#")[0]
    assert git.writes() == [written(top, n_repo, m_repo)]  # the relation: one token sees both
    assert forge.writes() == ["addBlockedBy"]
    # resolving N, resolving M, the cycle walk reading M, a listed repo's through the product
    # token, never plain gh; N's blocked-by relations through the token that writes them, which
    # sees both issues (the blocker's, for a home issue)
    relation = through(top, m_repo if n_repo == "acme/product" else n_repo)
    reads = [through(top, n_repo), through(top, m_repo), through(top, m_repo), relation]
    listed = [r for r in reads if "--product" in r]
    assert git.reads() == listed
    assert len(forge.calls) - len(git.reads()) - len(git.writes()) == len(reads) - len(listed)
    assert f"linked: {issue} is blocked by {blocker}" in capsys.readouterr().out

    git.ran.clear()  # again: already linked, nothing written, the same reads
    assert ch.main(["link", "--product", issue, "--blocked-by", blocker], run=forge, checkout=top, execute=git) == 0
    assert git.writes() == [] and git.reads() == listed
    assert capsys.readouterr().out.strip() == "already linked"


class Unread:
    """Plain gh in front of the fake forge, for a session token that can't read repo's private
    issues: a blocked-by relation's read leaves out each blocker there, as GitHub does"""

    def __init__(self, forge: Forge, repo: str) -> None:
        self.forge, self.repo = forge, repo.lower()

    def __call__(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        response = self.forge(query, variables)
        if query != self.forge.ch.BLOCKED_BY:
            return response
        page = response["data"]["node"]["blockedBy"]
        page["nodes"] = [n for n in page["nodes"] if not str(n["id"]).lower().startswith(f"i_{self.repo}#")]
        return response


def test_s126_19_a_home_issue_already_blocked_by_a_private_listed_one_reads_already_linked(
    ch: ModuleType, forge: Forge, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # The relation read goes through the blocker's product token, as --child's does, not plain
    # gh, which can't see a private blocker: a rerun adds no second addBlockedBy
    n, m = forge.add("acme/product#5", "The work\n"), forge.add("acme/web#4")
    forge.blocked.add((n, m))
    git = Checkout(forge, "acme/product")
    top = checkout(tmp_path / "repo", COORDINATOR)
    argv = ["link", "--product", "acme/product#5", "--blocked-by", "acme/web#4"]
    assert ch.main(argv, run=Unread(forge, "acme/web"), checkout=top, execute=git) == 0
    assert git.writes() == [] and forge.writes() == []
    assert capsys.readouterr().out.strip() == "already linked"


@pytest.mark.parametrize(
    ("issue", "blocker", "unread"),
    [
        # a listed issue: it resolved through the token that writes, so the blocker is the unread one
        ("acme/api#5", "acme/web#4", "acme/web#4"),
        # a home issue on a listed blocker: the blocker resolved through the writing token, so it is the issue
        ("acme/product#5", "acme/web#4", "acme/product#5"),
        # a home issue on a home blocker: both resolved through plain gh, so either may be it
        ("acme/product#5", "acme/product#4", "acme/product#4 or acme/product#5"),
    ],
)
def test_s126_20_not_found_names_the_issue_the_writing_token_can_t_read(
    ch: ModuleType,
    forge: Forge,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    issue: str,
    blocker: str,
    unread: str,
) -> None:
    # #2595: the message names the issue the writing token failed on when a read through that
    # token resolved the other one, and both when neither went through it
    # the App's own issue (S-160-23): the config sets app_id, so its body counts as a Bot's alone
    forge.add(issue, items.body("The work", repo=issue.partition("#")[0]), author=APP_AUTHOR)
    forge.add(blocker)
    forge.relation_error = ("write", NOT_FOUND)
    code, _ = run_link(ch, forge, tmp_path, COORDINATOR, "acme/product", "--product", issue, "--blocked-by", blocker)
    assert code == 0
    out = capsys.readouterr().out
    assert f"text only: the writing token can't read {unread}\n" in out
    assert item_marks.depends(forge.body(issue), issue.partition("#")[0]) == (ItemRef.parse(blocker),)


def test_s126_20_not_found_without_the_product_names_both_issues(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    # #2595: the reads went through plain gh, not the writing token, so it can't tell which
    forge.add("o/r#5", "Body")
    forge.add("o/r#4")
    forge.relation_error = ("write", NOT_FOUND)
    assert link(ch, forge, "o/r#5", "--blocked-by", "o/r#4") == 0
    assert "text only: the writing token can't read o/r#4 or o/r#5\n" in capsys.readouterr().out


class Hidden:
    """Plain gh in front of the fake forge, for a session token that can't read repo's private
    issues: the list of an issue's blockers leaves out each one there, as GitHub does"""

    def __init__(self, forge: Forge, repo: str) -> None:
        self.forge, self.repo = forge, repo.lower()

    def __call__(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        response = self.forge(query, variables)
        if query != self.forge.ch.BLOCKERS:
            return response
        page = response["data"]["node"]["blockedBy"]
        page["nodes"] = [n for n in page["nodes"] if str(n["repository"]["nameWithOwner"]).lower() != self.repo]
        return response


def test_s126_8_a_home_issue_s_private_listed_blocker_reads_through_its_product_token(
    ch: ModuleType, forge: Forge, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # #2595: the relations that decide whether text-wait comes off read a listed blocker through
    # its product token, as link reads whether the issue is already blocked by it; plain gh can't
    # see a private one, and the label stayed
    # its pair names acme/web#4, which a relation records too: the label is stale
    body = items.body("The work", depends=("acme/web#4",), repo="acme/product")
    n = forge.add("acme/product#5", body, labels=("text-wait",), author=APP_AUTHOR)  # the App's (app_id)
    forge.blocked.add((n, forge.add("acme/web#4")))
    forge.add("acme/product#3")
    git = Checkout(forge, "acme/product")
    top = checkout(tmp_path / "repo", COORDINATOR)
    argv = ["link", "--product", "acme/product#5", "--blocked-by", "acme/product#3"]
    assert ch.main(argv, run=Hidden(forge, "acme/web"), checkout=top, execute=git) == 0
    assert forge.labelled("acme/product#5") == set()
    assert "removed label text-wait from acme/product#5" in capsys.readouterr().out
    assert forge.writes() == ["addBlockedBy", "-text-wait"]


def test_s126_8_unlink_reads_a_home_issue_s_private_listed_blocker_through_its_product_token(
    ch: ModuleType, forge: Forge, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # #2603: unlink takes no --product, but the relations left that decide whether text-wait
    # comes off read a listed blocker through its product token, as link reads them; plain gh
    # can't see a private one, and the label stayed after the unlink
    body = items.body("The work", depends=("acme/web#4", "#3"), repo="acme/product")
    n = forge.add("acme/product#5", body, labels=("text-wait",), author=APP_AUTHOR)  # the App's (app_id)
    forge.blocked.add((n, forge.add("acme/web#4")))
    forge.add("acme/product#3")
    git = Checkout(forge, "acme/product")
    top = checkout(tmp_path / "repo", COORDINATOR)
    argv = ["unlink", "acme/product#5", "--blocked-by", "acme/product#3"]
    hidden = Hidden(forge, "acme/web")
    writers = {"write": forge, "edit": forge.edit, "comment": forge.comment, "label": forge.write_label}
    assert ch.main(argv, run=hidden, checkout=top, execute=git, **writers) == 0
    assert forge.labelled("acme/product#5") == set()
    assert "removed label text-wait from acme/product#5" in capsys.readouterr().out
    assert forge.writes() == ["PATCH", "comment", "-text-wait"]


def test_s126_8_unlink_posts_its_comment_before_a_failed_blocker_token_read(
    ch: ModuleType, forge: Forge, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # #2605: a blocker-token read that fails after the unlink's writes exits 2, and a rerun
    # finds nothing left to unlink, so the comment that takes the hold up is posted first
    body = items.body("The work", depends=("acme/web#4", "#3"), repo="acme/product")
    forge.add("acme/product#5", body, labels=("text-wait",), author=APP_AUTHOR)  # the App's (app_id)
    forge.add("acme/web#4")
    forge.add("acme/product#3")
    git = Checkout(forge, "acme/product", code=2)
    top = checkout(tmp_path / "repo", COORDINATOR)
    argv = ["unlink", "acme/product#5", "--blocked-by", "acme/product#3"]
    writers = {"write": forge, "edit": forge.edit, "comment": forge.comment, "label": forge.write_label}
    with pytest.raises(SystemExit) as exit_:
        ch.main(argv, run=forge, checkout=top, execute=git, **writers)
    assert exit_.value.code == 2
    assert forge.writes() == ["PATCH", "comment"]
    assert forge.labelled("acme/product#5") == {"text-wait"}  # the label stays: the safe side
    capsys.readouterr()


@pytest.mark.parametrize(
    ("config", "origin", "argv"),
    [
        (COMPONENT, "acme/api", ["acme/api#5", "--blocked-by", "acme/api#3"]),
        (None, "acme/api", ["acme/api#5", "--blocked-by", "acme/api#3"]),
        (COORDINATOR, "acme/product", ["acme/api#5", "--blocked-by", "acme/api#3"]),
        (COORDINATOR, "acme/product", ["acme/product#5", "--child", "acme/product#3"]),
    ],
    ids=["component", "no-product", "not-home", "child"],
)
def test_s126_8_unlink_reads_through_no_product_token_outside_a_home_blocked_by(
    ch: ModuleType,
    forge: Forge,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    config: str | None,
    origin: str,
    argv: list[str],
) -> None:
    # #2605: only a home issue's --blocked-by unlink in a [product] checkout reads a listed
    # blocker through its product token; a line left unrecorded reads through plain gh elsewhere
    target, other = argv[0], argv[2]
    repo = target.partition("#")[0]
    forge.add(target, items.body("The work", depends=("acme/web#4", other), repo=repo), labels=("text-wait",))
    forge.add("acme/web#4")
    forge.add(other)
    git = Checkout(forge, origin)
    top = checkout(tmp_path / "repo", config)
    writers = {"write": forge, "edit": forge.edit, "comment": forge.comment, "label": forge.write_label}
    assert ch.main(["unlink", *argv], run=forge, checkout=top, execute=git, **writers) == 0
    assert git.reads() == []
    capsys.readouterr()


def test_s126_19_a_listed_issue_is_never_linked_as_blocked_by_a_home_one(
    ch: ModuleType, forge: Forge, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # D-60: no component issue waits on a home-repo item; refused before any read
    forge.add("acme/api#5")
    forge.add("acme/product#4")
    with pytest.raises(SystemExit) as exit_:
        run_link(
            ch,
            forge,
            tmp_path,
            COORDINATOR,
            "acme/product",
            "--product",
            "acme/api#5",
            "--blocked-by",
            "acme/product#4",
        )
    assert exit_.value.code == 2
    err = capsys.readouterr().err
    assert "D-60" in err and "acme/api#5" in err and "acme/product#4" in err
    assert forge.calls == []


def test_s126_21_a_component_s_refusal_names_the_coordinator_s_product_link(
    ch: ModuleType, forge: Forge, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.add("acme/api#5")
    forge.add("acme/web#4")
    with pytest.raises(SystemExit) as exit_:
        run_link(ch, forge, tmp_path, COMPONENT, "acme/api", "acme/api#5", "--blocked-by", "acme/web#4")
    assert exit_.value.code == 2
    err = capsys.readouterr().err
    assert "D-47" in err and "the coordinator's" in err and "acme/product" in err and "--product" in err
    assert forge.calls == []


def test_s038_29_a_home_parent_of_another_owners_child_writes_through_the_session(
    ch: ModuleType, forge: Forge, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # #1032: the token over other-org's repos can't cover acme/product, so the write stays on
    # the session's own `shipmill gh`, as before; the child's reads still take its token
    p, c = forge.add("acme/product#3", "The report\n"), forge.add("other-org/sdk#7")
    config = PRODUCT_APP + '\n[product]\nrepos = ["acme/api", "other-org/sdk"]\n'
    code, git = run_link(
        ch, forge, tmp_path, config, "acme/product", "--product", "acme/product#3", "--child", "other-org/sdk#7"
    )
    assert code == 0 and forge.parents[c] == p
    top = (tmp_path / "repo").resolve()
    assert git.writes() == [through(top, "acme/product")]
    assert git.reads() and all(r == through(top, "other-org/sdk") for r in git.reads())
    capsys.readouterr()


@pytest.mark.parametrize("parent", ["acme/api#3", "acme/product#3"])
def test_s038_29_a_shipmill_gh_exit_2_stops_the_link_with_no_plain_gh_fallback(
    ch: ModuleType, forge: Forge, tmp_path: Path, capsys: pytest.CaptureFixture[str], parent: str
) -> None:
    # a listed parent fails its first read; a home parent reads with plain gh, then the
    # child's read through the product token fails: nothing is read again with plain gh
    forge.add(parent, "The report\n")
    forge.add("acme/web#7")
    git = Checkout(forge, "acme/product", code=2)
    top = checkout(tmp_path / "repo", COORDINATOR).resolve()
    with pytest.raises(SystemExit) as exit_:
        ch.main(["link", "--product", parent, "--child", "acme/web#7"], run=forge, checkout=top, execute=git)
    assert exit_.value.code == 2
    assert "the App's private key is missing" in capsys.readouterr().err
    assert forge.writes() == [] and forge.body(parent) == "The report\n"
    home = parent.startswith("acme/product")
    assert [q for q, _ in forge.calls] == ([ch.RESOLVE] if home else [])  # the home's own read alone
    assert [cmd[: cmd.index("api")] for cmd in git.ran if cmd[0] != "git"] == [
        through(top, "acme/web" if home else "acme/api")
    ]


@pytest.mark.parametrize(
    ("config", "origin", "argv", "named"),
    [
        (None, "acme/product", ["acme/api#3", "--child", "acme/web#7"], "needs [product] repos"),
        (PRODUCT_APP, "acme/product", ["acme/api#3", "--child", "acme/web#7"], "needs [product] repos"),
        (COMPONENT, "acme/api", ["acme/api#3", "--child", "acme/api#7"], "needs [product] repos"),
        (COORDINATOR, "acme/product", ["acme/api#3", "--child", "acme/sdk#7"], "acme/sdk#7 is in neither"),
        (COORDINATOR, "acme/product", ["other/api#3", "--child", "acme/web#7"], "other/api#3 is in neither"),
        (COORDINATOR, None, ["acme/product#3", "--child", "acme/web#7"], "acme/product#3 is in neither"),
        (COORDINATOR, "acme/product", ["acme/api#3", "--blocked-by", "acme/sdk#7"], "acme/sdk#7 is in neither"),
    ],
)
@pytest.mark.parametrize("state", STATES)
def test_s038_29_product_exits_2_before_any_read_or_write_outside_the_product(
    ch: ModuleType,
    forge: Forge,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    config: str | None,
    origin: str | None,
    argv: list[str],
    named: str,
    state: str,
) -> None:
    prepare(forge, argv[0], argv[2], state, argv[1] == "--child")
    with pytest.raises(SystemExit) as exit_:
        run_link(ch, forge, tmp_path, config, origin, "--product", *argv)
    assert exit_.value.code == 2
    assert named in capsys.readouterr().err
    assert forge.calls == []


@pytest.mark.parametrize(
    ("config", "named"),
    [
        ('[agents]\nprompt = "x"\n\n[product]\nrepos = ["acme/api"]\n', "repos needs [agents] app_id"),
        (PRODUCT_APP + '\n[product]\nrepos = ["acme/api", "acme/product"]\n', "this checkout's own repo"),
        (PRODUCT_APP + '\n[product]\nhome = "ACME/product"\n', "this checkout's own repo"),
        (PRODUCT_APP + '\n[product]\nhome = "acme/x"\nrepos = ["acme/api"]\n', "can't both be set"),
        (PRODUCT_APP + "\n[product]\nrepos = []\n", "at least one repo"),
        (PRODUCT_APP + '\n[product]\nrepos = ["acme/api", "Acme/API"]\n', "twice"),
        (PRODUCT_APP + '\n[product]\nrepos = ["acme"]\n', "owner/name"),
        (PRODUCT_APP + '\n[product]\nrepo = ["acme/api"]\n', "'repo'"),
        (PRODUCT_APP + "\n[product]\n", "neither home"),
    ],
)
def test_s038_29_a_product_table_shipmill_refuses_is_refused_before_any_read(
    ch: ModuleType, forge: Forge, tmp_path: Path, capsys: pytest.CaptureFixture[str], config: str, named: str
) -> None:
    forge.add("acme/product#3")
    forge.add("acme/product#7")
    with pytest.raises(SystemExit) as exit_:
        run_link(ch, forge, tmp_path, config, "acme/product", "acme/product#3", "--child", "acme/product#7")
    assert exit_.value.code == 2
    assert named in capsys.readouterr().err
    assert forge.calls == []


def test_s038_29_the_310_reader_reads_repos_as_tomllib_does(ch: ModuleType, tmp_path: Path) -> None:
    ws = ch.watch_module()
    policy = tmp_path / "shipmill.toml"
    for text, repos in [
        (COORDINATOR, ("acme/api", "Acme/Web")),
        ("[product]\nrepos = ['acme/api', \"other/sdk\",]  # the components\n", ("acme/api", "other/sdk")),
        (COMPONENT, None),
        (PRODUCT_APP, None),
    ]:
        assert ws.product_repos(text, policy) == repos
        assert ws.product_repos_310(text, policy) == repos
    refused = ['[product]\nrepos = "acme/api"\n', "[product]\nrepos = [1]\n", '[product]\nx = "y"\n']
    for text in refused:
        with pytest.raises(ws.Refused):
            ws.product_repos(text, policy)
        with pytest.raises(ws.Refused, match=r"\[product\]"):
            ws.product_repos_310(text, policy)


def test_s038_29_the_310_reader_refuses_a_product_table_declared_twice(ch: ModuleType, tmp_path: Path) -> None:
    ws = ch.watch_module()
    policy = tmp_path / "shipmill.toml"
    text = '[product]\nrepos = ["acme/api"]\n\n[agents]\napp_id = 1\n\n[ "product" ]\nrepos = ["acme/web"]\n'
    with pytest.raises(ws.Refused):
        ws.product_repos(text, policy)  # tomllib: "Cannot declare ('product',) twice"
    with pytest.raises(ws.Refused, match=r"\[product\] is declared twice"):
        ws.product_repos_310(text, policy)  # never the last table's repos alone


def test_s038_4_without_a_product_table_link_reads_no_origin_and_links_any_repo(
    ch: ModuleType, forge: Forge, tmp_path: Path
) -> None:
    p, c = forge.add("o/r#1"), forge.add("someone/else#2")
    code, git = run_link(ch, forge, tmp_path, PRODUCT_APP, "o/r", "o/r#1", "--child", "someone/else#2")
    assert code == 0 and forge.parents[c] == p
    assert all(cmd[0] != "git" for cmd in git.ran)  # no [product]: the origin is never asked
    top = str((tmp_path / "repo").resolve())
    assert git.writes() == [[*UVX, "--repo", top, "gh"]]


def test_no_module_level_name_is_assigned_twice() -> None:
    """#1836: a second PARENT replaced the child link's query with a field list, which the
    fake forge, matching queries by their constant, answered as if it were the query"""
    tree = ast.parse((SCRIPTS / "chains.py").read_text(encoding="utf-8"))
    seen: dict[str, int] = {}
    twice = []
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else []
        for target in targets:
            if isinstance(target, ast.Name):
                if target.id in seen:
                    twice.append(f"{target.id} (lines {seen[target.id]} and {node.lineno})")
                seen[target.id] = node.lineno
    assert twice == []


def test_the_child_links_queries_are_graphql_operations(ch: ModuleType) -> None:
    for query in (ch.RESOLVE, ch.BLOCKED_BY, ch.PARENT, ch.ADD_BLOCKED_BY, ch.ADD_SUB_ISSUE):
        assert query.lstrip().startswith(("query", "mutation")), query
