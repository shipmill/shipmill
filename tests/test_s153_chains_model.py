"""Spec 153's chain walk (#2835): the moved chains.py reads `model.ItemRef` and `model.Kind`, with
the read's trust apart from the kind, and every row keeps what it printed before, adding `kind`
and `trusted`"""

import collections
import contextlib
import dataclasses
import io
import json
import typing
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.cli import main as shipmill
from shipmill.model import ItemRef, Kind
from shipmill.scripts import chains

from . import threads
from .test_chain_impact import NOW
from .test_chain_views import MID, OLD, RECENT
from .test_chain_views import Forge as ViewsForge
from .test_chains_show import GATED, UNGATED
from .test_status_item import Fake
from .test_status_picture import host, repo_with_release

# S-153-7: what each scenario printed on main before this change, the rows without kind and trusted
GOLDEN = Path(__file__).resolve().parent / "fixtures" / "chains-153-main.json"
ADDED = ("kind", "trusted")  # the two keys each row adds (S-153-6)


class Forge(ViewsForge):
    """The views' fake forge, whose pull request has an author and a body when given them, as
    GitHub reads one, and its waits-on pairs (S-160-23: they are its holds), and whose repos have no
    config unless given one"""

    def __init__(self, ch: ModuleType) -> None:
        super().__init__(ch)
        self.configs = configs()

    def pull(self, ref: str, state: str = "OPEN", **fields: Any) -> None:
        super().pull(ref, state)
        self.items[chains_key(ref)] |= fields

    def node(self, item: dict[str, Any], native: bool) -> dict[str, Any]:
        found = super().node(item, native)
        if item["type"] == "PullRequest" and "author" in item:
            author, association = item["author"]
            found |= {"author": {"__typename": "User", "login": author}, "authorAssociation": association}
            found |= {"body": item.get("body", "")}
        if item["type"] == "PullRequest":  # S-160-23: what it depends on, the App's waits-on pairs
            found |= {"comments": {"nodes": [pair(on, item["repo"], i) for i, on in enumerate(item.get("waits", ()))]}}
        return found


def pair(on: str, repo: str, at: int) -> dict[str, Any]:
    """The comment `shipmill wait` posts as the --bot-login on a pull request of repo waiting on on"""
    return {
        "databaseId": 900 + at,
        "body": threads.waits_on(on, "it lands first", repo=repo),
        "createdAt": "2026-10-01T00:00:00Z",
        "author": {"__typename": "User", "login": "shipmill-app"},  # the --bot-login, a login of its own
        "authorAssociation": "NONE",
    }


def chains_key(ref: str) -> tuple[str, str, int]:
    repo, _, number = ref.partition("#")
    owner, _, name = repo.partition("/")
    return owner.lower(), name.lower(), int(number)


def configs(**given: str | None) -> collections.defaultdict[str, str | None]:
    """Each repo's config, by its owner/name in lower case; a repo not given has none"""
    return collections.defaultdict(lambda: None, {repo.replace("__", "/"): text for repo, text in given.items()})


# -- the scenarios: the existing tests' fixtures, and the spellings and orders this change touches


def chain(forge: Forge) -> None:  # test_chains_show's S-017-18 chain
    forge.issue("o/a#1", state="CLOSED", reason="COMPLETED", body="Depends on o/b#2")
    forge.issue("o/b#2", blocked_by=["o/a#1"], blocking=["o/a#3"])
    forge.issue("o/a#3", labels=["human"], assignees=["alice", "bob"], body="Depends on O/B#2", blocking=["o/c#4"])
    forge.issue("o/c#4", blocked_by=["o/a#3"], parent="o/c#5")
    forge.issue("o/c#5", children=["o/c#4"])
    forge.issue("o/c#6", body="Depends on o/a#9")
    forge.configs = configs(o__b=GATED)


def no_gate(forge: Forge) -> None:  # S-017-19
    forge.issue("o/r#9", body="Depends on x/up#1\nDepends on x/none#2\n- Depends on x/none#3")
    forge.issue("x/up#1")
    forge.issue("x/none#2")
    forge.issue("x/none#3")
    forge.configs = configs(o__r=GATED, x__up=UNGATED)


