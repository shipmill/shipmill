"""Spec 151: one label name, compared case-blind in one place (`model.LabelName`, `model.Labels`)"""

import ast
import datetime as dt
import json
import subprocess
import typing
from pathlib import Path
from typing import Any

import pytest

from shipmill import answer as answer_mod
from shipmill import github, item_list, model
from shipmill.domain.gate import pull_change
from shipmill.domain.items.credit import FiledIssue
from shipmill.domain.items.pool_item import PoolItem
from shipmill.errors import ReleaseError
from shipmill.forge.credit_reads import issue_of
from shipmill.label_registry import (
    NAME_LIMIT,
    NEEDS_DECISION,
    REGISTRY,
    Color,
    Description,
    Label,
    Prefix,
    Wanted,
    Writer,
    WriterKind,
)
from shipmill.model import LabelName, Labels
from shipmill.policy.land_window import LandWindow
from shipmill.status import Pull, read_pulls

from . import source_tree
from .conftest import Repo
from .test_app_gh_merge import CODE, MERGES, FakeReads, Reader, Runner, connected, gh, sent_to_gh
from .test_gate_walk import changed, graphql_answer, pull
from .test_land_window import window

SRC = Path(model.__file__).parent
ROOT = SRC.parent.parent
REPO = "acme/app"
WHEN = dt.datetime(2026, 12, 13, tzinfo=dt.UTC)


# -- S-151-1: the label name -------------------------------------------------------------------


def test_s151_1_a_label_name_compares_and_hashes_by_its_key_and_prints_its_spelling() -> None:
    name = LabelName("Needs-Decision")
    assert name == LabelName("needs-decision")
    assert hash(name) == hash(LabelName("needs-decision"))
    assert len({name, LabelName("NEEDS-DECISION")}) == 1
    assert str(name) == "Needs-Decision"
    assert name.key == "needs-decision"
    assert name != LabelName("needs-decisions")


def test_s151_1_starts_is_a_prefix_s_group_in_any_case_and_longer_than_it() -> None:
    assert LabelName("Role:Maintainer").starts("role:")
    assert LabelName("role:infra").starts("ROLE:")
    assert not LabelName("role:").starts("role:")
    assert not LabelName("human").starts("role:")


def test_s151_1_an_empty_label_name_raises() -> None:
    with pytest.raises(ValueError):
        LabelName("")


# -- S-151-2: the labels an item carries -------------------------------------------------------


def test_s151_2_labels_hold_a_name_by_key_and_keep_github_s_spelling_and_order() -> None:
    labels = Labels.of(["Needs-Decision", "Text-Wait"])
    assert "needs-decision" in labels
    assert LabelName("TEXT-WAIT") in labels
    assert NEEDS_DECISION in labels
    assert "blocked" not in labels
    assert "" not in labels
    assert labels.names == ("Needs-Decision", "Text-Wait")
    roles = Labels.of(["bug", "Role:Maintainer", "role:infra"])
    assert roles.prefixed("role:") == (LabelName("Role:Maintainer"), LabelName("role:infra"))
    assert [str(n) for n in roles.prefixed("role:")] == ["Role:Maintainer", "role:infra"]
    assert not Labels() and not Labels.of([])
    assert labels and len(labels) == 2


# -- S-151-3: the registry takes the model's label name ----------------------------------------


def classes(name: str) -> set[str]:
    module = ast.parse((SRC / f"{name}.py").read_text(encoding="utf-8"))
    return {n.name for n in module.body if isinstance(n, ast.ClassDef)}


def record(name: str) -> Label:
    return Label(
        LabelName(name),
        "A test label.",
        Writer(frozenset({WriterKind.PERSON}), ()),
        ("test",),
        public=False,
        color=Color("ededed"),
        description=Description("A test label"),
        wanted=Wanted.NEVER,
    )


