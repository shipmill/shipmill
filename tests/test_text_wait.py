"""Spec 126: the text-wait label, written by chains.py link and unlink with the link change, and
checked by shipmill-setup; no reconcile writes any label since spec 131"""

import subprocess
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.agent_marker import marked
from shipmill.model import ItemRef

from . import items
from .test_chains import APP_AUTHOR, APP_CONFIG, Forge, link, run_link
from .test_chains import ch as ch  # noqa: F401  (the fixtures)
from .test_chains import forge as forge  # noqa: F401
from .test_setup_state import ss as ss  # noqa: F401  (the fixture)
from .test_setup_state import write

TEXT_WAIT = "text-wait"
REFUSED = "Issues must belong to the same owner"


def unlink(ch: ModuleType, forge: Forge, *argv: str) -> int:
    result: int = ch.main(
        ["unlink", *argv],
        run=forge,
        write=forge,
        edit=forge.edit,
        comment=forge.comment,
        label=forge.write_label,
        delete=forge.delete,
    )
    return result


def own(*depends: str) -> str:
    """shipmill's own issue body, its item pair naming depends (S-160-23)"""
    return items.body("The work", builds="docs/specs/001-work.md", depends=depends)


# -- S-126-8: chains.py link and unlink (since spec 160: the records S-160-23 names)


def test_s126_8_a_text_only_link_adds_text_wait_once(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.refuse_write = REFUSED
    forge.add("o/r#5", own())
    forge.add("someone/else#2")
    assert link(ch, forge, "o/r#5", "--blocked-by", "someone/else#2") == 0
    assert forge.writes() == ["addBlockedBy", "PATCH", "+text-wait"]  # the refused mutation, the pair, the label
    assert forge.labelled("o/r#5") == {TEXT_WAIT}
    out = capsys.readouterr().out
    assert f"text only: {REFUSED}" in out and "added label text-wait to o/r#5" in out

    # Again: the issue carries it already, so adding it is no write and no failure
    forge.calls.clear()
    assert link(ch, forge, "o/r#5", "--blocked-by", "someone/else#2") == 0
    assert forge.writes() == ["addBlockedBy"]
    assert forge.labelled("o/r#5") == {TEXT_WAIT}
    assert capsys.readouterr().out.strip() == f"text only: {REFUSED}"


@pytest.mark.parametrize(
    "records",
    [
        ("o/r#4",),  # the pair was the wait's only record
        (),  # a stale label: the relation alone
        ("o/r#3", "#4"),  # another item a relation already records
    ],
)
def test_s126_8_the_relation_that_records_the_last_record_removes_text_wait(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str], records: tuple[str, ...]
) -> None:
    forge.page = 1  # the blockers are read across pages
    a = forge.add("o/r#5", own(*records), labels=(TEXT_WAIT, "bug"))
    forge.add("o/r#4")
    forge.blocked.add((a, forge.add("o/r#3")))
    assert link(ch, forge, "o/r#5", "--blocked-by", "o/r#4") == 0
    assert forge.writes() == ["addBlockedBy", "-text-wait"]
    assert forge.labelled("o/r#5") == {"bug"}
    assert "removed label text-wait from o/r#5" in capsys.readouterr().out