def unreadable(forge: Forge) -> None:
    forge.issue("o/r#1", body="Depends on x/secret#4\nDepends on o/r#2")
    forge.issue("o/r#2", state="CLOSED", body="Depends on o/r#5")
    forge.issue("o/r#5", state="CLOSED")


def trusted(forge: Forge) -> None:  # the collaborator of the origin, the bot, a deleted author
    forge.issue("o/r#1", body="Depends on x/b#2\nDepends on x/b#3\nDepends on x/b#4\nDepends on x/b#6")
    forge.issue("x/b#6", author=("ghost", "NONE"), body="Depends on x/b#10")
    forge.issue("x/b#2", author=("bob", "NONE"), body="Depends on x/b#7")
    forge.issue("x/b#3", author=("bob", "NONE"))
    forge.issue("x/b#4", author=("O", "NONE"), body="Depends on x/b#8")
    forge.issue("x/b#7", author=("app[bot]", "NONE"), body="Depends on x/b#9\nDepends on o/r#5")
    forge.issue("x/b#8", author=("other[bot]", "OWNER"), body="Depends on x/b#10")
    forge.issue("x/b#9", state="CLOSED", author=("bob", "NONE"))
    forge.issue("o/r#5", author=("eve", "NONE"), body="Depends on x/b#10")
    forge.collaborators = {("o/r", "bob")}
    forge.configs = configs(x__b=GATED)


def outsider(forge: Forge) -> None:  # an outsider's issue and pull request, read for their state alone
    forge.issue("o/r#1", body="Depends on evil/x#9\nDepends on evil/x#10", updated=OLD)
    forge.issue("evil/x#9", author=("mallory", "NONE"), body="Depends on o/r#7", more="labels")
    forge.pull("evil/x#10", author=("mallory", "NONE"), waits=("o/r#7",))
    forge.issue("o/r#7")
    forge.issue("o/r#8", author=("shipmill-app", "NONE"), body="Depends on o/r#1")
    forge.pull("o/r#11", author=("alice", "OWNER"), waits=("o/r#1",))
    forge.issue("o/r#12", body="Depends on o/r#11")
    forge.configs = configs(o__r=GATED)


def cycle(forge: Forge) -> None:  # o/r#1 -> o/r#2 -> o/r#3 -> o/r#1, o/r#9 waiting on the loop
    forge.issue("o/r#1", body="Depends on o/r#2")
    forge.issue("o/r#2", body="Depends on o/r#3")
    forge.issue("o/r#3", body="Depends on o/r#1")
    forge.issue("o/r#9", body="Depends on o/r#1")


def views(forge: Forge) -> None:  # test_chain_views' chain, with its milestones and idle days
    forge.issue("o/r#1", updated=OLD, milestone="v1")
    forge.issue("o/r#2", body="Depends on o/r#1", milestone="v1", updated=RECENT)
    forge.issue("o/r#3", body="Depends on o/r#2", milestone="v2")
    forge.issue("o/r#4", body="Depends on o/r#1")
    forge.issue("o/r#5", updated=MID, labels=["role:infra"])
    forge.issue("o/r#6", body="Depends on o/r#5")
    forge.issue("o/r#9", updated=OLD)
    forge.issue("o/r#7", body="Depends on o/r#9")
    forge.issue("o/r#8", body="Depends on o/r#9")
    forge.milestones = {"o/r": [(1, "v1", "OPEN"), (2, "v2", "OPEN")]}
    forge.configs = configs(o__r=GATED)


