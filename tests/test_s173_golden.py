"""Spec 173 section 2: the recorder of the gate's whole-tick cases, tests/tick_cases.py, and its golden
files. The cases themselves are the tests that import `gate`, `tick_walk` or `walk` from it"""

import contextlib
import datetime as dt
import json
import os
import re
import shutil
import socket
import sqlite3
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

import pytest

from shipmill import autonomy
from shipmill.errors import ReleaseError
from shipmill.gate import state_dir
from shipmill.host.git import Git
from shipmill.requires import running

from . import tick_cases, tick_reads
from .test_gate import ISSUES, NO_PRUNE, NOW, FakeClaude, cfg, checkout, host
from .tick_cases import GOLDEN, ROOT, Case, gate
from .tick_cases import running as case_running

__all__ = ["checkout"]  # the fixture, imported for the tests below

NAME = "tests/test_case.py::test_a_tick"
FILES = sorted(GOLDEN.glob("*.json"))
SECRETS = {
    "a Claude token or key": r"sk-ant-(?:oat|api|ort)\d\d-",
    "a GitHub token": r"\b(?:gh[opsur]_\w{8}|github_pat_\w)",
    "a Slack token": r"\bxox[a-z]-\w",
    "a private key": r"BEGIN [A-Z ]*PRIVATE KEY",
}
PLACES = {
    "a temporary path": r"(?<![\w>.-])/(?:private/)?(?:tmp|var/folders)/|\bpytest-(?:of-|\d)",
    "a home folder": r"(?<![\w>.-])/(?:Users/\w|home/runner\b)",
}


def tick(git: Git, claude: FakeClaude, prompt: str = "/t", now: dt.datetime = NOW) -> None:
    gate(
        git, "romamo/demo", lambda: cfg(prompt), claude, lambda how: [ISSUES], now, autonomy.Hold, NO_PRUNE, login=host
    )


def case(tmp_path: Path, golden: Path, record: bool = False) -> Case:
    return Case(NAME, tmp_path.parent, golden, record)


def fresh(git: Git) -> None:
    """The checkout before its first tick"""
    shutil.rmtree(state_dir(git), ignore_errors=True)


@pytest.fixture
def golden(checkout: Git, tmp_path: Path) -> Path:
    """The record of two ticks: one that starts a session, and one a minute later"""
    folder = tmp_path / "golden"
    with case_running(case(tmp_path, folder, record=True)):
        tick(checkout, FakeClaude())
        tick(checkout, FakeClaude(), now=NOW + dt.timedelta(minutes=1))
    fresh(checkout)
    return folder


def test_s173_1_a_run_that_does_the_same_passes(checkout: Git, tmp_path: Path, golden: Path) -> None:
    held = (golden / "test_case.json").read_bytes()
    with case_running(case(tmp_path, golden)):
        tick(checkout, FakeClaude())
        tick(checkout, FakeClaude(), now=NOW + dt.timedelta(minutes=1))
    assert (golden / "test_case.json").read_bytes() == held  # a comparison writes nothing


def test_s173_1_a_record_holds_the_decision_lines_files_and_effects(golden: Path) -> None:
    first, second = json.loads((golden / "test_case.json").read_text(encoding="utf-8"))["test_a_tick"]
    assert first["decision"]["action"] == "LAUNCH" and first["lines"] and first["exit"] == 0
    assert "state/gate.json" in first["files"] and "state/tick.json" in first["files"]
    assert [next(iter(effect)) for effect in first["effects"]].count("start") == 1
    assert second["decision"]["action"] != "LAUNCH"


def test_s173_1_a_run_that_differs_fails_naming_the_case_and_the_field(
    checkout: Git, tmp_path: Path, golden: Path
) -> None:
    with pytest.raises(AssertionError) as failed, case_running(case(tmp_path, golden)):
        tick(checkout, FakeClaude(), prompt="/other")
    said = str(failed.value)
    assert f"{NAME}, tick 1 differs from" in said
    assert re.search(r"^  effects\[\d+\]\.start\S*: .*/t.* is now .*/other", said, re.M), said


@pytest.mark.parametrize("ticks", [1, 3])
def test_s173_1_a_run_of_fewer_or_more_ticks_fails(checkout: Git, tmp_path: Path, golden: Path, ticks: int) -> None:
    told = "1 tick(s) where" if ticks == 1 else "tick 3: no such record"
    with pytest.raises(AssertionError, match=re.escape(told)), case_running(case(tmp_path, golden)):
        for minute in range(ticks):
            tick(checkout, FakeClaude(), now=NOW + dt.timedelta(minutes=minute))


