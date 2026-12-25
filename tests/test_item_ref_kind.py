"""Spec 153: one item reference, `model.ItemRef`, and one item kind, `model.Kind`, in the domain
model; the readers that declared their own keep their boundaries' grammar and outputs"""

import ast
import dataclasses
import datetime as dt
import hashlib
import json
import subprocess
import typing
from enum import Enum
from pathlib import Path

import pytest

from shipmill import answer, app_gh, item_list, link, milestones, model, pool, spec_open, status, walk
from shipmill.domain.gate import pull_change
from shipmill.domain.items import pool_findings, pool_record
from shipmill.domain.items.pool_item import PoolItem
from shipmill.domain.items.pool_proposal import ProposalKind, proposal_id, ref_of
from shipmill.domain.items.pull_plan import plan_serves
from shipmill.errors import ReleaseError
from shipmill.item_records import waits_on
from shipmill.model import ItemFacts, ItemRef, Kind
from shipmill.status import parse_issues

from . import source_tree
from .in_process import cli_run
from .test_gate_waits_on import APP, BOT, GraphQL, marker
from .test_pool import fixture_pool


def classes() -> list[tuple[str, ast.ClassDef]]:
    found = []
    for path in source_tree.files():
        module = path.relative_to(source_tree.SRC).with_suffix("").as_posix().replace("/", ".")
        found += [(module, node) for node in source_tree.nodes(path) if isinstance(node, ast.ClassDef)]
    return found


def fields(node: ast.ClassDef) -> dict[str, str]:
    return {
        s.target.id: ast.unparse(s.annotation)
        for s in node.body
        if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)
    }


# -- S-153-1: one reference ----------------------------------------------------------------------


def test_s153_1_only_item_ref_and_issue_close_declare_a_repo_and_a_number() -> None:
    declaring = {f"{module}.{node.name}" for module, node in classes() if set(fields(node)) == {"repo", "number"}}
    assert declaring == {"app_gh.IssueClose"}
    # S-161-27: ItemRef holds a number or a goal id in one field, `item`, its number a property
    refs = {f"{module}.{node.name}" for module, node in classes() if set(fields(node)) == {"repo", "item"}}
    assert refs == {"domain.reference.ItemRef"}  # spec 166: lifted from model, which imports it back
    assert model.ItemRef.__module__ == "shipmill.domain.reference"


def test_s153_1_the_other_reference_types_are_gone() -> None:
    gone = [(link, "LinkRef"), (milestones, "IssueRef"), (walk, "Waited"), (pool, "Ref"), (status, "PARENT_REF")]
    assert [name for module, name in gone if hasattr(module, name)] == []


def test_s153_1_no_enum_but_model_kind_has_a_member_issue() -> None:
    found = set()
    for module, node in classes():
        bases = {ast.unparse(b) for b in node.bases}
        if bases & {"StrEnum", "Enum", "enum.Enum", "enum.StrEnum"}:
            values = [
                s.value.value for s in node.body if isinstance(s, ast.Assign) and isinstance(s.value, ast.Constant)
            ]
            if "issue" in values:
                found.add(f"{module}.{node.name}")
    assert found == {"domain.items.kind.Kind"}  # spec 166: lifted from model, which imports it back
    assert model.Kind.__module__ == "shipmill.domain.items.kind"
    assert issubclass(Kind, Enum) and {k.value for k in Kind} == {"issue", "pull", "goal"}  # S-161-27


# -- S-153-2: one kind ---------------------------------------------------------------------------


def test_s153_2_no_dataclass_has_a_pull_bool() -> None:
    pulls = [f"{module}.{node.name}" for module, node in classes() if fields(node).get("pull") == "bool"]
    assert pulls == []


@pytest.mark.parametrize(
    "record",
    [item_list.Listed, answer.Item, pull_change.SpecIssue, spec_open.Record, app_gh.CurrentRecord, PoolItem],
)
def test_s153_2_the_readers_records_carry_kind(record: type) -> None:
    hints = typing.get_type_hints(record)
    assert hints["kind"] is Kind and "pull" not in hints


# -- S-153-3: its comparison, its str, its parse -------------------------------------------------


def test_s153_3_two_spellings_of_one_item_are_one_item_ref() -> None:
    upper, lower = ItemRef("Owner/Repo", 5), ItemRef("owner/repo", 5)
    assert upper == lower and hash(upper) == hash(lower)
    assert not upper < lower and not lower < upper and upper <= lower and upper >= lower
    assert len({upper, lower}) == 1 and {upper: 1}[lower] == 1
    assert str(upper) == "Owner/Repo#5" and str(lower) == "owner/repo#5"
    assert sorted([ItemRef("b/x", 1), ItemRef("A/x", 2), ItemRef("a/x", 1)]) == [
        ItemRef("a/x", 1),
        ItemRef("A/x", 2),
        ItemRef("b/x", 1),
    ]
    assert upper != ItemRef("owner/repo", 6) and upper != "Owner/Repo#5"


