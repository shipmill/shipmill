"""#2327: a state label write doesn't end the idle reading it labels. The write moves the
item's updatedAt past the hand, so watch_state.py's idle reading (#2085) leaves out an
updatedAt that labels.json's `written` records for the item, as the walk's Pick does
(S-123-4), and `shipmill labels` run by hand records its writes' updatedAt there as a sweep
tick's reconcile does. Only the exact stamp is left out: a later change ends the reading"""

import datetime as dt
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.label_reconcile import LABELS, Record, load, save
from shipmill.walk import HANDED, End, Hand, Handed, Head
from tests.test_app_gh import Host, host
from tests.test_ended_hand_idle import HANDS, SUBJECTS_GH
from tests.test_state_labels import Gh, Reads, checkout, run
from tests.test_watch_gate_idle import SCRIPT, idle, rows
from tests.test_watch_gate_idle import Host as WatchHost

__all__ = ["host"]  # the fixture: a home and a PATH whose gh is a fake

UTC = dt.timezone.utc  # noqa: UP017 (the script runs under 3.10 too)
AT = dt.datetime(2026, 12, 7, 5, 0, tzinfo=UTC)  # the hand
NOW = AT + dt.timedelta(hours=1)
STAMP = AT + dt.timedelta(minutes=10)  # the updatedAt the label write left
SESSION = "ed3fe4e3-00a4-4665-a8b1-197c2aef15d7"
SHA = "a" * 40


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    spec = importlib.util.spec_from_file_location("watch_state_label_write", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


def labels_json(path: Path, written: dict[int, dt.datetime]) -> Path:
    save(path, Record(STAMP, len(written), None, written))
    return path


def test_2327_the_stamp_a_label_write_left_keeps_the_subject_idle(ws: ModuleType, tmp_path: Path) -> None:
    handed = tmp_path / HANDED
    Handed(
        {
            "ISSUES NEEDS_PR #35": Hand(SESSION, AT, ended=End.OK),
            "PRS_OPEN #41": Hand(SESSION, AT, Head(SHA, "SUCCESS"), ended=End.OK),
        }
    ).save(handed)
    written = ws.label_writes(labels_json(tmp_path / LABELS, {35: STAMP, 41: STAMP}))
    assert written == {35: STAMP, 41: STAMP}
    labelled = {35: ws.Subject(STAMP), 41: ws.Subject(STAMP, SHA, "SUCCESS")}
    found = ws.idle_rows(handed, NOW, reads=labelled, written=written)
    assert [(r.state, r.subject) for r in found] == [
        ("GATE_IDLE", "ISSUES NEEDS_PR #35"),
        ("GATE_IDLE", "PRS_OPEN #41"),
    ]
    assert ws.idle_rows(handed, NOW, reads=labelled) == []  # without the stamps: read as changed, as before
    # a change by anybody after the label write still ends the idle reading
    later = STAMP + dt.timedelta(seconds=1)
    assert ws.idle_rows(handed, NOW, reads={35: ws.Subject(later)}, written=written) == []
    # another item's stamp explains nothing
    assert ws.idle_rows(handed, NOW, reads={35: ws.Subject(STAMP)}, written={41: STAMP}) == []
    # the stamp leaves out the updatedAt alone: a pull request's moved head still reads changed
    moved = {41: ws.Subject(STAMP, "b" * 40, "SUCCESS")}
    assert ws.idle_rows(handed, NOW, reads=moved, written=written) == []


def test_2327_a_missing_labels_json_has_no_stamps_and_a_malformed_one_is_refused(
    ws: ModuleType, tmp_path: Path
) -> None:
    assert ws.label_writes(tmp_path / LABELS) == {}
    for text in ("not json", "[]", '{"written": {}}', json.dumps({"at": "x", "changed": 0, "error": None})):
        path = tmp_path / LABELS
        path.write_text(text, encoding="utf-8")
        with pytest.raises(ws.Refused, match="labels.json"):
            ws.label_writes(path)
    bad = {"at": STAMP.isoformat(), "changed": 1, "error": None, "written": {"35": "2026-12-07T05:10:00"}}
    (tmp_path / LABELS).write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ws.Refused, match="labels.json"):
        ws.label_writes(tmp_path / LABELS)  # a stamp with no time zone, as the package refuses it