def test_s173_1_a_case_with_no_record_fails_saying_how_to_make_one(checkout: Git, tmp_path: Path) -> None:
    with (
        pytest.raises(AssertionError, match=r"no such record.*SHIPMILL_TICK_RECORD=1"),
        case_running(case(tmp_path, tmp_path / "none")),
    ):
        tick(checkout, FakeClaude())


def test_s173_1_a_refused_tick_is_recorded_with_its_error(checkout: Git, tmp_path: Path) -> None:
    def refused() -> None:
        with pytest.raises(ReleaseError, match="not romamo/other"):
            gate(checkout, "romamo/other", cfg, FakeClaude(), lambda how: [ISSUES], NOW, autonomy.Hold, NO_PRUNE)

    folder = tmp_path / "golden"
    with case_running(case(tmp_path, folder, record=True)):
        refused()
    [kept] = json.loads((folder / "test_case.json").read_text(encoding="utf-8"))["test_a_tick"]
    assert kept["refused"]["kind"] == "ShipmillError" and "romamo/other" in str(kept["refused"]["message"])
    fresh(checkout)
    with case_running(case(tmp_path, folder)):
        refused()


@pytest.mark.parametrize(
    ("kept", "now", "said"),
    [
        ({"a": [1, 2]}, {"a": [1, 3]}, ["a[1]: 2 is now 3"]),
        ({"a": [1, 2]}, {"a": [1]}, ["a[1]: 2 is gone"]),
        ({"a": [1]}, {"a": [1, 2]}, ["a[1]: 2 is new"]),
        ({"a": 1}, {"b": 1}, ["a: 1 is gone", "b: 1 is new"]),
        ({"f": {"a": 1, "b": 2}}, {"f": {"b": 2, "a": 1}}, ["f: the keys' order ['a', 'b'] is now ['b', 'a']"]),
        ({"a": 1}, {"a": True}, ["a: 1 is now true"]),
        ({"a": None}, {"a": {}}, ["a: null is now {}"]),
        ({"a": [{"b": "x"}]}, {"a": [{"b": "x"}]}, []),
    ],
)
def test_s173_1_each_difference_is_named_by_its_path(kept: object, now: object, said: Sequence[str]) -> None:
    assert list(tick_cases.differences(kept, now)) == said


@pytest.mark.parametrize(
    "text",
    [
        '{\n  "a": 1\n}\n',
        '{"a": 1}\n',
        '{"a":1}\n{"a":2}\n',
        '{"a": 1}\n{"a": 2}\n',
        '{"a":   1}\n',
        '{"a": 1}',
        '{"a": 1, "a": 2}\n',
        "no JSON\n",
        "",
    ],
)
def test_s173_1_a_state_files_record_gives_its_bytes_back(text: str) -> None:
    """Any change of a byte in a file is a difference"""
    [(form, found)] = tick_cases.content(text.encode()).items()
    assert ("\n".join(found) if form == "lines" else tick_cases.FORMS[form][1](found)) == text


def test_s173_2_recording_twice_gives_the_same_bytes(checkout: Git, tmp_path: Path, golden: Path) -> None:
    """Under another temporary folder, as another run has"""
    first = (golden / "test_case.json").read_bytes()
    with tempfile.TemporaryDirectory() as other:
        base = Path(other).resolve()
        shutil.copytree(checkout.root, base / "elsewhere" / checkout.root.name)
        moved = Git(base / "elsewhere" / checkout.root.name)
        with case_running(case(base / "elsewhere", base / "golden", record=True)):
            tick(moved, FakeClaude())
            tick(moved, FakeClaude(), now=NOW + dt.timedelta(minutes=1))
        assert (base / "golden" / "test_case.json").read_bytes() == first


def test_s173_2_a_parameter_that_holds_the_running_version_keeps_its_record_at_a_release(tmp_path: Path) -> None:
    now = Case(f"{NAME}[shipmill=={running()}-x]", tmp_path)
    assert now.name == "test_a_tick[shipmill==<version>-x]"
    assert Case(f"{NAME}[shipmill==1{running()}]", tmp_path).name == f"test_a_tick[shipmill==1{running()}]"


