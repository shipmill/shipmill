"""#1995: `status --summary` and `queue` read triage_state.py with --open-by-number, which lists
the open issues' numbers beside the first query and reads those past its page by number,
beside each other, instead of one page after another. The read gives the same issues in the
same order as the paged read; a list that fails, or a read GitHub's resource limits reject,
falls back to the paged read; a numbered read that fails keeps its own error"""

import importlib.util
import json
import random
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill import status
from shipmill.state import triage as triage_state

from .triage_out import answering

ROOT = Path(__file__).resolve().parents[1]
TRIAGE = ROOT / "skills" / "github-issue-triage" / "scripts" / "triage_state.py"
WATCH = ROOT / "skills" / "github-ship-watch" / "scripts" / "watch_state.py"
NOW = "2026-12-12T12:00:00+00:00"


def load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ts() -> ModuleType:
    return triage_state


def issue(number: int) -> dict[str, Any]:
    """An open issue as the open issues' pages and a numbered read give it, comments and all"""
    many = number % 7 == 0  # some fill their comments' page, so a follow-up read starts for them
    comments = [
        {"body": f"note {i}", "createdAt": "2026-09-10T10:00:00Z", "author": {"__typename": "User", "login": "amy"}}
        | {"authorAssociation": "OWNER"}
        for i in range(50 if many else 1)
    ]
    done = {"hasNextPage": False, "endCursor": None}
    return {
        "number": number,
        "title": f"issue {number}",
        "body": "",
        "updatedAt": "2026-12-01T10:00:00Z",
        "author": {"__typename": "User", "login": "amy"},
        "authorAssociation": "OWNER",
        "milestone": None,
        "labels": {"pageInfo": {"hasNextPage": False}, "nodes": []},
        "assignees": {"nodes": []},
        "comments": {"nodes": comments},
        "timelineItems": {"pageInfo": done, "nodes": []},
        "blockedBy": {"pageInfo": done, "nodes": []},
        "subIssues": {"pageInfo": done, "nodes": []},
        "parent": None,
    }


def values(cmd: list[str]) -> tuple[str, dict[str, str]]:
    """A gh api graphql command's query and its variables"""
    query = next(a for a in cmd if a.startswith("query="))[len("query=") :]
    found = dict(a.split("=", 1) for a in cmd[5:] if a not in ("-f", "-F", "--include") and not a.startswith("query="))
    return query, found