class Stamped(Reads):
    """Reads, plus GitHub's answer to the written items' updatedAt query"""

    def __init__(self, stamps: dict[int, dt.datetime], carried: dict[int, list[str]] | None = None) -> None:
        super().__init__(carried)
        self.stamps = stamps

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[:3] == ["gh", "api", "graphql"] and "issueOrPullRequest(" in cmd[4]:
            self.seen.append(cmd)
            nodes = {f"i{n}": {"updatedAt": at.isoformat().replace("+00:00", "Z")} for n, at in self.stamps.items()}
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"data": {"repository": nodes}}), "")
        return super().__call__(cmd)


def state(root: Path) -> Path:
    return root / ".git" / "shipmill" / LABELS


def test_2327_shipmill_labels_records_its_writes_updated_at_and_the_next_read_stays_idle(
    ws: ModuleType, tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path)
    reads, gh = Stamped({4: STAMP, 9: STAMP}), Gh()
    assert run(root, host, reads, gh) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "2 changed, 0 unchanged"
    found = load(state(root))
    assert found is not None and found.changed == 2 and found.error is None
    assert found.written == {4: STAMP, 9: STAMP}
    queries = [c for c in reads.seen if c[:3] == ["gh", "api", "graphql"] and "issueOrPullRequest(" in c[4]]
    assert len(queries) == 1  # one read of the written items' updatedAt

    # the next idle reading leaves the write out: #4's hand stays GATE_IDLE
    handed = tmp_path / HANDED
    Handed({"ISSUES NEEDS_PR #4": Hand(SESSION, AT, ended=End.OK)}).save(handed)
    found_rows = ws.idle_rows(handed, NOW, reads={4: ws.Subject(STAMP)}, written=ws.label_writes(state(root)))
    assert [r.subject for r in found_rows] == ["ISSUES NEEDS_PR #4"]

    # an --item run adds its stamp and keeps the others
    later = STAMP + dt.timedelta(minutes=5)
    assert run(root, host, Stamped({9: later}), Gh(), "--item", "9") == 0
    found = load(state(root))
    assert found is not None and found.written == {4: STAMP, 9: later}


def test_2327_a_dry_run_or_a_run_that_writes_nothing_records_nothing(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path)
    reads = Stamped({4: STAMP, 9: STAMP})
    assert run(root, host, reads, Gh(), "--dry-run") == 0
    assert not state(root).exists()
    matching = Stamped({}, carried={4: ["holder:maintainer", "step:accept"], 9: ["holder:agent", "step:land"]})
    assert run(root, host, matching, Gh()) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "0 changed, 2 unchanged"
    assert not state(root).exists()
    assert not any(c[:3] == ["gh", "api", "graphql"] and "issueOrPullRequest(" in c[4] for c in matching.seen)


def test_2327_the_full_report_reads_the_stamps_from_the_gates_state_directory(tmp_path: Path) -> None:
    """test_ended_hand_idle's hands: #37 was written on after its hand; its updatedAt is the
    one a label write recorded, so it reads GATE_IDLE beside #35 and #41"""
    watch = WatchHost(tmp_path)
    (tmp_path / "fakes" / "gh").write_text(SUBJECTS_GH.replace("{python}", sys.executable), encoding="utf-8")
    watch.handed({k: h.record() for k, h in HANDS.items()})
    after = HANDS["ISSUES NEEDS_PR #37"].at + dt.timedelta(minutes=1)  # test_ended_hand_idle's AFTER
    labels_json(watch.work / ".git" / "shipmill" / LABELS, {37: after})
    assert [r["subject"] for r in idle(rows(watch.watch("--no-host")))] == [
        "ISSUES NEEDS_PR #35",
        "ISSUES NEEDS_PR #37",
        "PRS_OPEN #41",
    ]