def spellings(forge: Forge) -> None:
    """Owners and names in mixed case, with a dot, a hyphen and an underscore, named by Depends on
    lines in another spelling than GitHub's own, and repos whose owner is a prefix of another's: a
    '-' or '.' sorts before '/' in the whole repo, after the end of the owner in owner then name"""
    forge.issue(
        "o/r#1",
        body="Depends on my.org/Re_Po-x#3, MY.ORG/re_po-X#4\nDepends on ab/x#5\nDepends on ab-c/x#5\n"
        "Depends on ab.c/x#5\nDepends on ab_c/x#5",
        updated=OLD,
    )
    forge.issue("My.Org/Re_Po-X#3", updated=OLD, milestone="m")
    forge.issue("My.Org/Re_Po-X#4", updated=OLD, body="Depends on https://github.com/AB/X/issues/5")
    for repo in ("ab/x", "ab-c/x", "ab.c/x", "ab_c/x"):
        forge.issue(f"{repo}#5", updated=OLD)
    # a cycle across those repos: its loop starts at the least reference, owner then name
    forge.issue("ab/x#7", body="Depends on ab-c/x#7", updated=OLD)
    forge.issue("ab-c/x#7", body="Depends on ab.c/x#7", updated=OLD)
    forge.issue("ab.c/x#7", body="Depends on ab/x#7", updated=OLD)
    forge.issue("o/r#2", body="Depends on ab.c/x#7\nDepends on ab-c/x#5", updated=OLD)


def malformed(forge: Forge) -> None:
    forge.issue("o/r#1", body="Depends on o/r#2 after o/r#3 lands\nDepends on o/r#4")
    forge.issue("o/r#2", state="CLOSED")
    forge.issue("o/r#3")
    forge.issue("o/r#4")
    forge.configs = configs(o__r=UNGATED)


def no_native(forge: Forge) -> None:  # S-017-5: a forge without relations
    forge.refuse_native = True
    forge.issue("o/r#1", body="Depends on o/r#2", blocked_by=["o/r#9"])
    forge.issue("o/r#2", body="Depends on o/r#3")
    forge.issue("o/r#3", state="CLOSED")
    forge.issue("o/r#9")
    forge.configs = configs(o__r=GATED)


VIEWS = ("show", "impact", "stalled")
TRUST = ("--trusted-only", "--bot-login", "shipmill-app")
SCENARIOS: dict[str, tuple[Callable[[Forge], None], list[list[str]]]] = {
    "chain": (chain, [[v, "o/b#2"] for v in VIEWS]),
    "no_gate": (no_gate, [[v, "o/r#9"] for v in VIEWS]),
    "unreadable": (unreadable, [[v, "o/r#1"] for v in VIEWS] + [["show", "x/secret#4"]]),
    "trusted": (
        trusted,
        [[v, "o/r#1", "--trusted-only", "--bot-login", "app[bot]"] for v in VIEWS] + [["show", "o/r#1"]],
    ),
    "outsider": (outsider, [[v, "o/r#1", "o/r#8", "o/r#12", *TRUST] for v in VIEWS] + [["show", "o/r#1", "o/r#12"]]),
    "cycle": (cycle, [[v, "o/r#9"] for v in VIEWS]),
    "views": (
        views,
        [
            ["impact", "o/r#3", "o/r#4", "o/r#6", "o/r#7", "o/r#8"],
            ["impact", "--repo", "o/r"],
            ["stalled", "--repo", "o/r"],
            ["stalled", "--repo", "o/r", "--days", "1"],
            ["path", "--repo", "o/r", "--milestone", "v1"],
            ["path", "--repo", "O/R", "--milestone", "v2"],
            ["path", "--repo", "o/r", "--milestone", "v9"],
            ["show", "o/r#3", "o/r#7"],
        ],
    ),
    "spellings": (
        spellings,
        [[v, "o/r#1", "o/r#2"] for v in VIEWS] + [["impact", "O/R#1", "ab/x#7"], ["show", "Ab.C/X#7"]],
    ),
    "malformed": (malformed, [[v, "o/r#1"] for v in VIEWS]),
    "no_native": (no_native, [[v, "o/r#1"] for v in VIEWS]),
}


def ran(forge: Forge, argv: list[str]) -> dict[str, Any]:
    """One run of the chain walk's command on the forge: its exit code, its stdout (parsed, with
    --json) and its stderr"""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = chains.main(argv, run=forge, contents=forge.config, standing=forge.standing, now=NOW)
        except SystemExit as exited:
            code = int(exited.code or 0)
    printed: Any = out.getvalue()
    if "--json" in argv and code != 2:
        printed = json.loads(printed) if printed.strip() else printed
    return {"code": code, "out": printed, "err": err.getvalue()}


