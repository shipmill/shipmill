"""Spec 126 (#2377): `shipmill link --migrate [--dry-run]` gives each strict Depends on line of an
open issue the blocked-by relation it lacks, through chains.py link, and sets text-wait from what is
left. The fake repo runs the real chains.py link against test_chains' fake forge"""

import contextlib
import datetime as dt
import io
import json
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill import link as linking
from shipmill.cli import main
from shipmill.errors import ReleaseError
from shipmill.link import Comment, Found, LinkRef, OpenIssue

from .conftest import guarded_home
from .test_app import APP_ID, FakeSigner
from .test_app_gh import WITH_APP, Host, checkout
from .test_app_token import FAKE_GH, MintApi, executable
from .test_chains import Forge
from .test_chains import ch as ch  # noqa: F401  (the fixture)

TEXT_WAIT = "text-wait"
REFUSED = "Issues must belong to the same owner"
HOME = ("o", "r")
BOT = "shipmill-o[bot]"


def by_owner(body: str) -> Comment:
    return Comment("amy", "OWNER", body)


@dataclass
class Repo:
    """link --migrate's hub over the fake forge: o/r's open issues, each pair linked by the real
    chains.py link, the label written as chains.py writes it"""

    ch: ModuleType
    forge: Forge
    comments: dict[int, tuple[Comment, ...]] = field(default_factory=dict)
    linked: list[tuple[str, str]] = field(default_factory=list)
    broken_label: bool = False

    def _keys(self, ids: Sequence[str]) -> frozenset[tuple[str, int]]:
        found = (self.forge.related(i, states=False) for i in ids)
        return frozenset((str(n["repository"]["nameWithOwner"]).lower(), int(n["number"])) for n in found)

    def open_issues(self) -> list[OpenIssue]:
        found = []
        for (owner, name, number), item in self.forge.issues.items():
            if (owner, name) != HOME or item["type"] != "Issue" or item["state"] != "OPEN":
                continue
            me = item["id"]
            found.append(
                OpenIssue(
                    LinkRef("o/r", number),
                    item["body"],
                    frozenset(self.forge.carried[me]),
                    self._keys([b for a, b in self.forge.blocked if a == me]),
                    self._keys([c for c, p in self.forge.parents.items() if p == me]),
                    self.comments.get(number, ()),
                )
            )
        return found

    def kinds(self, refs: Sequence[LinkRef]) -> dict[tuple[str, int], Found]:
        found = {}
        for ref in refs:
            owner, _, name = ref.repo.lower().partition("/")
            item = self.forge.issues.get((owner, name, ref.number))
            if item is None:
                found[ref.key] = Found.UNREADABLE
            elif item["type"] == "PullRequest":
                found[ref.key] = Found.PULL_REQUEST
            else:
                found[ref.key] = Found.OPEN_ISSUE if item["state"] == "OPEN" else Found.CLOSED_ISSUE
        return found

    def link(self, issue: LinkRef, target: LinkRef) -> subprocess.CompletedProcess[str]:
        self.linked.append((str(issue), str(target)))
        argv = ["link", str(issue), "--blocked-by", str(target)]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = self.ch.main(
                    argv, run=self.forge, write=self.forge, edit=self.forge.edit, label=self.forge.write_label
                )
            except SystemExit as exited:
                code = int(exited.code or 0)
        return subprocess.CompletedProcess(argv, code, out.getvalue(), err.getvalue())

    def label(self, issue: LinkRef, add: bool) -> None:
        if self.broken_label:
            raise ReleaseError("gh api -X POST repos/o/r/issues/6/labels exited 1: timeout")
        owner, _, name = issue.repo.partition("/")
        self.forge.write_label(self.ch.Ref(owner, name, issue.number), TEXT_WAIT, add)


def out_lines(capsys: pytest.CaptureFixture[str]) -> list[str]:
    return capsys.readouterr().out.splitlines()


# -- S-126-1