def test_s126_8_a_record_still_unrecorded_keeps_text_wait(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.add("o/r#5", own("someone/else#2", "o/r#4"), labels=(TEXT_WAIT,))
    forge.add("o/r#4")
    forge.add("someone/else#2")  # a link the forge refused before
    assert link(ch, forge, "o/r#5", "--blocked-by", "o/r#4") == 0
    assert forge.writes() == ["addBlockedBy"]
    assert forge.labelled("o/r#5") == {TEXT_WAIT}
    assert "label" not in capsys.readouterr().out

    # a person's issue: the App's waits-on comment on an item with no relation keeps it too
    forge = Forge(ch)
    forge.add("o/r#5", "Needs the parser.", labels=(TEXT_WAIT,))
    forge.add("o/r#4")
    forge.add("o/r#7", kind="PullRequest")
    forge.wait("o/r#5", "o/r#7")  # an issue waiting on a pull request, which no relation holds
    assert link(ch, forge, "o/r#5", "--blocked-by", "o/r#4") == 0
    assert forge.writes() == ["addBlockedBy"] and forge.labelled("o/r#5") == {TEXT_WAIT}


def test_s126_8_unlink_removes_text_wait_with_the_last_unrecorded_record(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.add("o/r#5", own("someone/else#2"), labels=(TEXT_WAIT,))
    forge.add("someone/else#2")
    assert unlink(ch, forge, "o/r#5", "--blocked-by", "someone/else#2") == 0
    assert forge.writes() == ["PATCH", "comment", "-text-wait"]  # in the same call as the pair
    assert forge.labelled("o/r#5") == set()
    assert "removed label text-wait from o/r#5" in capsys.readouterr().out

    # A relation unlink takes off with its record: the record left is recorded, so the label goes
    forge = Forge(ch)
    forge.page = 1
    a = forge.add("o/r#5", own("o/r#4", "o/r#3"), labels=(TEXT_WAIT,))
    forge.blocked |= {(a, forge.add("o/r#4")), (a, forge.add("o/r#3"))}
    assert unlink(ch, forge, "o/r#5", "--blocked-by", "o/r#4") == 0
    assert forge.writes() == ["removeBlockedBy", "PATCH", "comment", "-text-wait"]
    assert forge.labelled("o/r#5") == set()

    # a person's issue: the App's waits-on comment deleted, and the label with it
    forge = Forge(ch)
    forge.add("o/r#5", "Needs the parser.", labels=(TEXT_WAIT,))
    forge.add("someone/else#2")
    forge.wait("o/r#5", "someone/else#2")
    assert unlink(ch, forge, "o/r#5", "--blocked-by", "someone/else#2") == 0
    assert forge.writes() == ["delete", "comment", "-text-wait"]


def test_s126_8_unlink_keeps_text_wait_while_an_unrecorded_record_is_left(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.add("o/r#5", own("x/y#9", "someone/else#2"), labels=(TEXT_WAIT,))
    forge.add("someone/else#2")
    forge.add("x/y#9")
    assert unlink(ch, forge, "o/r#5", "--blocked-by", "someone/else#2") == 0
    assert forge.writes() == ["PATCH", "comment"]
    assert forge.labelled("o/r#5") == {TEXT_WAIT}

    # Nothing taken off: no label write either
    forge.calls.clear()
    assert unlink(ch, forge, "o/r#5", "--blocked-by", "someone/else#2") == 0
    assert forge.writes() == []
    assert "not linked" in capsys.readouterr().out


def test_s126_8_a_child_link_and_a_pull_request_never_touch_text_wait(ch: ModuleType, forge: Forge) -> None:
    forge.refuse_write = REFUSED
    forge.add("o/r#1", own())
    forge.add("someone/else#2")
    with pytest.raises(SystemExit):  # a refused sub-issue relation records nothing (#3037 F-6)
        link(ch, forge, "o/r#1", "--child", "someone/else#2")
    assert forge.writes() == ["addSubIssue"]
    assert forge.labelled("o/r#1") == set()

    forge = Forge(ch)
    forge.add("o/r#7", marked("Body"), kind="PullRequest")  # shipmill's own: its link is a waits-on pair (S-160-23)
    forge.add("o/r#4")
    assert link(ch, forge, "o/r#7", "--blocked-by", "o/r#4") == 0
    assert forge.writes() == ["wait"]


def test_s126_8_main_with_write_and_edit_but_no_label_refuses_the_label_write(ch: ModuleType, forge: Forge) -> None:
    forge.refuse_write = REFUSED
    forge.add("o/r#5", own())
    forge.add("someone/else#2")
    with pytest.raises(ValueError, match="main takes label with write and edit"):
        ch.main(["link", "o/r#5", "--blocked-by", "someone/else#2"], run=forge, write=forge, edit=forge.edit)


# -- S-126-9: the label goes with the link change, through the same gh


def test_s126_9_the_label_is_written_in_the_link_call_through_the_writes_gh(
    ch: ModuleType, forge: Forge, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.refuse_write = REFUSED
    forge.add("o/r#5", own(), author=APP_AUTHOR)  # the App's own issue: APP_CONFIG sets app_id
    forge.add("someone/else#2")
    code, git = run_link(ch, forge, tmp_path, APP_CONFIG, "o/r", "o/r#5", "--blocked-by", "someone/else#2")
    assert code == 0
    assert forge.writes() == ["addBlockedBy", "PATCH", "+text-wait"]
    prefix = ch.writer(tmp_path / "repo")
    assert git.writes() == [prefix] * 3  # the relation, the pair, and the label: one `shipmill gh`
    label = git.ran[-1]
    assert label[len(prefix) :] == [
        *["api", "--silent", "-X", "POST", "repos/o/r/issues/5/labels", "-f", "labels[]=text-wait"]
    ]
    assert "added label text-wait to o/r#5" in capsys.readouterr().out


def test_s126_9_the_label_writer_is_rest_and_a_failure_exits_2(
    ch: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    ran: list[list[str]] = []

    def execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        ran.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    label = ch.gh_labeler(["shipmill", "gh"], execute)
    label(ItemRef("O/r", 5), TEXT_WAIT, True)
    label(ItemRef("O/r", 5), TEXT_WAIT, False)
    assert ran == [
        ["shipmill", "gh", "api", "--silent", "-X", "POST", "repos/O/r/issues/5/labels", "-f", "labels[]=text-wait"],
        ["shipmill", "gh", "api", "--silent", "-X", "DELETE", "repos/O/r/issues/5/labels/text-wait"],
    ]

    def refuse(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 2, "", "error: the App's private key is missing\n")

    with pytest.raises(SystemExit) as exit_:
        ch.gh_labeler(["shipmill", "gh"], refuse)(ItemRef("o/r", 5), TEXT_WAIT, True)
    assert exit_.value.code == 2
    err = capsys.readouterr().err
    assert "the App's private key is missing" in err and "adding the label text-wait on o/r#5 failed" in err


# -- S-126-18: shipmill-setup checks the label


@pytest.mark.parametrize("config", [None, 'mode = "release"\n', '[agents]\nprompt = "x"\nmode = "headless"\n'])
def test_s126_18_labels_missing_names_text_wait(ss: ModuleType, tmp_path: Path, config: str | None) -> None:
    if config is not None:
        write(tmp_path, ".github/shipmill.toml", config)
    wanted = ss.wanted_labels(tmp_path)
    assert wanted[TEXT_WAIT][1].startswith("A wait no blocked-by relation records")
    have = {name for name in wanted if name != TEXT_WAIT}
    row = ss.labels_row([name for name in wanted if name not in have], wanted)
    assert (row.state, row.detail) == ("LABELS_MISSING", TEXT_WAIT)
    assert " text-wait," in ss.labels_row([], wanted).detail
