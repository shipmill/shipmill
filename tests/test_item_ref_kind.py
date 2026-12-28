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

from shipmill.commands import status
from shipmill.domain import reference
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import gate_records, listing, pull_change
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.item_status import parse_issues
from shipmill.domain.gate.triage_line import waits_on
from shipmill.domain.items import kind, pool_findings, pool_record
from shipmill.domain.items import listing as items_listing
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.pool_item import PoolItem
from shipmill.domain.items.pool_proposal import ProposalKind, proposal_id, ref_of
from shipmill.domain.items.pull_plan import plan_serves
from shipmill.domain.reference import ItemRef
from shipmill.domain.release import milestone_goal
from shipmill.forge import change_check
from shipmill.store import gate_records as record_files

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


def test_s153_1_only_item_ref_declares_a_repo_and_a_number() -> None:
    declaring = {f"{module}.{node.name}" for module, node in classes() if set(fields(node)) == {"repo", "number"}}
    assert declaring == set()
    # S-161-27: ItemRef holds a number or a goal id in one field, `item`, its number a property
    refs = {f"{module}.{node.name}" for module, node in classes() if set(fields(node)) == {"repo", "item"}}
    assert refs == {"domain.reference.ItemRef"}  # spec 166: lifted from model, which imports it back
    assert reference.ItemRef.__module__ == "shipmill.domain.reference"


def test_s153_1_the_other_reference_types_are_gone() -> None:
    gone = [(milestone_goal, "IssueRef"), (listing, "Waited")]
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
    assert kind.Kind.__module__ == "shipmill.domain.items.kind"
    assert issubclass(Kind, Enum) and {k.value for k in Kind} == {"issue", "pull", "goal"}  # S-161-27


# -- S-153-2: one kind ---------------------------------------------------------------------------


def test_s153_2_no_dataclass_has_a_pull_bool() -> None:
    pulls = [f"{module}.{node.name}" for module, node in classes() if fields(node).get("pull") == "bool"]
    assert pulls == []