def test_s153_3_parse_reads_a_home_item_and_refuses_the_rest() -> None:
    assert ItemRef.parse("#5", home="o/r") == ItemRef("o/r", 5) and str(ItemRef.parse("#5", home="o/r")) == "o/r#5"
    assert str(ItemRef.parse("My_Org/lib.js#12")) == "My_Org/lib.js#12"
    for bad in ("#5", "o/r", "o r/x#5", "o/r#0", "#0", "o/r#5 x", "o/r#-1"):
        with pytest.raises(ReleaseError):
            ItemRef.parse(bad)
    with pytest.raises(ReleaseError):
        ItemRef.parse("5", home="o/r")


@pytest.mark.parametrize(
    ("repo", "number"), [("o r/x", 5), ('o"/x', 5), ("o/x#", 5), ("o", 5), ("o/r", 0), ("o/r", -2)]
)
def test_s153_3_a_reference_outside_its_grammar_is_refused_at_construction(repo: str, number: int) -> None:
    with pytest.raises(ReleaseError):
        ItemRef(repo, number)


def test_s153_3_shown_is_the_number_in_home() -> None:
    assert ItemRef("Acme/Web", 3).shown(ItemRef("acme/web", 9)) == "#3"
    assert ItemRef("Acme/Web", 3).shown("acme/web") == "#3"
    assert ItemRef("acme/api", 3).shown("acme/web") == "acme/api#3"


# -- S-153-4: the record's references stop being text --------------------------------------------


def lines(note: str) -> list[status.Issue]:
    found = [
        {"number": 3, "state": "BLOCKED", "title": "t", "note": note, "parent": "Acme/Home#7"},
        {"number": 11, "state": "NEEDS_PR", "title": "t", "note": ""},
    ]
    return parse_issues("\n".join(json.dumps(x) for x in found))


def test_s153_4_the_records_references_are_item_refs() -> None:
    hints = typing.get_type_hints(ItemFacts)  # S-158-30: the record holds them as its facts
    assert hints["waits_on"] == tuple[ItemRef, ...] and hints["parent"] == ItemRef | None
    assert typing.get_type_hints(status.Issue)["parent"] == ItemRef | None
    assert not hasattr(status, "PARENT_REF")


def blocked(note: str) -> status.Issue:
    """#3, as the gate's walk reads it (item_records.waits_on gives its record's waits_on)"""
    return lines(note)[0]


def test_s153_4_the_walks_waits_on_and_parent_are_item_refs() -> None:
    issue = blocked("waits on other/lib#2:open, acme/web#11:open")
    assert waits_on("acme/web", issue) == (ItemRef("other/lib", 2), ItemRef("acme/web", 11))
    assert issue.parent == ItemRef("acme/home", 7)
    assert waits_on("acme/web", lines("")[1]) == ()


def test_s153_4_one_item_under_two_spellings_of_its_repo_is_listed_once() -> None:
    got = waits_on("acme/web", blocked("waits on Other/Lib#2:open, other/lib#2:open"))
    assert [str(r) for r in got] == ["Other/Lib#2"]  # the first spelling


def test_s153_4_a_closed_wait_on_no_item_counts_for_nothing_as_on_main() -> None:
    # triage_state.py reads `Depends on #0` and drops the gone item as a closed one: the walk
    # counts only the waits that are open
    assert waits_on("acme/web", blocked("waits on acme/web#0:closed, acme/web#11:open")) == (ItemRef("acme/web", 11),)


def test_s153_4_a_parent_that_is_no_reference_is_refused_with_todays_message() -> None:
    line = {"number": 4, "state": "NEW", "title": "t", "note": ""}
    for bad in ("#7", "acme/web", 7, "acme/web#0", "a b/web#7"):
        with pytest.raises(ReleaseError, match="triage_state.py printed a parent that is no owner/name#N"):
            parse_issues(json.dumps(line | {"parent": bad}))


# -- S-153-8: the boundaries keep what they refuse, and the pool its bytes -----------------------


def shipmill(root: Path, *argv: str) -> subprocess.CompletedProcess[str]:
    """`shipmill --repo <root> <args>`, cli.main in this process read as run() reads it (#3141)"""
    return cli_run("--repo", str(root), *argv)


def checkout(root: Path, origin: str) -> Path:
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "remote", "add", "origin", origin], check=True)
    return root


def test_s153_8_link_and_unlink_refuse_as_they_did(tmp_path: Path) -> None:
    elsewhere = checkout(tmp_path / "elsewhere", "https://gitlab.com/o/r.git")
    own = checkout(tmp_path / "own", "https://github.com/o/r.git")
    no_origin = "names no repo and the checkout has no GitHub origin: write owner/repo#N"
    refused = [
        (elsewhere, ("link", "#5", "--blocked-by", "o/r#4"), f"shipmill: '#5' {no_origin}\n"),
        (elsewhere, ("unlink", "o/r#5", "--blocked-by", "#4"), f"shipmill: '#4' {no_origin}\n"),
        (own, ("link", "nope", "--blocked-by", "#4"), "shipmill: 'nope' is no reference: write #N or owner/repo#N\n"),
        (own, ("unlink", "#5", "--child", "o/r#0"), "shipmill: 'o/r#0' is no reference: write #N or owner/repo#N\n"),
        (
            own,
            ("link", "#5", "--blocked-by", "o/r#4 x"),
            "shipmill: 'o/r#4 x' is no reference: write #N or owner/repo#N\n",
        ),
    ]
    for root, argv, said in refused:
        proc = shipmill(root, *argv)
        assert (proc.returncode, proc.stderr, proc.stdout) == (2, said, "")