def test_s151_3_the_registry_declares_no_label_name_and_its_records_hold_the_model_s() -> None:
    assert "LabelName" not in classes("label_registry")
    # spec 166: LabelName is lifted into domain.items.label, and model imports it back
    assert "LabelName" in classes("domain/items/label") and model.LabelName is LabelName
    names = [label.identity for label in REGISTRY if not isinstance(label.identity, Prefix)]
    assert any(type(i) is LabelName for i in names)
    assert REGISTRY.by_name("Needs-Decision") is REGISTRY.by_name(NEEDS_DECISION)
    assert REGISTRY.by_name("Needs-Decision").identity == LabelName("needs-decision")
    assert REGISTRY.covering("Role:Infra") is REGISTRY.by_prefix("role:")


@pytest.mark.parametrize("name", ["x" * (NAME_LIMIT + 1), " padded", "padded "])
def test_s151_3_a_record_s_name_still_keeps_github_s_limit(name: str) -> None:
    with pytest.raises(ValueError, match="no label name"):
        record(name)
    assert record("x" * NAME_LIMIT).names == ("x" * NAME_LIMIT,)


def imports_of(nodes: list[ast.stmt]) -> set[str]:
    imported: set[str] = set()
    for n in (m for node in nodes for m in ast.walk(node)):
        if isinstance(n, ast.ImportFrom) and n.module is not None:
            imported.add(n.module)
            if n.module == "shipmill":
                imported |= {f"shipmill.{a.name}" for a in n.names}
        elif isinstance(n, ast.Import):
            imported |= {a.name for a in n.names}
    return {m for m in imported if m.startswith("shipmill")}


def test_s151_3_model_imports_nothing_from_the_registry() -> None:
    body = ast.parse((SRC / "model.py").read_text(encoding="utf-8")).body
    typing_only = [n for n in body if isinstance(n, ast.If) and ast.unparse(n.test) == "TYPE_CHECKING"]
    assert not {m for m in imports_of(body) if m.startswith("shipmill.label_registry")}
    # at run time the model imports nothing but the domain/ it moves into (spec 166) from the
    # package, which imports nothing outside it (tests/test_v2_imports.py); a type-only import loads nothing
    loaded = imports_of([n for n in body if n not in typing_only])
    assert {m for m in loaded if not m.startswith("shipmill.domain.")} == set()


# -- S-151-4: status reads ready and maintainer from one Labels --------------------------------


def pulls_answering(*labels: str) -> list[Pull]:
    def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        out = [
            {
                "number": 8,
                "isDraft": False,
                "mergeStateStatus": "CLEAN",
                "baseRefName": "main",
                "labels": [{"name": name} for name in labels],
            }
        ]
        return subprocess.CompletedProcess(cmd, 0, json.dumps(out), "")

    return read_pulls(REPO, run)


@pytest.mark.parametrize(
    "labels",
    [("Role:Maintainer", "Shipmill-Ready"), ("role:maintainer", "shipmill-ready"), ("Human", "SHIPMILL-READY")],
)
def test_s151_4_a_pull_request_reads_maintainer_and_ready_in_any_case(labels: tuple[str, str]) -> None:
    [found] = pulls_answering(*labels)
    assert (found.maintainer, found.ready, found.asked) == (True, True, False)


def test_s151_4_needs_decision_reads_asked_in_any_case() -> None:
    [found] = pulls_answering("Needs-Decision")
    assert (found.maintainer, found.ready, found.asked) == (False, False, True)


# -- S-151-5: the walk and the list read --------------------------------------------------------


def labelled(number: int, name: str) -> dict[str, Any]:
    found: dict[str, Any] = pull(number, updated="2026-10-27T12:30:00Z")
    found["labels"]["nodes"] = [{"name": name}]
    return found


@pytest.mark.parametrize("name", ["Needs-Decision", "needs-decision"])
def test_s151_5_a_pull_request_labelled_needs_decision_in_any_case_waits_on_an_answer(name: str) -> None:
    found = changed(graphql_answer(pulls=[labelled(3, name), pull(4)]))
    assert found.pulls[3].asked and not found.pulls[4].asked
    assert found.asked
    assert found.flight is not None and found.flight.decision == (3,)
    # the change check's read keeps GitHub's spelling
    [first, _] = json.loads(json.dumps(found.known))["prs"]
    assert first["labels"] == [{"name": name}]