@pytest.mark.parametrize(
    "record",
    [items_listing.Listed, pull_change.SpecIssue, PoolItem],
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
        with pytest.raises(ShipmillError):
            ItemRef.parse(bad)
    with pytest.raises(ShipmillError):
        ItemRef.parse("5", home="o/r")


@pytest.mark.parametrize(
    ("repo", "number"), [("o r/x", 5), ('o"/x', 5), ("o/x#", 5), ("o", 5), ("o/r", 0), ("o/r", -2)]
)
def test_s153_3_a_reference_outside_its_grammar_is_refused_at_construction(repo: str, number: int) -> None:
    with pytest.raises(ShipmillError):
        ItemRef(repo, number)


def test_s153_3_shown_is_the_number_in_home() -> None:
    assert ItemRef("Acme/Web", 3).shown(ItemRef("acme/web", 9)) == "#3"
    assert ItemRef("Acme/Web", 3).shown("acme/web") == "#3"
    assert ItemRef("acme/api", 3).shown("acme/web") == "acme/api#3"


# -- S-153-4: the record's references stop being text --------------------------------------------


def lines(note: str, blocked_by: tuple[str, ...] = ()) -> list[status.Issue]:
    relations = {"blocked_by": list(blocked_by)} if blocked_by else {}  # S-094-18: the line's relations
    found = [
        {"number": 3, "state": "BLOCKED", "title": "t", "note": note, "parent": "Acme/Home#7"} | relations,
        {"number": 11, "state": "NEEDS_PR", "title": "t", "note": ""},
    ]
    return parse_issues("\n".join(json.dumps(x) for x in found))


def test_s153_4_the_records_references_are_item_refs() -> None:
    hints = typing.get_type_hints(ItemFacts)  # S-158-30: the record holds them as its facts
    assert hints["waits_on"] == tuple[ItemRef, ...] and hints["parent"] == ItemRef | None
    assert typing.get_type_hints(status.Issue)["parent"] == ItemRef | None


def blocked(note: str, *on: str) -> status.Issue:
    """#3, as the gate's walk reads it (triage_line.waits_on gives its record's waits_on), blocked by on"""
    return lines(note, on)[0]


def test_s153_4_the_walks_waits_on_and_parent_are_item_refs() -> None:
    issue = blocked("waits on other/lib#2:open, acme/web#11:open", "other/lib#2", "acme/web#11")
    assert waits_on("acme/web", issue) == (ItemRef("other/lib", 2), ItemRef("acme/web", 11))
    assert issue.parent == ItemRef("acme/home", 7)
    assert waits_on("acme/web", lines("")[1]) == ()


def test_s153_4_one_item_under_two_spellings_of_its_repo_is_listed_once() -> None:
    got = waits_on("acme/web", blocked("waits on Other/Lib#2:open, other/lib#2:open", "Other/Lib#2", "other/lib#2"))
    assert [str(r) for r in got] == ["Other/Lib#2"]  # the first spelling


def test_s153_4_a_closed_wait_on_no_item_counts_for_nothing_as_on_main() -> None:
    # triage_state.py drops a gone or closed item from the line's relations: the walk counts only the
    # waits that are open, and never reads them off the note (S-094-18)
    issue = blocked("waits on acme/web#0:closed, acme/web#11:open", "acme/web#11")
    assert waits_on("acme/web", issue) == (ItemRef("acme/web", 11),)


def test_s153_4_a_parent_that_is_no_reference_is_refused_with_todays_message() -> None:
    line = {"number": 4, "state": "NEW", "title": "t", "note": ""}
    for bad in ("#7", "acme/web", 7, "acme/web#0", "a b/web#7"):
        with pytest.raises(ShipmillError, match="triage_state.py printed a parent that is no owner/name#N"):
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


def test_s153_8_the_walk_refuses_a_waits_it_refused_an_underscore_owner_among_them() -> None:
    entry = {"session": "s1", "at": "2026-12-01T10:00:00+00:00", "idle": True}
    good = record_files.hand_of("ISSUES NEW #5", entry | {"waits": "o/lib#12"})
    assert good.waits == ItemRef("o/lib", 12) and good.record()["waits"] == "o/lib#12"
    for bad in ("my_org/lib#12", "-o/lib#12", "o/lib#0", "o lib#12", "#12"):
        with pytest.raises(ValueError, match="waits must be <owner/repo>#<N>"):
            record_files.hand_of("ISSUES NEW #5", entry | {"waits": bad})


def test_s153_8_the_walk_ignores_a_marker_it_ignored_an_underscore_owner_among_them() -> None:
    comments = {
        3: [{"author": APP, "body": marker("my_org/lib#12")}],
        4: [{"author": APP, "body": marker("o/lib#0")}],
        5: [{"author": APP, "body": marker("Other/Lib#7")}],
    }
    found = change_check.waits_on("romamo/demo", [3, 4, 5], BOT, GraphQL(comments, {}))
    assert found == {5: ItemRef("other/lib", 7)} and str(found[5]) == "Other/Lib#7"


# the sha256 of the proposals, their record lines and the digest on test_pool's fixture, as main
# printed them before spec 153, re-recorded in spec 160 part 3c (#2960): the fixture's verdicts are
# prose with no verdict marker, which counts for nothing, so the goals its items serve changed;
# and in part 3d-7: its "On hold: ... waits on" sentences are prose, which holds nothing (S-160-23);
# and in slice 22 of spec 171: the line a duplicate cites is cut at 300 characters (#2776), no other change
POOL_DIGEST = "5415ad11b9e03978898859a835a20275bcd7ed555527a9391ae5dadb3ff57a2c"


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
    hand = gate_records.Hand(
        GateSession("s1"), dt.datetime(2026, 12, 1, 10, tzinfo=dt.UTC), idle=True, waits=ItemRef("Other/Lib", 7)
    )
    assert hand.record()["waits"] == "Other/Lib#7"
    assert dataclasses.replace(hand).waits == ItemRef("other/lib", 7)


def test_s153_1_the_milestone_reads_a_specs_home_issue_in_its_repo() -> None:
    text = "# S-021: Goal\n\nstatus: built\n\n## Issues\n\n- #12\n- O/Demo#11\n- other/lib#3\n- #0\n"
    spec = milestone_goal.parse_spec("021-goal.md", text, "o/demo")
    assert spec.issues == (ItemRef("o/demo", 12), ItemRef("o/demo", 11), ItemRef("other/lib", 3))
    assert spec.numbers("O/DEMO") == [12, 11] and spec.numbers("other/lib") == [3]
