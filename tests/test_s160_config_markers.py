"""Spec 160 part 3d-4: the `upgrade`, `direction` and `permission` kinds. Their writers write
only the grammar (S-160-7), one reader reads them (`config_marks`), an issue of shipmill's in the
legacy spelling counts as existing and unread so no second issue is filed beside it and a decline
it records is kept (D3), the legacy spellings are refused on a write (D17), and a hand pair of a
kind no session writes is refused (WRITER_BY_OPERATION). GitHub is a fake"""

import dataclasses
import datetime as dt
from dataclasses import fields
from pathlib import Path

import pytest

from shipmill import cli, config_marks, marker_text, model, permission_notice, upgrades
from shipmill.agent_marker import marked
from shipmill.app_gh import (
    LEGACY_KINDS,
    NO_PAIRS,
    BodyEdit,
    hold_edit_by_operation,
    hold_malformed_markers,
    hold_writer_by_operation,
)
from shipmill.cli import main
from shipmill.config import CONFIG_PATH
from shipmill.deprecations_report import StateKind, UpgradeState, upgrade_state
from shipmill.errors import ReleaseError
from shipmill.github import UPGRADE_LABEL, Issue
from shipmill.model import Labels
from shipmill.operations import Code, Refused
from shipmill.permission_notice import Filed
from shipmill.state import triage, watch
from shipmill.upgrades import LEGACY_THROUGH, UpgradeId, find, held_back, marker, offers
from shipmill.version import Version

from . import configs
from . import test_permission_notice as notices
from .conftest import POLICY, Repo
from .test_gate_walk import REPO as HOME  # the gate's repo the permission notice runs for

FRAGMENTS = find(UpgradeId("changelog-fragments"))
AGENTS = '\n[agents]\nprompt = "triage {repo}"\n\n[autonomy]\nland = "propose"\n'
LEGACY = configs.legacy_upgrade("changelog-fragments", "0.37.0", "shipmill 0.37.0 offers ...")
REPO = "o/r"
BOT = "shipmill-o[bot]"
NOW = dt.datetime(2026, 12, 16, 9, 0, tzinfo=dt.UTC)
KINDS = ("upgrade", "direction", "permission")


def write_config(root: Path, text: str) -> None:
    path = root / CONFIG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def propose(repo: Repo, capsys: pytest.CaptureFixture[str]) -> list[str]:
    assert main(["--repo", str(repo.root), "upgrade", "--propose"], github=repo.github) == 0
    return capsys.readouterr().out.splitlines()


def unread(flag: str, path: str) -> str:
    raise AssertionError(f"no body file is read here: {flag} {path}")


def comment(body: str) -> list[str]:
    return ["issue", "comment", "41", "-R", REPO, "--body", body]


def edit_of(body: str, path: str = "repos/o/r/issues/12") -> BodyEdit:
    return BodyEdit("gh issue edit", REPO, path, marked(body), (), (), (), True, True)


# -- the registry: the three kinds left the legacy list ------------------------------------------


def test_s160_7_the_config_kinds_are_out_of_the_legacy_kinds() -> None:
    assert not set(KINDS) & LEGACY_KINDS
    assert config_marks.KINDS == KINDS and all(kind in model.MARKS for kind in KINDS)


def test_s160_18_item_facts_hold_no_upgrade() -> None:
    assert "upgrade" not in {f.name for f in fields(model.ItemFacts)}


# -- the writers: only the grammar ---------------------------------------------------------------