def outputs() -> dict[str, list[dict[str, Any]]]:
    """Every scenario's runs, each command as a table and with --json"""
    found: dict[str, list[dict[str, Any]]] = {}
    for name, (setup, commands) in SCENARIOS.items():
        runs = []
        for argv in commands:
            for given in (argv, [*argv, "--json"]):
                forge = Forge(chains)
                setup(forge)
                runs.append({"argv": given, **ran(forge, given)})
        found[name] = runs
    return found


def without_added(printed: Any) -> Any:
    """--json's object with each row's kind and trusted taken out"""
    if not isinstance(printed, dict):
        return printed
    return {**printed, "rows": [{k: v for k, v in row.items() if k not in ADDED} for row in printed["rows"]]}


def test_s153_7_every_other_key_line_and_exit_code_of_the_walks_views_is_as_on_main() -> None:
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    now = outputs()
    assert list(now) == list(golden)
    for name, runs in now.items():
        assert len(runs) == len(golden[name]), name
        for run, before in zip(runs, golden[name], strict=True):
            assert run["argv"] == before["argv"]
            where = f"{name}: {' '.join(run['argv'])}"
            assert (run["code"], run["err"]) == (before["code"], before["err"]), where
            assert without_added(run["out"]) == before["out"], where
            if isinstance(run["out"], dict):  # each row adds exactly the two keys
                old_rows = before["out"]["rows"]
                assert [set(r) - set(o) for r, o in zip(run["out"]["rows"], old_rows, strict=True)] == [
                    set(ADDED)
                ] * len(old_rows), where


def rows_of(argv: list[str], setup: Callable[[Forge], None]) -> tuple[int, dict[str, dict[str, Any]], str]:
    forge = Forge(chains)
    setup(forge)
    found = ran(forge, [*argv, "--json"])
    table = ran(forge, argv)
    return found["code"], {row["ref"]: row for row in found["out"]["rows"]}, table["out"]