class Forge:
    """GitHub's answers for a repo whose open issues are ``numbers``, newest first: the first
    query, the open issues' later pages, the number lists, and the numbered reads, each after
    a delay its seed picks; ``refuse`` names the kinds of call it fails"""

    def __init__(self, numbers: list[int], seed: str = "", refuse: dict[str, tuple[int, str]] | None = None) -> None:
        self.numbers = numbers
        self.seed = seed
        self.refuse = refuse or {}
        self.lock = threading.Lock()
        self.calls: list[str] = []

    def page(self, start: int, size: int) -> dict[str, Any]:
        nodes = [issue(n) for n in self.numbers[start : start + size]]
        more = start + size < len(self.numbers)
        return {"pageInfo": {"hasNextPage": more, "endCursor": f"c{start + size}" if more else None}, "nodes": nodes}

    def kind(self, query: str, found: dict[str, str]) -> str:
        if "totalCount" in query and "nodes { number }" in query:
            return ("newest" if "direction: DESC" in query else "oldest") + ":" + found.get("cursor", "c0")
        if "issueOrPullRequest" in query:
            return "numbered:" + ",".join(re.findall(r"\bi(\d+):", query))
        if "tags: refs" in query and "open: issues" in query:
            return "first"
        if "open: issues" in query:
            return "open:" + found["cursor"]
        if "comments(last: $size" in query:
            return "comments:" + found["number"]
        return "other"

    def answer(self, kind: str, query: str, found: dict[str, str]) -> dict[str, Any]:
        if kind == "first":
            open_ = self.page(0, int(found["size"]))
            tags = {"pageInfo": {"hasPreviousPage": False, "startCursor": None}, "nodes": []}
            empty = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}
            repo = {"open": open_, "tags": tags, "closed": {"nodes": []}, "vetoable": empty}
            return {"data": {"repository": repo}}
        if kind.startswith("open:"):
            return {"data": {"repository": {"open": self.page(int(found["cursor"][1:]), int(found["size"]))}}}
        if kind.startswith(("newest:", "oldest:")):
            order = self.numbers if kind.startswith("newest:") else self.numbers[::-1]
            start = int(found.get("cursor", "c0")[1:])
            more = start + 100 < len(order)
            nodes = [{"number": n} for n in order[start : start + 100]]
            info = {"hasNextPage": more, "endCursor": f"c{start + 100}" if more else None}
            return {"data": {"repository": {"open": {"totalCount": len(order), "pageInfo": info, "nodes": nodes}}}}
        if kind.startswith("numbered:"):
            asked = [int(n) for n in kind.split(":", 1)[1].split(",")]
            return {"data": {"repository": {f"i{n}": {"state": "OPEN", **issue(n)} for n in asked}}}
        if kind.startswith("comments:"):
            nodes = issue(int(found["number"]))["comments"]["nodes"]
            return {
                "data": {
                    "repository": {"issue": {"comments": {"pageInfo": {"hasPreviousPage": False}, "nodes": nodes}}}
                }
            }
        raise AssertionError(f"no answer for {query[:200]}")

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        query, found = values(cmd)
        kind = self.kind(query, found)
        time.sleep(random.Random(self.seed + kind).uniform(0, 0.05))
        with self.lock:
            self.calls.append(kind)
        refused = next((r for k, r in self.refuse.items() if kind.startswith(k)), None)
        if refused is not None:
            return subprocess.CompletedProcess(cmd, refused[0], refused[1], f"gh: refused {kind}\n")
        return subprocess.CompletedProcess(cmd, 0, json.dumps(self.answer(kind, query, found)), "")

    def made(self, prefix: str) -> list[str]:
        with self.lock:
            return sorted(c for c in self.calls if c.startswith(prefix))


def paged(ts: ModuleType, numbers: list[int]) -> tuple[dict[str, Any], Forge]:
    forge = Forge(numbers)
    ahead = ts.Ahead(forge)
    data = ts.fetch("o/r", 1, run=ahead.graphql, ahead=ahead, now=ts.timestamp(NOW))
    ahead.pool.shutdown(wait=True)
    return data, forge


def by_number(ts: ModuleType, forge: Forge) -> dict[str, Any]:
    ahead = ts.Ahead(forge)
    data: dict[str, Any] = ts.fetch("o/r", 1, run=ahead.graphql, ahead=ahead, now=ts.timestamp(NOW), by_number=True)
    ahead.pool.shutdown(wait=True)
    return data


def newest_first(count: int) -> list[int]:
    return list(range(1000 + count, 1000, -1))


@pytest.mark.parametrize("count", [47, 129, 199, 230])
@pytest.mark.parametrize("seed", ["a", "b"])
def test_1995_the_open_issues_read_by_number_are_the_paged_reads_in_its_order(
    ts: ModuleType, count: int, seed: str
) -> None:
    numbers = newest_first(count)
    expected, alone = paged(ts, numbers)
    forge = Forge(numbers, seed)
    assert by_number(ts, forge) == expected
    assert [i["number"] for i in expected["open"]["nodes"]] == numbers
    # none of the later pages by cursor: the issues past the first page are read by number, each once
    assert forge.made("open:") == []
    asked = [int(n) for c in forge.made("numbered:") for n in c.split(":", 1)[1].split(",")]
    assert sorted(asked) == sorted(numbers[20:])
    assert all(len(c.split(",")) <= 20 for c in forge.made("numbered:"))
    # the follow-up reads are the paged read's, each made once
    assert forge.made("comments:") == alone.made("comments:")