def test_s126_1_each_strict_line_without_a_relation_is_linked_through_chains_py(
    ch: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(ch)
    body = "Build it.\n\nDepends on #4\n- Depends on: x/y#9 and o/r#3 (deployed)\n"
    a = forge.add("o/r#5", body)
    forge.add("o/r#4")
    forge.add("x/y#9")
    forge.blocked.add((a, forge.add("o/r#3")))  # recorded already: no link for it
    forge.add("o/r#6", "No waits here.")
    repo = Repo(ch, forge)
    assert linking.migrate(repo, dry_run=False) == 0
    assert repo.linked == [("o/r#5", "o/r#4"), ("o/r#5", "x/y#9")]
    assert out_lines(capsys) == [
        "linked: o/r#5 is blocked by o/r#4",
        "linked: o/r#5 is blocked by x/y#9",
        "migrated: 2 linked, 0 text only, 0 skipped, 0 prose only, 0 text-wait",
    ]
    assert forge.writes() == ["addBlockedBy", "addBlockedBy"]  # the lines are there: no body edit
    assert forge.body("o/r#5") == body


def test_s126_1_the_hub_runs_chains_py_link_from_the_checkout(tmp_path: Path) -> None:
    ran: list[tuple[list[str], Path]] = []

    def chains(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        ran.append((cmd, cwd))
        return subprocess.CompletedProcess(cmd, 0, "linked: o/r#5 is blocked by o/r#4\n", "")

    labelled: list[tuple[str, bool]] = []
    hub = linking.GhMigrateHub("o/r", tmp_path, no_graphql, chains, lambda ref, add: labelled.append((str(ref), add)))
    hub.link(LinkRef("o/r", 5), LinkRef("o/r", 4))
    hub.label(LinkRef("o/r", 5), True)
    [(cmd, cwd)] = ran
    assert cmd[1:] == [str(linking.chains_script()), "link", "o/r#5", "--blocked-by", "o/r#4"]
    assert cwd == tmp_path and labelled == [("o/r#5", True)]


def no_graphql(query: str, variables: linking.Variables) -> dict[str, Any]:
    raise AssertionError("no read expected")


# -- S-126-2


def test_s126_2_a_refused_relation_prints_text_only_and_keeps_the_line(
    ch: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(ch)
    forge.refuse_write = REFUSED
    body = "Body\n\nDepends on someone/else#2"
    forge.add("o/r#5", body)
    forge.add("someone/else#2")
    assert linking.migrate(Repo(ch, forge), dry_run=False) == 0
    assert out_lines(capsys) == [
        f"text only: o/r#5 on someone/else#2: {REFUSED}",
        "migrated: 0 linked, 1 text only, 0 skipped, 0 prose only, 1 text-wait",
    ]
    assert forge.body("o/r#5") == body
    assert forge.writes() == ["addBlockedBy", "+text-wait"]  # the refused mutation, then chains.py's label
    assert forge.labelled("o/r#5") == {TEXT_WAIT}


# -- S-126-3


def test_s126_3_lines_it_cant_carry_and_a_cycle_are_skipped_with_no_relation(
    ch: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(ch)
    forge.add("o/r#5", "Depends on #{B1}")
    forge.add("o/r#6", "Depends on #4 maybe")
    forge.add("o/r#7", "Depends on #20")
    forge.add("o/r#8", "Intro\nDepends on https://github.com/o/r/pull/21")
    forge.add("o/r#10", "Depends on #11")
    forge.add("o/r#11", "Depends on #10")
    forge.add("o/r#4")
    forge.add("o/r#20", kind="PullRequest")
    forge.add("o/r#21", kind="PullRequest")
    repo = Repo(ch, forge)
    assert linking.migrate(repo, dry_run=False) == 0
    out = out_lines(capsys)
    assert out[:6] == [
        "skipped: o/r#5 line 1: a {Bk} placeholder (UNFILLED)",
        "skipped: o/r#6 line 1: a malformed line (MALFORMED_DEPENDS)",
        "skipped: o/r#7 line 1: o/r#20 is a pull request, which takes no relation (S-017-9)",
        "skipped: o/r#8 line 2: o/r#21 is a pull request, which takes no relation (S-017-9)",
        "skipped: o/r#10 line 1: linking o/r#10 to o/r#11 closes a cycle: o/r#10 -> o/r#11 -> o/r#10",
        "skipped: o/r#11 line 1: linking o/r#11 to o/r#10 closes a cycle: o/r#11 -> o/r#10 -> o/r#11",
    ]
    assert out[-1] == "migrated: 0 linked, 0 text only, 6 skipped, 0 prose only, 6 text-wait"
    assert repo.linked == [] and forge.blocked == set()
    assert set(forge.writes()) == {"+text-wait"}  # each such line is the wait's source: labelled


def test_s126_3_a_cycle_chains_py_finds_across_repos_is_skipped(
    ch: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(ch)
    forge.add("o/r#5", "Depends on x/y#9")
    forge.add("x/y#9", "Depends on o/r#5")  # another repo's issue: only chains.py's walk reads it
    repo = Repo(ch, forge)
    assert linking.migrate(repo, dry_run=False) == 0
    out = out_lines(capsys)
    assert out[0] == "skipped: o/r#5 line 1: linking o/r#5 to x/y#9 closes a cycle: o/r#5 -> x/y#9 -> o/r#5"
    assert repo.linked == [("o/r#5", "x/y#9")] and forge.blocked == set()
    assert forge.writes() == ["+text-wait"]


# -- S-126-4


def test_s126_4_a_hold_sentence_no_line_or_relation_records_is_prose_only(
    ch: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(ch)
    forge.add("o/r#5", "Depends on #13")
    forge.add("o/r#12")
    forge.add("o/r#13")
    forge.add("o/r#14", state="CLOSED")
    forge.add("o/r#15", kind="PullRequest")
    said = ("On hold: waits on #12.", "Still waiting on #13. It waits on #14 too.", "Blocked by #15.")
    repo = Repo(ch, forge, comments={5: tuple(map(by_owner, said))})
    assert linking.migrate(repo, dry_run=False) == 0
    assert out_lines(capsys) == [
        "linked: o/r#5 is blocked by o/r#13",  # the W3 hold a line records: carried with its line
        "prose only: o/r#5 on o/r#12",
        "migrated: 1 linked, 0 text only, 0 skipped, 1 prose only, 0 text-wait",
    ]
    assert repo.linked == [("o/r#5", "o/r#13")]
    assert forge.writes() == ["addBlockedBy"]  # nothing for #12, the closed #14, or the pull request


def test_s126_4_only_a_trusted_authors_hold_sentence_is_prose_only(
    ch: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    """#2531: a hold sentence counts as triage_state.py counts it, only from an OWNER, MEMBER, or
    COLLABORATOR or the --bot-login (D-16); an author or association that can't be read counts
    as untrusted"""
    forge = Forge(ch)
    forge.add("o/r#5")
    for n in range(12, 20):
        forge.add(f"o/r#{n}")
    said = (
        Comment("mallory", "NONE", "On hold: waits on #12."),
        Comment("mallory", "CONTRIBUTOR", "On hold: waits on #13."),
        Comment("ghost", "NONE", "On hold: waits on #14."),
        Comment("amy", "OWNER", "On hold: waits on #15."),
        Comment("bea", "MEMBER", "On hold: waits on #16."),
        Comment("cy", "COLLABORATOR", "On hold: waits on #17."),
        Comment(BOT, "CONTRIBUTOR", "On hold: waits on #18."),
        Comment("shipmill-o", "NONE", "On hold: waits on #19."),  # not the --bot-login's spelling
    )
    repo = Repo(ch, forge, comments={5: said})
    assert linking.migrate(repo, dry_run=True, bot_login=BOT) == 0
    assert out_lines(capsys) == [
        *(f"prose only: o/r#5 on o/r#{n}" for n in (15, 16, 17, 18)),
        "would migrate: 0 linked, 0 text only, 0 skipped, 4 prose only, 0 text-wait",
    ]
    # without a --bot-login, the App's own sentence counts no more than any outsider's
    assert linking.migrate(repo, dry_run=True) == 0
    assert out_lines(capsys)[-1] == "would migrate: 0 linked, 0 text only, 0 skipped, 3 prose only, 0 text-wait"
    assert forge.writes() == []


# -- S-126-5


class CrossOwnerForge(Forge):
    """The forge refusing a relation to another owner's issue alone, as GitHub does"""

    def __call__(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        if query == self.ch.ADD_BLOCKED_BY and str(variables["blocking"]).startswith("I_someone/"):
            self.calls.append((query, variables))
            return {"data": None, "errors": [{"message": REFUSED, "type": "UNPROCESSABLE"}]}
        return super().__call__(query, variables)


def mixed(ch: ModuleType) -> Forge:
    forge = CrossOwnerForge(ch)
    forge.add("o/r#5", "Depends on #4")  # to link
    forge.add("o/r#4")
    forge.add("o/r#6", "Depends on #{B1}")  # to label
    forge.add("o/r#7", "Nothing", labels=(TEXT_WAIT,))  # a stale label: to unlabel
    return forge


def test_s126_5_dry_run_prints_what_it_would_write_and_writes_nothing(
    ch: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = mixed(ch)
    repo = Repo(ch, forge)
    assert linking.migrate(repo, dry_run=True) == 0
    assert out_lines(capsys) == [
        "would link: o/r#5 is blocked by o/r#4",
        "skipped: o/r#6 line 1: a {Bk} placeholder (UNFILLED)",
        "would label: o/r#6",
        "would unlabel: o/r#7",
        "would migrate: 1 linked, 0 text only, 1 skipped, 0 prose only, 1 text-wait",
    ]
    assert repo.linked == [] and forge.writes() == []


def test_s126_5_a_second_run_links_nothing_and_changes_no_label(
    ch: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = mixed(ch)
    forge.add("o/r#8", "Depends on someone/else#2")
    forge.add("someone/else#2")
    repo = Repo(ch, forge)
    assert linking.migrate(repo, dry_run=False) == 0
    first = out_lines(capsys)
    assert "linked: o/r#5 is blocked by o/r#4" in first
    assert f"text only: o/r#8 on someone/else#2: {REFUSED}" in first
    assert "added label text-wait to o/r#6" in first and "removed label text-wait from o/r#7" in first
    labels = {n: set(forge.labelled(f"o/r#{n}")) for n in (5, 6, 7, 8)}
    assert labels == {5: set(), 6: {TEXT_WAIT}, 7: set(), 8: {TEXT_WAIT}}

    forge.calls.clear()
    assert linking.migrate(repo, dry_run=False) == 0
    second = out_lines(capsys)
    assert not any(line.startswith("linked:") for line in second)
    assert not any("label" in line for line in second)
    assert [w for w in forge.writes() if w.endswith(TEXT_WAIT)] == []
    assert {n: set(forge.labelled(f"o/r#{n}")) for n in (5, 6, 7, 8)} == labels
    assert second[-1] == "migrated: 0 linked, 1 text only, 1 skipped, 0 prose only, 2 text-wait"


# -- S-126-6


def test_s126_6_a_write_failing_for_another_reason_exits_1_naming_the_pair(
    ch: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(ch)
    forge.add("o/r#5", "Depends on #4")
    forge.add("o/r#4")
    forge.add("o/r#6", "Depends on #4")
    forge.relation_error = ("write", {"message": "Something went wrong while executing your query", "type": "INTERNAL"})
    repo = Repo(ch, forge)
    assert linking.migrate(repo, dry_run=False) == 1
    captured = capsys.readouterr()
    assert "error: linking o/r#5 to o/r#4 failed: gh: Something went wrong" in captured.err
    assert repo.linked == [("o/r#5", "o/r#4")]  # it stops at the first failure
    assert captured.out.splitlines()[-1].startswith("migrated: 0 linked")


def test_s126_6_a_label_write_that_fails_exits_1_naming_the_issue(
    ch: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(ch)
    forge.add("o/r#6", "Depends on #{B1}")
    repo = Repo(ch, forge, broken_label=True)
    assert linking.migrate(repo, dry_run=False) == 1
    assert "error: adding text-wait on o/r#6 failed: gh api -X POST" in capsys.readouterr().err


# -- S-126-7


def test_s126_7_after_migrate_text_wait_marks_exactly_the_issues_with_an_unrecorded_line(
    ch: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(ch)
    forge.add("o/r#1", "Depends on #2", labels=(TEXT_WAIT,))  # linked now: the label goes
    forge.add("o/r#2")
    forge.add("o/r#3", "Depends on #{B1}\nDepends on #2")  # one line linked, the placeholder left
    forge.add("o/r#4", "Depends on #30")  # a pull request
    forge.add("o/r#30", kind="PullRequest")
    forge.add("o/r#5", "Plain", labels=(TEXT_WAIT, "bug"))  # stale
    forge.add("o/r#6", "Depends on #2 and #404")  # #404 can't be read
    forge.add("o/r#7", "Depends on #2", labels=("bug",))
    assert linking.migrate(Repo(ch, forge), dry_run=False) == 0
    for (owner, name, number), item in forge.issues.items():
        if (owner, name) != HOME or item["type"] != "Issue":
            continue
        me = item["id"]
        recorded = {ch.parse_ref(b.removeprefix("I_")).key for a, b in forge.blocked if a == me}
        left = ch.unrecorded(item["body"], ch.Ref(owner, name, number), recorded)  # chains.py's own rule
        assert (TEXT_WAIT in forge.carried[me]) == bool(left), (number, left)
    assert forge.labelled("o/r#5") == {"bug"} and forge.labelled("o/r#7") == {"bug"}
    assert TEXT_WAIT in forge.labelled("o/r#6")


# -- the hub's reads


def page(nodes: list[dict[str, Any]], cursor: str | None) -> dict[str, Any]:
    return {"pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor}, "nodes": nodes}


def node(number: int, body: str, comments: dict[str, Any], blocked: Sequence[str] = ()) -> dict[str, Any]:
    related = [
        {"number": int(r.partition("#")[2]), "repository": {"nameWithOwner": r.partition("#")[0]}} for r in blocked
    ]
    return {
        "number": number,
        "body": body,
        "labels": page([{"name": TEXT_WAIT}], None),
        "blockedBy": page(related, None),
        "subIssues": page([], None),
        "comments": comments,
    }


@dataclass
class Graphql:
    """GitHub's answers to the hub's queries, each call recorded"""

    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    def __call__(self, query: str, variables: linking.Variables) -> dict[str, Any]:
        self.calls.append((query, dict(variables)))
        if query == linking.OPEN_ISSUES:
            if "cursor" not in variables:
                bot: dict[str, Any] = {"__typename": "Bot", "login": "shipmill-o"}
                said = [{"body": "a", "author": bot, "authorAssociation": "NONE"}]
                first = node(5, "Depends on #4", page(said, "c1"), ["X/Y#9"])
                return {"data": {"repository": {"issues": page([first], "p1")}}}
            return {"data": {"repository": {"issues": page([node(6, "", page([], None))], None)}}}
        if query == linking.COMMENTS:
            assert variables["number"] == 5 and variables["cursor"] == "c1"
            more: list[dict[str, Any]] = [
                {"body": "b", "author": {"__typename": "User", "login": "amy"}, "authorAssociation": "MEMBER"},
                {"body": "c", "author": None, "authorAssociation": None},  # a deleted account's
            ]
            return {"data": {"repository": {"issue": {"comments": page(more, None)}}}}
        assert query == linking.kinds_query(3)
        data = {
            "r0": {"issueOrPullRequest": {"__typename": "Issue", "state": "OPEN"}},
            "r1": {"issueOrPullRequest": {"__typename": "PullRequest", "state": "MERGED"}},
            "r2": None,
        }
        return {"data": data, "errors": [{"type": "NOT_FOUND", "path": ["r2", "issueOrPullRequest"], "message": "no"}]}


def test_the_hub_reads_every_open_issue_its_comments_and_what_the_lines_name(tmp_path: Path) -> None:
    graphql = Graphql()
    hub = linking.GhMigrateHub("o/r", tmp_path, graphql, no_chains, no_label)
    first, second = hub.open_issues()
    said = (Comment(BOT, "NONE", "a"), Comment("amy", "MEMBER", "b"), Comment("ghost", "NONE", "c"))
    assert first == OpenIssue(
        LinkRef("o/r", 5), "Depends on #4", frozenset({TEXT_WAIT}), frozenset({("x/y", 9)}), frozenset(), said
    )
    assert "author { __typename login } authorAssociation" in linking.OPEN_ISSUES
    assert "author { __typename login } authorAssociation" in linking.COMMENTS
    assert second.ref == LinkRef("o/r", 6) and second.comments == ()
    kinds = hub.kinds([LinkRef("o/r", 4), LinkRef("o/r", 7), LinkRef("O/R", 4), LinkRef("o/r", 404)])
    assert kinds == {("o/r", 4): Found.OPEN_ISSUE, ("o/r", 7): Found.PULL_REQUEST, ("o/r", 404): Found.UNREADABLE}
    assert graphql.calls[-1][1] == {
        "o0": "o",
        "n0": "r",
        "k0": 4,
        "o1": "o",
        "n1": "r",
        "k1": 7,
        "o2": "o",
        "n2": "r",
        "k2": 404,
    }


def test_the_hub_fails_on_an_error_that_is_no_unreadable_item_and_on_a_connection_past_a_page(tmp_path: Path) -> None:
    def limited(query: str, variables: linking.Variables) -> dict[str, Any]:
        return {"data": None, "errors": [{"type": "RATE_LIMITED", "message": "API rate limit exceeded"}]}

    hub = linking.GhMigrateHub("o/r", tmp_path, limited, no_chains, no_label)
    with pytest.raises(ReleaseError, match="API rate limit exceeded"):
        hub.open_issues()
    with pytest.raises(ReleaseError, match="RATE_LIMITED"):
        hub.kinds([LinkRef("o/r", 4)])

    def crowded(query: str, variables: linking.Variables) -> dict[str, Any]:
        many = node(5, "", page([], None))
        many["blockedBy"]["pageInfo"]["hasNextPage"] = True
        return {"data": {"repository": {"issues": page([many], None)}}}

    with pytest.raises(ReleaseError, match="more than 100 blockedBy"):
        linking.GhMigrateHub("o/r", tmp_path, crowded, no_chains, no_label).open_issues()


def no_chains(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    raise AssertionError("no link expected")


def no_label(ref: LinkRef, add: bool) -> None:
    raise AssertionError("no label expected")


# -- the command


@pytest.mark.parametrize(
    ("args", "named"),
    [
        (["link", "--migrate", "#5"], "takes no a REF"),
        (["link", "--migrate", "--blocked-by", "#4"], "takes no --blocked-by"),
        (["link", "--migrate", "--no-text"], "takes no --no-text"),
        (["link", "#5", "--blocked-by", "#4", "--dry-run"], "--dry-run goes with link --migrate"),
        (["link", "#5"], "link takes a REF and one of --blocked-by and --child, or --migrate"),
        (["link", "--blocked-by", "#4"], "link takes a REF"),
    ],
)
def test_a_mixed_link_is_refused_before_any_read(tmp_path: Path, args: list[str], named: str) -> None:
    def chains(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        raise AssertionError("nothing runs")

    with pytest.raises(ReleaseError, match=named):
        main(["--repo", str(tmp_path), *args], chains=chains)


HOST_CONFIG = '[agents]\nprompt = "/t"\nidentity = "host"\n'


@dataclass
class FakeGh:
    """gh as `shipmill gh` runs it for link --migrate: o/r's open issues and what they name"""

    calls: list[list[str]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        args = list(argv[1:])
        self.calls.append(args)
        query = next((a.removeprefix("query=") for a in args if a.startswith("query=")), "")
        if query == linking.OPEN_ISSUES:
            nodes = [node(5, "Depends on #4", page([], None)), node(6, "Plain", page([], None))]
            return 0, json.dumps({"data": {"repository": {"issues": page(nodes, None)}}})
        if query == linking.kinds_query(1):
            return 0, json.dumps({"data": {"r0": {"issueOrPullRequest": {"__typename": "Issue", "state": "OPEN"}}}})
        if args[:4] == ["api", "--silent", "-X", "DELETE"]:
            return 0, ""
        raise AssertionError(f"unexpected gh {args}")


def cli(
    root: Path, host: Host, gh: Callable[[Sequence[str], Mapping[str, str]], tuple[int, str]], chains: Any, *args: str
) -> int:
    return main(
        ["--repo", str(root), "link", "--migrate", *args],
        api=MintApi(expires_from=dt.datetime.now(dt.UTC)),
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_capture=gh,
        chains=chains,
    )


@pytest.fixture
def host(tmp_path: Path) -> Host:
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    executable(fakes / "gh", FAKE_GH)
    record = tmp_path / "record"
    record.mkdir()
    return Host(fakes, record, guarded_home(tmp_path / "home"))


def test_s126_5_the_command_dry_run_reads_through_shipmill_gh_and_writes_nothing(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, HOST_CONFIG, "https://github.com/o/r.git")
    gh = FakeGh()
    assert cli(root, host, gh, no_chains, "--dry-run") == 0
    assert capsys.readouterr().out.splitlines() == [
        "would link: o/r#5 is blocked by o/r#4",
        "would unlabel: o/r#5",
        "would unlabel: o/r#6",
        "would migrate: 1 linked, 0 text only, 0 skipped, 0 prose only, 0 text-wait",
    ]
    assert all(call[:2] == ["api", "graphql"] for call in gh.calls)


def test_s126_1_the_command_links_through_chains_py_and_labels_through_shipmill_gh(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, HOST_CONFIG, "https://github.com/o/r.git")
    ran: list[list[str]] = []

    def chains(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        ran.append(cmd[2:])
        said = "linked: o/r#5 is blocked by o/r#4\nremoved label text-wait from o/r#5\n"
        return subprocess.CompletedProcess(cmd, 0, said, "")

    gh = FakeGh()
    assert cli(root, host, gh, chains) == 0
    assert ran == [["link", "o/r#5", "--blocked-by", "o/r#4"]]
    assert capsys.readouterr().out.splitlines() == [
        "linked: o/r#5 is blocked by o/r#4",
        "removed label text-wait from o/r#6",
        "migrated: 1 linked, 0 text only, 0 skipped, 0 prose only, 0 text-wait",
    ]
    assert gh.calls[-1] == ["api", "--silent", "-X", "DELETE", "repos/o/r/issues/6/labels/text-wait"]


@dataclass
class AppGh:
    """gh as `shipmill gh` runs it as the App: one open issue of romamo/demo whose one comment is
    the App's hold sentence, which GitHub gives the association CONTRIBUTOR"""

    calls: list[list[str]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        args = list(argv[1:])
        self.calls.append(args)
        query = next((a.removeprefix("query=") for a in args if a.startswith("query=")), "")
        if query == linking.OPEN_ISSUES:
            app = {"__typename": "Bot", "login": "demo-agent"}
            said = [{"body": "On hold: waits on #18.", "author": app, "authorAssociation": "CONTRIBUTOR"}]
            nodes = [node(5, "Plain", page(said, None))]
            return 0, json.dumps({"data": {"repository": {"issues": page(nodes, None)}}})
        if query == linking.kinds_query(1):
            return 0, json.dumps({"data": {"r0": {"issueOrPullRequest": {"__typename": "Issue", "state": "OPEN"}}}})
        raise AssertionError(f"unexpected gh {args}")


def test_s126_4_the_command_counts_the_apps_own_hold_sentence(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    """#2531: `link --migrate` reads the App's bot login as `shipmill status` does and passes it,
    so the App's hold sentence, association CONTRIBUTOR, is trusted (D-16) and prose only"""
    root = checkout(tmp_path, WITH_APP)
    key = host.home / ".config" / "shipmill" / f"app-{APP_ID}.pem"
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text("not a real key\n", encoding="utf-8")
    key.chmod(0o600)
    gh = AppGh()
    assert cli(root, host, gh, no_chains, "--dry-run") == 0
    assert capsys.readouterr().out.splitlines() == [
        "prose only: romamo/demo#5 on romamo/demo#18",
        "would unlabel: romamo/demo#5",
        "would migrate: 0 linked, 0 text only, 0 skipped, 1 prose only, 0 text-wait",
    ]
    assert all(call[:2] == ["api", "graphql"] for call in gh.calls)