def test_s153_6_an_untrusted_issue_reads_kind_issue_and_trusted_false_its_state_untrusted_as_on_main(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, rows, table = rows_of(["show", "o/r#1", "o/r#8", *TRUST], outsider)
    assert code == 0
    issue = rows["evil/x#9"]
    assert (issue["kind"], issue["trusted"]) == ("issue", False)
    assert (issue["state"], issue["waiting_for"], issue["title"], issue["executor"]) == (
        "UNTRUSTED",
        "untrusted",
        None,
        None,
    )
    assert "evil/x#9 UNTRUSTED" in table.splitlines()
    # an outsider's pull request: its kind, not trusted, its state as GitHub gives it, its lines unread
    pull = rows["evil/x#10"]
    assert (pull["kind"], pull["trusted"], pull["state"], pull["holds"], pull["waits_on"]) == (
        "pull",
        False,
        "OPEN",
        [],
        [],
    )
    assert (rows["o/r#1"]["kind"], rows["o/r#1"]["trusted"], rows["o/r#1"]["state"]) == ("issue", True, "BLOCKED")
    # shipmill status --item on an issue the same outsider opened reads its kind, issue
    root = repo_with_release(tmp_path / "repo")
    item: dict[str, object] = {
        "__typename": "Issue",
        "comments": {"nodes": []},
        "closedByPullRequestsReferences": {"nodes": []},
        "author": {"__typename": "User", "login": "mallory"},
        "authorAssociation": "NONE",
    }
    capsys.readouterr()
    assert shipmill(["--repo", str(root), "status", "--item", "4", "--json"], state=Fake(item), login=host) == 0
    assert json.loads(capsys.readouterr().out)["kind"] == "issue"


def test_s153_6_an_unreadable_item_reads_kind_and_trusted_null_and_a_trusted_one_true() -> None:
    _, rows, table = rows_of(["show", "o/r#1"], unreadable)
    secret = rows["x/secret#4"]
    assert (secret["kind"], secret["trusted"], secret["state"], secret["waiting_for"]) == (
        None,
        None,
        "UNREADABLE",
        "unreadable",
    )
    assert "x/secret#4 UNREADABLE" in table.splitlines()
    assert [(r["kind"], r["trusted"]) for ref, r in rows.items() if ref != "x/secret#4"] == [("issue", True)] * 3

    # without --trusted-only every item read is trusted, a pull request's too
    def pulls(forge: Forge) -> None:
        forge.issue("o/r#1", body="Depends on evil/x#10")
        forge.pull("evil/x#10", author=("mallory", "NONE"), waits=("o/r#7",))
        forge.issue("o/r#7", author=("mallory", "NONE"))

    _, everyone, _ = rows_of(["show", "o/r#1"], pulls)
    assert [(r["kind"], r["trusted"]) for r in everyone.values()] == [("issue", True), ("pull", True), ("issue", True)]
    assert everyone["evil/x#10"]["holds"] == ["o/r#7"]
    _, outsiders, _ = rows_of(["show", "o/r#1", "--trusted-only"], pulls)
    assert [(r["kind"], r["trusted"], r["state"]) for r in outsiders.values()] == [
        ("issue", True, "BLOCKED"),
        ("pull", False, "OPEN"),
    ]


SPELLED = ("Mixed/Case", "my.org/re.po", "a-b/c-d", "under_score/x_y", "MY.Org/Re_Po-X")


def test_s153_5_the_moved_module_declares_no_reference_or_kind_of_its_own() -> None:
    declared = [
        value
        for value in vars(chains).values()
        if isinstance(value, type) and value.__module__ == chains.__name__ and dataclasses.is_dataclass(value)
    ]
    assert declared, "the module's records are dataclasses"
    for record in declared:
        names = {f.name for f in dataclasses.fields(record)}
        assert not {"repo", "number"} <= names, record
        assert not {"owner", "name", "number"} <= names, record
    assert not hasattr(chains, "Ref")
    item, issue = typing.get_type_hints(chains.Item), typing.get_type_hints(chains.Issue)
    assert item["ref"] is ItemRef and issue["ref"] is ItemRef
    assert item["kind"] == Kind | None and issue["kind"] is Kind
    assert item["trusted"] == bool | None
    assert item["holds"] == tuple[tuple[ItemRef, str | None], ...] and item["waited_on_by"] == tuple[ItemRef, ...]


@pytest.mark.parametrize("spelled", SPELLED)
def test_s153_5_a_reference_read_from_a_node_and_a_depends_on_line_is_the_model_s(spelled: str) -> None:
    ref = ItemRef(spelled, 7)
    node = chains.ref_of({"repository": {"nameWithOwner": spelled}, "number": 7})
    assert type(node) is ItemRef and node == ref and str(node) == f"{spelled}#7"
    assert chains.parse_ref(f"{spelled}#7") == ref and str(chains.parse_ref(f"{spelled}#7")) == f"{spelled}#7"
    forge = Forge(chains)
    forge.issue("o/r#1", body=f"Depends on {spelled}#7\nDepends on https://github.com/{spelled}/issues/8")
    forge.issue(f"{spelled.swapcase()}#7")  # GitHub's own spelling of it differs in case
    reader = chains.Reader(forge, forge.standing)
    walked, items = chains.walk(reader, [ItemRef("o/r", 1)])
    held = [hold for hold, _ in walked[0].holds]
    assert held == [ref, ItemRef(spelled, 8)] and all(type(hold) is ItemRef for hold in held)
    assert [str(hold) for hold in held] == [f"{spelled}#7", f"{spelled}#8"]  # as the line spells them
    for item in items.values():
        assert type(item.ref) is ItemRef and (item.kind is None or isinstance(item.kind, Kind))
    assert items[ref].ref == ref and str(items[ref].ref) == f"{spelled.swapcase()}#7"  # as GitHub spells it


def test_a_depends_on_line_naming_hash_zero_holds_nothing_and_never_raises() -> None:
    """A #0, which triage_state.py's DEPENDENCY reads and no model.ItemRef holds, names no item:
    the walk reads it as no hold rather than stopping the run"""
    forge = Forge(chains)
    forge.issue("o/r#1", body="Depends on #0, o/r#2\nDepends on x/y#0")
    forge.issue("o/r#2")
    forge.configs = configs(o__r=GATED)
    found = ran(forge, ["show", "o/r#1", "--json"])
    assert found["code"] == 0 and [r["ref"] for r in found["out"]["rows"]] == ["o/r#1", "o/r#2"]
    assert found["out"]["rows"][0]["holds"] == ["o/r#2"]