def test_1995_up_to_a_hundred_and_ninety_nine_open_issues_are_listed_in_one_round(ts: ModuleType) -> None:
    forge = Forge(newest_first(199))
    by_number(ts, forge)
    assert forge.made("newest:") == ["newest:c0"] and forge.made("oldest:") == ["oldest:c0"]
    more = Forge(newest_first(230))
    by_number(ts, more)
    assert more.made("newest:") == ["newest:c0", "newest:c100"] and more.made("oldest:") == ["oldest:c0"]


def test_1995_a_first_page_with_every_open_issue_reads_none_by_number(ts: ModuleType) -> None:
    numbers = newest_first(12)
    expected, _ = paged(ts, numbers)
    forge = Forge(numbers)
    assert by_number(ts, forge) == expected
    assert forge.made("numbered:") == [] and forge.made("open:") == []


@pytest.mark.parametrize("refused", ["newest:", "oldest:"])
def test_1995_a_list_that_fails_falls_back_to_the_paged_read_and_prints_nothing(
    ts: ModuleType, refused: str, capsys: pytest.CaptureFixture[str]
) -> None:
    numbers = newest_first(129)
    expected, _ = paged(ts, numbers)
    forge = Forge(numbers, refuse={refused: (1, "")})
    assert by_number(ts, forge) == expected
    assert capsys.readouterr() == ("", "")
    if refused == "newest:":  # with no list, every page after the first is read by cursor
        assert forge.made("open:") == ["open:c100", "open:c120", "open:c20", "open:c40", "open:c60", "open:c80"]


def test_1995_a_numbered_read_resource_limits_reject_falls_back_to_the_paged_read(ts: ModuleType) -> None:
    numbers = newest_first(129)
    expected, _ = paged(ts, numbers)
    limited = json.dumps({"errors": [{"type": "RESOURCE_LIMITS_EXCEEDED", "message": "too much"}]})
    forge = Forge(numbers, refuse={"numbered:": (1, limited)})
    assert by_number(ts, forge) == expected
    assert forge.made("open:") != []


def test_1995_a_numbered_read_that_fails_keeps_its_own_error(
    ts: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(newest_first(129), refuse={"numbered:": (1, "")})
    with pytest.raises(SystemExit) as exc:
        by_number(ts, forge)
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert err.startswith("gh: refused numbered:") and err.count("\n") == 1  # gh's own line, once


def test_1995_the_summary_and_queue_read_triage_by_number_and_the_gate_does_not() -> None:
    ws = load(WATCH, "watch_state_1995")
    assert ws.triage_command("o/r", by_number=True)[-1] == "--open-by-number"
    assert "--open-by-number" not in ws.triage_command("o/r")  # the gate's walk and the full report page as before
    seen: list[list[str]] = []

    def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        seen.append(cmd)
        return answering(subprocess.CompletedProcess(cmd, 0, "", ""))

    status.read_issues("o/r", run, None, by_number=True)
    status.read_issues("o/r", run, None)
    assert seen[0][-1] == "--open-by-number" and "--open-by-number" not in seen[1]


def test_1995_the_script_prints_the_same_lines_by_number(tmp_path: Path) -> None:
    """The whole run over a fake gh: the same --json lines, exit code, and stderr either way"""
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    gh = fakes / "gh"
    gh.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        f"sys.path.insert(0, {str(Path(__file__).parent.parent)!r})\n"
        "from tests.test_1995_open_by_number import Forge\n"
        "proc = Forge([n for n in range(1047, 1000, -1)])(['gh', *sys.argv[1:]])\n"
        "sys.stdout.write(proc.stdout); sys.stderr.write(proc.stderr); sys.exit(proc.returncode)\n",
        encoding="utf-8",
    )
    gh.chmod(0o700)
    env = {"PATH": f"{fakes}:/usr/bin:/bin", "XDG_STATE_HOME": str(tmp_path / "host-state")}
    outputs = []
    for flags in ([], ["--open-by-number"]):
        proc = subprocess.run(
            [sys.executable, str(TRIAGE), "o/r", "--json", "--closed", "1", *flags],
            capture_output=True,
            text=True,
            check=False,
            env=env,
            cwd=tmp_path,
        )
        outputs.append((proc.returncode, proc.stdout, proc.stderr))
    assert outputs[0] == outputs[1]
    assert outputs[0][0] in (0, 1) and len(json.loads(outputs[0][1])["rows"]) == 47