def test_s151_5_an_updated_issue_labelled_needs_decision_in_any_case_is_asked() -> None:
    answer = graphql_answer(updated=[12])
    answer["data"]["repository"]["updated"]["nodes"][0]["labels"]["nodes"] = [{"name": "Needs-Decision"}]
    assert changed(answer).asked


def listed(pull_request: bool, *names: str) -> item_list.Listed:
    kind = model.Kind.PULL if pull_request else model.Kind.ISSUE  # S-153-2
    return item_list.Listed(5, kind, "t", WHEN, Labels.of(names))


def test_s151_5_the_list_read_s_asked_and_text_waits_read_any_case() -> None:
    assert listed(False, "Needs-Decision").asked
    assert listed(True, "NEEDS-DECISION").asked
    assert listed(False, "Text-Wait").text_waits
    assert not listed(True, "Text-Wait").text_waits
    assert not listed(False, "bug").asked


def test_s151_5_the_list_read_holds_github_s_spelling() -> None:
    node = {"number": 5, "title": "t", "updatedAt": "2026-12-13T00:00:00Z", "labels": {"nodes": [{"name": "Bug"}]}}
    node |= {"headRefOid": "a" * 40, "commits": {"nodes": []}}  # S-158-27: a pull request's head
    node |= {"headRefName": "fix/x", "isCrossRepository": False}  # S-161-4: its head branch
    found = item_list.listed(node, model.Kind.PULL)
    assert found.labels == Labels.of(["bug"]) and found.labels.names == ("Bug",)


# -- S-151-6: the item declarations carry Labels ------------------------------------------------

DECLARED: list[tuple[type, object]] = [
    (item_list.Listed, Labels),
    (answer_mod.Item, Labels),
    (FiledIssue, Labels),
    (PoolItem, Labels),
    (github.Issue, Labels),
    (github.OpenIssue, Labels),
    (github.Outcome, Labels),
    (pull_change.SpecIssue, Labels | None),
    (pull_change.IssueParent, Labels | None),
]


@pytest.mark.parametrize(("declaration", "kind"), DECLARED, ids=[d.__qualname__ for d, _ in DECLARED])
def test_s151_6_each_item_declaration_holds_its_labels_as_labels(declaration: type, kind: object) -> None:
    assert typing.get_type_hints(declaration)["labels"] == kind


def test_s151_6_credit_keeps_the_spelling_and_holds_the_lowercase_names() -> None:
    node = {
        "__typename": "Issue",
        "number": 5,
        "repository": {"nameWithOwner": REPO},
        "authorAssociation": "OWNER",
        "body": "an issue",
        "author": {"login": "amy", "__typename": "User"},
        "labels": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": "Opportunity"}, {"name": "Planned"}]},
        "parent": None,
    }
    found = issue_of({"data": {"repository": {"nameWithOwner": REPO, "issueOrPullRequest": node}}}, 5)
    assert found is not None
    assert found.labels.names == ("Opportunity", "Planned")
    assert "opportunity" in found.labels and "planned" in found.labels


# -- S-151-7: a pull request's change keeps GitHub's spelling, and the merge hold reads any case --


def test_s151_7_pull_change_labels_stay_a_tuple_of_github_s_spelling() -> None:
    assert typing.get_type_hints(pull_change.PullChange)["labels"] == tuple[str, ...]


@pytest.mark.parametrize("label", ["Needs-Decision", "NEEDS-DECISION"])
def test_s151_7_a_merge_as_the_app_of_a_pr_labelled_needs_decision_exits_2(
    repo: Repo, tmp_path: Path, label: str
) -> None:
    key = connected(repo, tmp_path)
    reader, runner = Reader(FakeReads((CODE,), labels=("bug", label))), Runner()
    with pytest.raises(ReleaseError, match="is labelled needs-decision"):  # cli.run prints it and exits 2
        gh(repo, tmp_path, key, MERGES[0], reader, runner)
    assert runner.calls == []


