"""Issue 3946, S-141-4, spec 036: a person's pull request assigned to the maintainer waits on the maintainer in
`items show` and the gate's walk as it does in `status`, also by the legacy `human` label, which counts as
`role:maintainer`, case-blind; an issue labelled `human` keeps its holder"""

from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.domain.gate.listing import ListingReads, Verdicts, listing
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import Item
from shipmill.domain.items.item_rules import Setup, held_by, pull_row
from shipmill.domain.items.state import waiting_holder
from shipmill.forge.item_facts import pull_facts
from shipmill.ops.status_report import Row, report
from shipmill.policy.role_table import parsed

from .status_said import steps
from .test_gate_walk import REPO, Source
from .test_label_name import pulls_answering
from .test_s141_listing import RETRY, by_number, pull, walked
from .test_s158_pull_rows import SPLIT, Case, node
from .test_s158_triage_facts import BOT, said
from .test_s158_triage_person import HANDOFF, classify, person
from .test_status_picture import facts

ROLES = parsed(["maintainer=amy"])
SETUP = Setup(bot_login=BOT, roles=ROLES)
MAINTAINERS = [("human",), ("Human",), ("HUMAN",), ("role:maintainer",), ("Role:Maintainer",), ("human", "role:legal")]


def in_listing(folder: Path, labels: tuple[str, ...], assignees: tuple[str, ...]) -> Holder:
    """The holder `gate --dry-run --walk` lists, from the list read's labels and assignees"""
    rows = {3: [Row("PRS_PARKED", REPO, f"WITH_PERSON #8 (@{assignees[0]})", False)]} if assignees else {}
    ticked = walked(folder, Source(rows, pulls={8: pull()}))
    assert ticked.listing is not None
    known = {
        "prs": [{"number": 8, "labels": [{"name": n} for n in labels], "assignees": [{"login": a} for a in assignees]}]
    }
    walk = replace(ticked.listing, changes=replace(ticked.listing.changes, known=known))
    reads = ListingReads("/checkout", {}, ROLES, {}, Verdicts({}))
    found = listing(REPO, walk.decided, walk.listed, walk.trace, walk.changes, reads, walk.lands, RETRY, 0)
    return Holder(by_number(found)[8]["holder"])


def in_items_show(labels: tuple[str, ...], assignees: tuple[str, ...]) -> Holder:
    """The holder `items show` derives, from the pull request's facts"""
    found = pull_facts(node(8, Case(labels, assignees=assignees)), SPLIT, bot_login=BOT)
    row = pull_row(found, {found.ref: found}, SETUP)
    return waiting_holder(Item(found, Holder.NOBODY, None, None, "", "", None, ()), pull=row)


def in_status(labels: tuple[str, ...], assignee: str) -> list[str]:
    """The steps `status` gives the maintainer for the same pull request, by kind"""
    [listed] = pulls_answering(*labels)
    who = f"@{assignee}"
    parked = Row(
        "PRS_PARKED", "acme/web", f"WITH_PERSON #{listed.number} ({who})", False, people=((listed.number, (who,)),)
    )
    return [kind for kind, _, _ in steps(report(facts(rows=[parked], pulls=[listed], maintainer=("@amy",))))]


@pytest.mark.parametrize("labels", MAINTAINERS)
def test_the_maintainers_pull_request_waits_on_them_everywhere(tmp_path: Path, labels: tuple[str, ...]) -> None:
    assert in_items_show(labels, ("amy",)) is Holder.MAINTAINER
    assert in_listing(tmp_path, labels, ("amy",)) is Holder.MAINTAINER
    assert in_status(labels, "amy") == ["merge"]


@pytest.mark.parametrize(("labels", "assignee"), [(("human",), "dee"), (("Human",), "dee"), (("role:legal",), "amy")])
def test_another_persons_pull_request_waits_on_people_everywhere(
    tmp_path: Path, labels: tuple[str, ...], assignee: str
) -> None:
    assert in_items_show(labels, (assignee,)) is Holder.PEOPLE
    assert in_listing(tmp_path, labels, (assignee,)) is Holder.PEOPLE
    assert in_status(labels, assignee) == []


@pytest.mark.parametrize("labels", [("human",), ("Human",)])
def test_an_unassigned_human_pull_request_waits_on_nobody(tmp_path: Path, labels: tuple[str, ...]) -> None:
    assert in_items_show(labels, ()) is Holder.NOBODY
    assert in_listing(tmp_path, labels, ()) is Holder.NOBODY


@pytest.mark.parametrize("labels", [("human",), ("Human",), ("human", "role:legal")])
def test_a_human_issue_assigned_the_maintainer_still_waits_on_them(labels: tuple[str, ...]) -> None:
    state, _ = classify(person(said(HANDOFF, BOT, "NONE", 1), labels=labels, assigned=("amy",)), BOT, ROLES)
    assert state == "WITH_PERSON"
    assert held_by({"state": state, "assignees": ["amy"]}, ROLES) == "maintainer"
    assert held_by({"state": state, "assignees": ["dee"]}, ROLES) == "people"