def test_1995_the_list_narrows_by_label_as_the_open_issues_pages_do(ts: ModuleType) -> None:
    assert 'issues(states: OPEN, labels: ["a"], first: 100' in ts.numbers_query(["a"])
    assert "direction: ASC" in ts.numbers_query(direction="ASC") and "totalCount" in ts.numbers_query()


class Shifting(Forge):
    """The newest list is answered first; then #1150 closes and #999 reopens; then the oldest
    list, so the two lists, read at different moments, hold as many numbers as are open"""

    def __init__(self) -> None:
        super().__init__(newest_first(200))
        self.newest_done = threading.Event()

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        query, found = values(cmd)
        kind = self.kind(query, found)
        if kind.startswith("oldest:"):
            assert self.newest_done.wait(10)
            with self.lock:
                self.numbers = [n for n in self.numbers if n != 1150] + [999]
        proc = super().__call__(cmd)
        if kind == "newest:c0":
            self.newest_done.set()
        return proc

    def answer(self, kind: str, query: str, found: dict[str, str]) -> dict[str, Any]:
        if kind.startswith("numbered:"):
            asked = [int(n) for n in kind.split(":", 1)[1].split(",")]
            state = {n: ("OPEN" if n in self.numbers else "CLOSED") for n in asked}
            return {"data": {"repository": {f"i{n}": {**issue(n), "state": state[n]} for n in asked}}}
        return super().answer(kind, query, found)


def test_1995_lists_that_do_not_overlap_are_not_taken_for_the_whole(ts: ModuleType) -> None:
    """A close in the newest list and a reopen past the oldest list's end between the two reads
    leave the total unchanged; an issue open the whole time between the two lists is still read"""
    got = [i["number"] for i in by_number(ts, Shifting())["open"]["nodes"]]
    assert 1100 in got
    assert got == sorted(got, reverse=True) and len(got) == len(set(got))


def test_1995_lists_that_only_abut_page_by_cursor_with_the_same_output(ts: ModuleType) -> None:
    numbers = newest_first(200)  # two pages of 100 share no number, so they can't prove they meet
    expected, _ = paged(ts, numbers)
    forge = Forge(numbers)
    assert by_number(ts, forge) == expected
    assert forge.made("open:") != []


class Opened(Forge):
    """The first query sees #1300, opened after the list was read"""

    def answer(self, kind: str, query: str, found: dict[str, str]) -> dict[str, Any]:
        data = super().answer(kind, query, found)
        if kind == "first":
            nodes = [issue(n) for n in ([1300] + self.numbers)[: int(found["size"])]]
            data["data"]["repository"]["open"]["nodes"] = nodes
        return data


def test_1995_a_change_in_the_first_page_reads_no_number_twice(ts: ModuleType) -> None:
    forge = Opened(newest_first(129))
    got = [i["number"] for i in by_number(ts, forge)["open"]["nodes"]]
    assert got == [1300, *newest_first(129)]
    asked = [int(n) for c in forge.made("numbered:") for n in c.split(":", 1)[1].split(",")]
    assert sorted(asked) == sorted(newest_first(129)[19:])  # the list's 20th, which the first page lost, too