def test_s151_7_a_merge_as_the_app_of_a_pr_without_it_runs_gh(repo: Repo, tmp_path: Path) -> None:
    key = connected(repo, tmp_path)
    reader, runner = Reader(FakeReads((CODE,), labels=("Bug", "Needs-Decision-Later"))), Runner()
    assert gh(repo, tmp_path, key, MERGES[0], reader, runner) == 0
    [argv] = runner.calls
    assert argv[1:] == sent_to_gh(MERGES[0])


# -- S-151-8: the land window compares by key -------------------------------------------------


HELD_WINDOW = """
[land.window]
timezone = "UTC"
open = ["10:00-18:00"]
labels = ["rollout:high"]
bypass_labels = ["full-ci"]
"""


def test_s151_8_a_land_window_holds_and_frees_by_key() -> None:
    held: LandWindow = window(HELD_WINDOW)
    assert held.held(Labels.of(["Rollout:High"])) == ("rollout:high",)
    assert held.held(["Rollout:High", "docs"]) == ("rollout:high",)
    assert held.held(Labels.of(["Rollout:High", "Full-CI"])) == ()
    assert held.held(Labels.of(["docs"])) == ()


# -- S-151-9: no module lowercases a label's name itself ----------------------------------------

EXEMPT = {"model.py", "deploy_runner.py", "init.py"}  # the comparison itself, and a runner's labels
COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)


def lowered_labels(source: str | ast.Module) -> list[int]:
    """The lines of each `.lower()` or `.casefold()` call whose receiver, or the iterable of a
    comprehension it sits in, names a label: a name, attribute, key or call whose text holds
    `label` in any case. source is a module's text, or its tree as `source_tree` parsed it"""
    tree = source if isinstance(source, ast.Module) else ast.parse(source)
    parents: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node
    found: list[int] = []
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in ("lower", "casefold")
        ):
            continue
        texts = [ast.unparse(node.func.value)]
        up: ast.AST | None = parents.get(node)
        while up is not None:
            if isinstance(up, COMPREHENSIONS):
                texts += [ast.unparse(g.iter) for g in up.generators]
            up = parents.get(up)
        if any("label" in text.casefold() for text in texts):
            found.append(node.lineno)
    return found


@pytest.mark.parametrize(
    "source",
    [
        "x = label.lower()",
        "x = node['labels'][0].casefold()",
        "x = {n.lower() for n in item.labels}",
        "x = any(str(n['name']).lower() == 'a' for n in p['labels'])",
        "x = [n.lower() for n in hub.repo_labels()]",
        "x = self.Label_Name.lower()",
    ],
)
def test_s151_9_the_scan_finds_a_label_s_name_lowered(source: str) -> None:
    assert lowered_labels(source) == [1]


@pytest.mark.parametrize(
    "source",
    [
        "x = login.lower()",
        "x = {n.lower() for n in logins}",
        "x = LABEL_PREFIX + f'{owner}.{name}'.lower()",
        "x = labels.names",
    ],
)
def test_s151_9_the_scan_passes_what_lowers_no_label(source: str) -> None:
    assert lowered_labels(source) == []


def test_s151_9_no_module_but_the_model_and_the_runner_s_lowers_a_label_s_name() -> None:
    found = {
        path.name: lines
        for path in source_tree.files()
        if path.parent == source_tree.SRC  # the package's own modules, not its subpackages'
        and path.name not in EXEMPT
        and (lines := lowered_labels(source_tree.tree(path)))
    }
    assert found == {}
    assert lowered_labels(source_tree.tree(source_tree.SRC / "deploy_runner.py"))  # the scan reads it


# -- S-151-14: the inventory ------------------------------------------------------------------


def test_s151_14_the_inventory_names_the_type_closing_the_split() -> None:
    text = (ROOT / "docs" / "domain-inventory.md").read_text(encoding="utf-8")
    split = text.split("### 2.1 A label's spelling", 1)[1].split("### 2.2", 1)[0]
    assert "model.LabelName" in split and "spec 151" in split
    [row] = [line for line in text.splitlines() if line.startswith("| Labels |")]
    assert "`model.Labels`" in row
    part5 = text.split("## Part 5", 1)[1].split("## Part 6", 1)[0]
    assert "**Label name** (2.1, spec 151)" in part5
