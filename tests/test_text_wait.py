"""Spec 126: the text-wait label, written by chains.py link and unlink with the link change, never
by `shipmill labels` or the gate's reconcile, and checked by shipmill-setup"""

import subprocess
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.errors import ReleaseError
from shipmill.item_status import Holder, Kind
from shipmill.queue import Item
from shipmill.state_labels import Open, Request, apply, change, is_state, item_plan, plan, reconcile

from .test_chains import APP_CONFIG, Forge, link, run_link
from .test_chains import ch as ch  # noqa: F401  (the fixtures)
from .test_chains import forge as forge  # noqa: F401
from .test_setup_state import ss as ss  # noqa: F401  (the fixture)
from .test_setup_state import write

TEXT_WAIT = "text-wait"
REFUSED = "Issues must belong to the same owner"


def unlink(ch: ModuleType, forge: Forge, *argv: str) -> int:
    result: int = ch.main(
        ["unlink", *argv], run=forge, write=forge, edit=forge.edit, comment=forge.comment, label=forge.write_label
    )
    return result


# -- S-126-8: chains.py link and unlink


def test_s126_8_a_text_only_link_adds_text_wait_once(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.refuse_write = REFUSED
    forge.add("o/r#5", "Body")
    forge.add("someone/else#2")
    assert link(ch, forge, "o/r#5", "--blocked-by", "someone/else#2") == 0
    assert forge.writes() == ["addBlockedBy", "PATCH", "+text-wait"]  # the refused mutation, the line, the label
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
    ("body", "flags"),
    [
        ("Depends on o/r#4\n", ()),  # the line was the wait's only record
        ("Depends on o/r#4\n", ("--no-text",)),  # the relation alone, as --no-text writes it
        ("Body", ()),  # a stale label: the call writes the line and the relation both
        ("Depends on o/r#3\nDepends on #4\n", ()),  # another line a relation already records
    ],
)
def test_s126_8_the_relation_that_records_the_last_line_removes_text_wait(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str], body: str, flags: tuple[str, ...]
) -> None:
    forge.page = 1  # the blockers are read across pages
    a = forge.add("o/r#5", body, labels=(TEXT_WAIT, "bug"))
    forge.add("o/r#4")
    forge.blocked.add((a, forge.add("o/r#3")))
    assert link(ch, forge, "o/r#5", "--blocked-by", "o/r#4", *flags) == 0
    assert forge.writes()[-1] == "-text-wait"
    assert forge.labelled("o/r#5") == {"bug"}
    assert "removed label text-wait from o/r#5" in capsys.readouterr().out


@pytest.mark.parametrize(
    "line",
    [
        "Depends on #{B1}",  # a placeholder (UNFILLED)
        "Depends on o/r#6 maybe",  # a malformed line
        "Depends on o/r#7",  # a pull request, which no blocked-by relation records
        "Depends on https://github.com/o/r/pull/7",
        "Depends on someone/else#2",  # a link the forge refused before
        "Depends on o/r#8 and o/r#4",  # a line one of whose items has no relation
    ],
)
def test_s126_8_a_line_still_unrecorded_keeps_text_wait(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str], line: str
) -> None:
    forge.add("o/r#5", f"{line}\nDepends on o/r#4\n", labels=(TEXT_WAIT,))
    for ref in ("o/r#4", "o/r#6", "o/r#8", "someone/else#2"):
        forge.add(ref)
    forge.add("o/r#7", kind="PullRequest")
    assert link(ch, forge, "o/r#5", "--blocked-by", "o/r#4") == 0
    assert forge.writes() == ["addBlockedBy"]
    assert forge.labelled("o/r#5") == {TEXT_WAIT}
    assert "label" not in capsys.readouterr().out