def test_s160_7_upgrade_propose_opens_its_issue_with_the_upgrade_pair(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    write_config(repo.root, POLICY + AGENTS)
    propose(repo, capsys)
    (issue,) = repo.github.issues.values()
    pair = "Upgrade changelog-fragments from 0.37.0.\n<!-- shipmill:upgrade id=changelog-fragments version=0.37.0 -->"
    assert marker(FRAGMENTS) == pair and issue.body.startswith(f"{pair}\n")
    assert config_marks.upgrade(issue.body) == config_marks.UpgradeMark("changelog-fragments", "0.37.0")
    assert "shipmill-upgrade:" not in issue.body
    hold_malformed_markers(comment(issue.body))  # well-formed as it reaches GitHub


def test_s160_7_the_permission_notice_writes_its_pair_under_the_item_pair() -> None:
    _, writer = notices.run(notices.FakeReads({HOME: notices.NEEDING}), HOME)
    [(_, written, _, _)] = writer.created
    body = marked(written)
    assert config_marks.permission(body) == config_marks.PermissionMark("deployments", "read")
    assert "shipmill-permission:" not in body
    hold_malformed_markers(comment(body))


def test_s160_7_marker_render_prints_the_direction_pair_and_refuses_the_operations_kinds(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert cli.main(["marker", "render", "direction", "-R", REPO]) == 0
    assert (
        capsys.readouterr().out.strip()
        == config_marks.direction_pair()
        == "The direction.\n<!-- shipmill:direction -->"
    )
    for kind, keys in (("upgrade", ["id=x", "version=1.0.0"]), ("permission", ["key=deployments", "access=read"])):
        with pytest.raises(Refused):
            cli.main(["marker", "render", kind, *keys, "-R", REPO])


def test_s160_7_the_ship_watch_skill_opens_the_direction_issue_with_the_rendered_pair() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "skills" / "github-ship-watch" / "SKILL.md").read_text(encoding="utf-8")
    assert "the body opened by the pair `shipmill marker render direction` prints" in text
    assert "<!-- shipmill-direction -->" not in text


# -- the reader ------------------------------------------------------------------------------------


def test_the_reader_reads_only_an_opening_pair_of_shipmills_own_text() -> None:
    assert config_marks.upgrade(configs.upgrade("lanes", "1.2.0", "text")) == config_marks.UpgradeMark("lanes", "1.2.0")
    pair = configs.upgrade_pair("lanes", "1.2.0")
    assert config_marks.upgrade(f"{pair}\ntext") is None  # no agent marker: a person's prose (D-62)
    assert config_marks.upgrade(marked(f"Quoted:\n{pair}")) is None  # a pair further down says nothing
    assert config_marks.direction(configs.direction()) and not config_marks.direction(configs.legacy_direction())
    with pytest.raises(ReleaseError, match="read or write"):
        config_marks.PermissionMark("deployments", "admin")
    with pytest.raises(ReleaseError, match="no config upgrade's id"):
        config_marks.UpgradeMark("Not An Id", "1.0.0")


@pytest.mark.parametrize(
    ("body", "kind", "found"),
    [
        (LEGACY, "upgrade", True),
        (configs.legacy_direction(), "direction", True),
        (marked("<!-- shipmill-permission: deployments read -->\ntext"), "permission", True),
        (configs.upgrade("lanes", "1.0.0"), "upgrade", False),  # read, not unread
        ("<!-- shipmill-upgrade: lanes 1.0.0 -->\n", "upgrade", False),  # no agent marker: no text of shipmill's
    ],
)
def test_s160_d3_a_text_of_shipmills_with_no_pair_of_the_kind_is_unread(body: str, kind: str, found: bool) -> None:
    assert config_marks.unread(body, kind) is found


# -- D3: a legacy upgrade issue ----------------------------------------------------------------


def test_s160_d3_no_second_upgrade_issue_is_filed_beside_an_open_legacy_one(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    write_config(repo.root, POLICY + AGENTS)
    number = repo.github.create_issue("shipmill upgrade: turn on changelog-fragments", LEGACY, (UPGRADE_LABEL,))
    for _ in range(2):
        assert propose(repo, capsys) == ["no pending upgrades"]  # as a declined upgrade reads
        assert list(repo.github.issues) == [number] and repo.github.edits == 0
    assert main(["--repo", str(repo.root), "upgrade", "--json"], github=repo.github) == 0
    assert capsys.readouterr().out.strip() == "[]"  # nothing listed as pending either


def test_s160_d3_a_closed_legacy_upgrade_issue_keeps_its_decline(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    write_config(repo.root, POLICY + AGENTS)
    declined = repo.github.create_issue("t", LEGACY, (UPGRADE_LABEL,))
    repo.github.close_issue(declined, "not for us")
    assert propose(repo, capsys) == ["no pending upgrades"] and repo.github.issues == {}
    raw = {"changelog": {"style": "keep-a-changelog"}}
    assert offers(raw, repo.github.labelled_issues(UPGRADE_LABEL)) == ()
    repo.github.labels[declined] = ()  # its label taken off: the upgrades it held back are offered
    assert [o.upgrade.id for o in offers(raw, repo.github.labelled_issues(UPGRADE_LABEL))] == [FRAGMENTS.id]


def test_s160_d3_an_upgrade_newer_than_the_legacy_spelling_is_still_offered() -> None:
    legacy = Issue(5, "t", LEGACY, NOW, Labels.of([UPGRADE_LABEL]))
    newer = dataclasses.replace(FRAGMENTS, version=Version.parse("0.400.0"))
    assert Version.parse("0.336.0") == LEGACY_THROUGH
    assert held_back(FRAGMENTS, [legacy]) and not held_back(newer, [legacy])
    person = Issue(6, "t", "<!-- shipmill-upgrade: changelog-fragments 0.37.0 -->\n", None, Labels.of([UPGRADE_LABEL]))
    assert not held_back(FRAGMENTS, [person])  # a person's text, with no agent marker, holds nothing back
    read = Issue(7, "t", marked(marker(FRAGMENTS)), None, Labels.of([UPGRADE_LABEL]))
    assert not held_back(FRAGMENTS, [read]) and upgrades.marked(read) == FRAGMENTS.id


def test_s160_d3_the_deprecations_report_names_the_unread_issue() -> None:
    legacy = Issue(5, "t", LEGACY, NOW, Labels.of([UPGRADE_LABEL]))
    raw = {"changelog": {"style": "keep-a-changelog"}}
    assert upgrade_state(FRAGMENTS, raw, [legacy], []) == UpgradeState(StateKind.UNREAD, 5)
    assert UpgradeState(StateKind.UNREAD, 5).text() == "unread issue #5"


def test_s160_d3_the_watch_owns_an_unread_upgrade_issue_with_no_row() -> None:
    def issue(number: int, body: str) -> watch.Issue:
        return watch.Issue(number, "t", body, NOW, "github-actions[bot]", (UPGRADE_LABEL,), ())

    found = watch.upgrade_rows(
        [issue(5, LEGACY), issue(6, "<!-- shipmill-upgrade: x 1.0.0 -->\n")],
        "propose",
        False,
        lambda n: [],
        lambda name: [],
        REPO,
        BOT,
    )
    assert found.rows == [] and found.owned == {5}  # #6 is a person's text: triage reads it
    assert watch.asked_upgrades([issue(5, LEGACY)], "propose") == []


def test_s160_d3_d30_a_legacy_workflow_upgrade_issue_is_not_trusted_by_its_legacy_line() -> None:
    node = {
        "body": LEGACY,
        "author": {"__typename": "Bot", "login": "github-actions"},
        "labels": {"nodes": [{"name": UPGRADE_LABEL}]},
    }
    assert not triage.workflow_upgrade(node)
    assert triage.workflow_upgrade(node | {"body": configs.upgrade("changelog-fragments", "0.37.0")})


# -- D3: a legacy permission item --------------------------------------------------------------


@pytest.mark.parametrize("still_open", [True, False], ids=["open", "closed"])
def test_s160_d3_no_second_permission_item_beside_an_unread_one(still_open: bool) -> None:
    legacy = Filed("romamo/other", 5, None, still_open)
    reads = notices.FakeReads({HOME: notices.NEEDING, "romamo/other": notices.NEEDING}, {"romamo/other": [legacy]})
    done, writer = notices.run(reads)
    assert writer.created == []
    state = "unread" if still_open else "closed, unread"
    assert done.line() == f"permissions: Deployments: read in romamo/other#5 ({state})"


def test_s160_d3_a_grant_never_closes_an_unread_permission_item() -> None:
    reads = notices.FakeReads({HOME: notices.NEEDING}, {HOME: [Filed(HOME, 5, None, True)]}, notices.GRANTING)
    done, writer = notices.run(reads)
    assert writer.closed == [] and done.line() == "permissions: none missing"


# -- D3: a legacy direction issue --------------------------------------------------------------


def test_s160_d3_a_legacy_direction_issue_is_the_question_and_keeps_its_decline() -> None:
    from .test_direction_rows import issue

    legacy = issue(12, body=configs.legacy_direction("Write the product's direction ..."))
    assert watch.is_direction(legacy, BOT)
    assert watch.is_direction(legacy | {"body": "<!-- shipmill-direction -->\n"}, BOT) is False  # a person's line
    declined = watch.direction_rows(
        REPO,
        "main",
        False,
        lambda: [],
        lambda: [legacy | {"state": "closed"}],
        lambda: [],
        lambda n: [],
        BOT,
        lambda n: None,
    )
    assert declined.rows == [] and declined.declined == 12  # no second question asked


# -- D17: the legacy spellings are refused on a write -------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        "<!-- shipmill-upgrade: changelog-fragments 0.37.0 -->",
        "<!-- shipmill-direction -->",
        "<!-- shipmill-permission: deployments read -->",
    ],
)
def test_s160_d17_shipmill_gh_refuses_a_legacy_spelling(line: str) -> None:
    for body in (f"{line}\ntext", f"Prose first.\n{line}\n"):
        with pytest.raises(Refused) as raised:
            hold_malformed_markers(comment(body))
        refusal = raised.value.refusals[0]
        assert refusal.code is Code.MARKER_MALFORMED and "legacy spelling of kind" in refusal.message
        assert "marker render" in (refusal.fix or "")
    with pytest.raises(Refused):
        hold_malformed_markers([], edit_of(f"{line}\ntext"))
    kind = line.removeprefix("<!-- shipmill-").split(":", 1)[0].split(" ", 1)[0]
    assert [(n, claimed) for n, claimed, _ in marker_text.written(line, REPO)] == [(1, kind)]


def test_s160_d17_a_shipmill_spelling_of_no_registered_kind_still_passes() -> None:
    hold_malformed_markers(comment("<!-- shipmill-someday: x -->\ntext"))


# -- the guard: kinds no session writes ---------------------------------------------------------


@pytest.mark.parametrize(
    "pair",
    [configs.upgrade_pair("changelog-fragments", "0.37.0"), configs.permission_pair("deployments", "read")],
    ids=["upgrade", "permission"],
)
def test_s160_3_a_hand_upgrade_or_permission_pair_is_refused_on_create_and_edit(pair: str) -> None:
    for args in (comment(pair), ["issue", "create", "-R", REPO, "--title", "t", "--body", f"{pair}\ntext"]):
        with pytest.raises(Refused) as raised:
            hold_writer_by_operation(args, NO_PAIRS, unread)
        assert raised.value.refusals[0].code is Code.WRITER_BY_OPERATION
    with pytest.raises(Refused) as raised:
        hold_edit_by_operation(edit_of(f"{pair}\ntext"), marked("text"))
    assert raised.value.refusals[0].code is Code.WRITER_BY_OPERATION


@pytest.mark.parametrize(
    "body",
    [
        configs.upgrade("changelog-fragments", "0.37.0", "text"),
        marked(permission_notice.body(notices.DEPLOYMENTS, notices.USER_APP, notices.PAGE, [], HOME)),
    ],
    ids=["upgrade", "permission"],
)
def test_s160_3_an_edit_keeping_the_writers_pair_passes(body: str) -> None:
    # the writers post through the GitHub client, never shipmill gh; a session's later edit of the
    # issue's text, through shipmill gh, keeps the pair its writer wrote and passes
    hold_edit_by_operation(edit_of(f"{body}\nA note added by hand."), marked(body))


def test_s160_3_a_session_posts_the_direction_pair_through_shipmill_gh() -> None:
    body = f"{config_marks.direction_pair()}\nWrite the product's direction ..."
    args = ["issue", "create", "-R", REPO, "--title", "t", "--body", body]
    hold_writer_by_operation(args, NO_PAIRS, unread)
    hold_malformed_markers(args)