def test_s173_1_local_ports_open_in_a_record_are_held_shut_off_macos() -> None:
    kept = {"start": [{"network": {"allowLocalBinding": True, "allowedDomains": ["a"]}}]}
    shut = {"start": [{"network": {"allowedDomains": ["a"]}}]}
    assert tick_cases.hosted(kept, "darwin") == kept and tick_cases.hosted(kept, "linux") == shut
    assert list(tick_cases.differences(shut, kept)) == ["start[0].network.allowLocalBinding: true is new"]


def test_s173_2_a_records_user_is_a_placeholder(tmp_path: Path) -> None:
    scrub = tick_cases.Scrub(Case(NAME, tmp_path), tick_cases.Given())
    me = os.getuid()
    assert scrub(f"owned by uid {me}, not (uid {me + 1}): chown {me + 1} x") == (
        "owned by uid <uid>, not (uid <uid+1>): chown <uid+1> x"
    )
    assert scrub(f"uid {me + 7} and #{me}") == f"uid {me + 7} and #{me}"


def test_s173_2_a_database_is_recorded_as_its_sql(tmp_path: Path) -> None:
    path = tmp_path / "items.db"
    with contextlib.closing(sqlite3.connect(path)) as made:
        made.execute("PRAGMA journal_mode=WAL")
        made.execute("CREATE TABLE t (n INTEGER)")
        made.execute("INSERT INTO t VALUES (7)")
        made.commit()
    assert 'INSERT INTO "t" VALUES(7);' in tick_cases.content(path.read_bytes())["sqlite"]


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.stem)
def test_s173_2_no_golden_file_holds_a_token_a_temporary_path_or_the_hosts_name(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    name = re.escape(socket.gethostname())
    held = {**SECRETS, **PLACES, "this host's name": rf"(?<![\w.-]){name}(?![\w-])"}
    assert {what: found[0] for what, rule in held.items() if (found := re.search(rule, text))} == {}


def test_s173_2_each_golden_file_is_as_the_recorder_writes_it_and_its_tests_exist() -> None:
    assert FILES
    for path in FILES:
        assert tick_cases.written(tick_cases.load(path)) == path.read_text(encoding="utf-8"), path.name
    assert tick_cases.gone(GOLDEN, ROOT / "tests") == []


def test_s173_1_every_load_of_a_golden_file_opens_it_and_only_the_first_parses_it(tmp_path: Path) -> None:
    """The test map links a file to each test that opens it, so a load of a kept parse must open it too"""
    path = tmp_path / "test_a.json"
    path.write_text("{}\n", encoding="utf-8")
    opened: list[str] = []
    watching = True

    def hook(event: str, args: tuple[object, ...]) -> None:
        if watching and event == "open" and args[0] == str(path):
            opened.append(str(args[1]))

    sys.addaudithook(hook)  # the test map's own way to see an open; a hook can't be taken off, so it goes quiet
    try:
        first = tick_cases.load(path)
        before = len(opened)
        assert tick_cases.load(path) is first  # the kept parse
        assert len(opened) == before + 1
        path.write_text('{"test_b": []}\n', encoding="utf-8")
        assert tick_cases.load(path) == {"test_b": []}
    finally:
        watching = False


def test_s173_21_the_record_of_reads_is_as_the_recorder_writes_it_and_its_calls_exist() -> None:
    kept = tick_reads.load()
    assert tick_reads.READS.read_text(encoding="utf-8") == tick_reads.written(kept)
    calls = {
        f"{path.stem}::{name}": len(found)
        for path in GOLDEN.glob("*.json")
        for name, found in tick_cases.load(path).items()
    }
    assert {test: len(counts) for test, counts in kept.items()} == {test: calls.get(test) for test in kept}


@pytest.mark.parametrize(
    ("kept", "now", "said"),
    [
        ({"tier 4": 2, "hold": 1}, {"tier 4": 1}, []),
        ({"tier 4": 1}, {"tier 4": 2}, ["tier 4: 2, where the old tick made 1"]),
        ({}, {"hold": 1}, ["hold: 1, where the old tick made 0"]),
    ],
)
def test_s173_21_fewer_reads_pass_and_more_or_new_ones_are_named(
    kept: dict[str, int], now: dict[str, int], said: list[str]
) -> None:
    assert list(tick_reads.more(kept, now)) == said


def test_s173_3_the_page_names_each_fix_on_the_gate_once() -> None:
    """The 141 commits up to this slice; tests/test_v2_cases.py holds each row to a test or a reason"""
    page = (ROOT / "docs" / "v2-cases" / "gate.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| `([0-9a-f]{9})`, #\d+(?:, #\d+)*: ", page, re.M)
    assert len(rows) == len(set(rows)) >= 141