def test_s126_8_unlink_removes_text_wait_with_the_last_unrecorded_line(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.refuse_write = REFUSED
    forge.add("o/r#5", "Body\n\nDepends on someone/else#2", labels=(TEXT_WAIT,))
    forge.add("someone/else#2")
    assert unlink(ch, forge, "o/r#5", "--blocked-by", "someone/else#2") == 0
    assert forge.writes() == ["PATCH", "comment", "-text-wait"]  # in the same call as the line
    assert forge.labelled("o/r#5") == set()
    assert "removed label text-wait from o/r#5" in capsys.readouterr().out

    # A relation unlink takes off with its line: the line left is recorded, so the label goes
    forge = Forge(ch)
    forge.page = 1
    a = forge.add("o/r#5", "Depends on o/r#4\nDepends on o/r#3\n", labels=(TEXT_WAIT,))
    forge.blocked |= {(a, forge.add("o/r#4")), (a, forge.add("o/r#3"))}
    assert unlink(ch, forge, "o/r#5", "--blocked-by", "o/r#4") == 0
    assert forge.writes() == ["removeBlockedBy", "PATCH", "comment", "-text-wait"]
    assert forge.labelled("o/r#5") == set()


def test_s126_8_unlink_keeps_text_wait_while_an_unrecorded_line_is_left(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.add("o/r#5", "Depends on #{B1}\nDepends on someone/else#2\n", labels=(TEXT_WAIT,))
    forge.add("someone/else#2")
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
    forge.add("o/r#1")
    forge.add("someone/else#2")
    assert link(ch, forge, "o/r#1", "--child", "someone/else#2") == 0
    assert forge.writes() == ["addSubIssue", "PATCH"]
    assert forge.labelled("o/r#1") == set()

    forge = Forge(ch)
    forge.add("o/r#7", kind="PullRequest")
    forge.add("o/r#4")
    assert link(ch, forge, "o/r#7", "--blocked-by", "o/r#4") == 0
    assert forge.writes() == ["PATCH"]


def test_s126_8_main_with_write_and_edit_but_no_label_refuses_the_label_write(ch: ModuleType, forge: Forge) -> None:
    forge.refuse_write = REFUSED
    forge.add("o/r#5", "Body")
    forge.add("someone/else#2")
    with pytest.raises(ValueError, match="main takes label with write and edit"):
        ch.main(["link", "o/r#5", "--blocked-by", "someone/else#2"], run=forge, write=forge, edit=forge.edit)


# -- S-126-9: the label goes with the link change, through the same gh; labels and the reconcile leave it


def test_s126_9_the_label_is_written_in_the_link_call_through_the_writes_gh(
    ch: ModuleType, forge: Forge, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.refuse_write = REFUSED
    forge.add("o/r#5", "Body")
    forge.add("someone/else#2")
    code, git = run_link(ch, forge, tmp_path, APP_CONFIG, "o/r", "o/r#5", "--blocked-by", "someone/else#2")
    assert code == 0
    assert forge.writes() == ["addBlockedBy", "PATCH", "+text-wait"]
    prefix = ch.writer(tmp_path / "repo")
    assert git.writes() == [prefix] * 3  # the relation, the line, and the label: one `shipmill gh`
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
    label(ch.Ref("O", "r", 5), TEXT_WAIT, True)
    label(ch.Ref("O", "r", 5), TEXT_WAIT, False)
    assert ran == [
        ["shipmill", "gh", "api", "--silent", "-X", "POST", "repos/O/r/issues/5/labels", "-f", "labels[]=text-wait"],
        ["shipmill", "gh", "api", "--silent", "-X", "DELETE", "repos/O/r/issues/5/labels/text-wait"],
    ]

    def refuse(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 2, "", "error: the App's private key is missing\n")

    with pytest.raises(SystemExit) as exit_:
        ch.gh_labeler(["shipmill", "gh"], refuse)(ch.Ref("o", "r", 5), TEXT_WAIT, True)
    assert exit_.value.code == 2
    err = capsys.readouterr().err
    assert "the App's private key is missing" in err and "adding the label text-wait on o/r#5 failed" in err


@dataclass
class Hub:
    """state_labels' Hub over open items, recording each write"""

    opened: dict[int, Open]
    writes: list[tuple[str, int, tuple[str, ...]]] = field(default_factory=list)

    def open_items(self) -> dict[int, Open]:
        return self.opened

    def repo_labels(self) -> frozenset[str]:
        return frozenset()

    def create(self, name: str, description: str, color: str) -> None:
        self.writes.append(("create", 0, (name,)))

    def add(self, number: int, names: Sequence[str]) -> None:
        self.writes.append(("add", number, tuple(names)))

    def remove(self, number: int, name: str) -> None:
        self.writes.append(("remove", number, (name,)))

    def named(self) -> set[str]:
        return {name for _, _, names in self.writes for name in names}


def item(number: int) -> Item:
    return Item(number, Kind.ISSUE, Holder.MAINTAINER, None, None, "why", "clears", None, (), ())


def test_s126_9_labels_and_the_reconcile_never_add_or_remove_text_wait() -> None:
    assert not is_state(TEXT_WAIT)
    carried = Open(4, Kind.ISSUE, frozenset({TEXT_WAIT, "holder:agent"}))
    found = change(carried, ("holder:maintainer",))
    assert (found.add, found.remove) == (("holder:maintainer",), ("holder:agent",))

    # the gate's reconcile (S-123-8), as `shipmill labels` sets every open item
    hub = Hub({4: carried, 6: Open(6, Kind.ISSUE, frozenset())})
    assert reconcile("o/r", lambda: {4: item(4), 6: item(6)}, lambda n: None, hub) == (4, 6)
    assert hub.writes and TEXT_WAIT not in hub.named()

    # --clear takes the state labels down and leaves text-wait
    hub = Hub({4: carried})
    apply(plan(Request((), clear=True), "o/r", hub.opened, dict, lambda n: None, hub), hub)
    assert hub.writes == [("remove", 4, ("holder:agent",))]

    # --item's record naming text-wait is refused before any write
    hub = Hub({4: carried})
    with pytest.raises(ReleaseError, match="no state label"):
        item_plan("o/r", carried, (TEXT_WAIT,), hub)
    assert hub.writes == []


# -- S-126-18: shipmill-setup checks the label


@pytest.mark.parametrize("config", [None, 'mode = "release"\n', '[agents]\nprompt = "x"\nmode = "headless"\n'])
def test_s126_18_labels_missing_names_text_wait(ss: ModuleType, tmp_path: Path, config: str | None) -> None:
    if config is not None:
        write(tmp_path, ".github/shipmill.toml", config)
    wanted = ss.wanted_labels(tmp_path)
    assert wanted[TEXT_WAIT][1].startswith("A Depends on line no blocked-by relation records")
    have = {name for name in wanted if name != TEXT_WAIT}
    row = ss.labels_row([name for name in wanted if name not in have], wanted)
    assert (row.state, row.detail) == ("LABELS_MISSING", TEXT_WAIT)
    assert " text-wait," in ss.labels_row([], wanted).detail