def test_s153_8_link_parses_to_an_item_ref() -> None:
    assert link.parse(" #5 ", "My_Org/r") == ItemRef("my_org/r", 5)
    assert str(link.parse("Other/Lib#9", None)) == "Other/Lib#9"


def test_s153_8_the_walk_refuses_a_waits_it_refused_an_underscore_owner_among_them() -> None:
    entry = {"session": "s1", "at": "2026-12-01T10:00:00+00:00", "idle": True}
    good = walk.hand_of("ISSUES NEW #5", entry | {"waits": "o/lib#12"})
    assert good.waits == ItemRef("o/lib", 12) and good.record()["waits"] == "o/lib#12"
    for bad in ("my_org/lib#12", "-o/lib#12", "o/lib#0", "o lib#12", "#12"):
        with pytest.raises(ValueError, match="waits must be <owner/repo>#<N>"):
            walk.hand_of("ISSUES NEW #5", entry | {"waits": bad})


def test_s153_8_the_walk_ignores_a_marker_it_ignored_an_underscore_owner_among_them() -> None:
    comments = {
        3: [{"author": APP, "body": marker("my_org/lib#12")}],
        4: [{"author": APP, "body": marker("o/lib#0")}],
        5: [{"author": APP, "body": marker("Other/Lib#7")}],
    }
    found = walk.waits_on("romamo/demo", [3, 4, 5], BOT, GraphQL(comments, {}))
    assert found == {5: ItemRef("other/lib", 7)} and str(found[5]) == "Other/Lib#7"


# the sha256 of the proposals, their record lines and the digest on test_pool's fixture, as main
# printed them before spec 153, re-recorded in spec 160 part 3c (#2960): the fixture's verdicts are
# prose with no verdict marker, which counts for nothing, so the goals its items serve changed;
# and in part 3d-7: its "On hold: ... waits on" sentences are prose, which holds nothing (S-160-23)
POOL_DIGEST = "470eabaadc2aa4ed6ec7d5c0824637e825171714bfd06838566970297871bd64"


def test_s153_8_the_pool_record_and_proposal_ids_are_byte_for_byte_main() -> None:
    p, viewer = fixture_pool()
    found = pool_findings.find(p, viewer, None, None, plan_serves)
    data = {
        "serialized": [pool_record.serialized(x) for x in found.proposals],
        "records": [x.record(p.home, "open") for x in found.proposals],
        "items": found.items,
        "references": found.references,
        "near": found.near,
    }
    assert [x.id.value for x in found.proposals] == ["P-2962fa4b"]
    assert hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest() == POOL_DIGEST


def test_s153_8_the_pool_lowercases_a_reference_as_it_did() -> None:
    ref = ref_of("Shipmill/Shipmill", 7)
    assert str(ref) == "shipmill/shipmill#7" and ref.shown("Shipmill/Shipmill") == "#7"
    assert (
        pool_record.parse_ref("Acme/Web#3") == ItemRef("acme/web", 3)
        and str(pool_record.parse_ref("Acme/Web#3")) == "acme/web#3"
    )
    assert str(proposal_id(ProposalKind.DUPLICATE, (ref_of("A/B", 2), ref_of("a/b", 1)))) == str(
        proposal_id(ProposalKind.DUPLICATE, (ItemRef("a/b", 1), ItemRef("a/b", 2)))
    )


def test_s153_8_a_handed_hand_round_trips_its_waits_text() -> None:
    hand = walk.Hand("s1", dt.datetime(2026, 12, 1, 10, tzinfo=dt.UTC), idle=True, waits=ItemRef("Other/Lib", 7))
    assert hand.record()["waits"] == "Other/Lib#7"
    assert dataclasses.replace(hand).waits == ItemRef("other/lib", 7)


def test_s153_1_the_milestone_reads_a_specs_home_issue_in_its_repo() -> None:
    text = "# S-021: Goal\n\nstatus: built\n\n## Issues\n\n- #12\n- O/Demo#11\n- other/lib#3\n- #0\n"
    spec = milestones.parse_spec("021-goal.md", text, "o/demo")
    assert spec.issues == (ItemRef("o/demo", 12), ItemRef("o/demo", 11), ItemRef("other/lib", 3))
    assert spec.numbers("O/DEMO") == [12, 11] and spec.numbers("other/lib") == [3]
    assert model.ItemRef is ItemRef
