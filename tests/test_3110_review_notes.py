"""#3110: #3094's review notes. F-1: `shipmill link` passes chains.py the App's --bot-login (D-62).
F-2: chains.py link --json prints its failure object on a page cursor that doesn't advance.
F-3: waits_on stops paging once the newest window holds the bot's waits-on pair. F-4: the pool
reads a small first page of an issue's comments and pages back only a longer thread"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill import link, walk
from shipmill.forge import pool_reads
from shipmill.model import ItemRef
from shipmill.state import triage

from . import test_pool as pools
from . import test_s160_issue_depends as waits
from . import threads
from .test_chains import APP_CONFIG
from .test_chains import ch as ch  # noqa: F401  (the fixture)
from .test_chains import checkout as config_checkout
from .test_s160_long_threads import OLDER, LongForge, long_thread, own_comment
from .test_s160_slim_model import noise, older_answer

# -- F-1: link's chains.py run names the App's bot login


def request() -> link.LinkRequest:
    return link.LinkRequest(False, ItemRef("o/r", 5), ItemRef("o/r", 4), False)


def recording(out: str) -> tuple[list[list[str]], link.ChainsRunner]:
    ran: list[list[str]] = []

    def runner(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        ran.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, out, "")

    return ran, runner


def test_3110_f1_run_link_passes_the_apps_bot_login(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ran, runner = recording("linked: o/r#5 is blocked by o/r#4\n")
    asked: list[Path] = []

    def login(root: Path) -> str | None:
        asked.append(root)
        return "shipmill-o[bot]"

    assert link.run_link(request(), tmp_path, runner, login=login) == 0
    assert ran[0][2:] == ["link", "o/r#5", "--blocked-by", "o/r#4", "--bot-login", "shipmill-o[bot]"]
    assert asked == [tmp_path]

    ran.clear()
    assert link.run_link(request(), tmp_path, runner, login=lambda root: None) == 0
    assert ran[0][2:] == ["link", "o/r#5", "--blocked-by", "o/r#4"]  # no App: as before
    capsys.readouterr()


def test_3110_f1_run_json_passes_the_apps_bot_login(tmp_path: Path) -> None:
    ran, runner = recording(json.dumps({"ok": True, "link": "linked"}) + "\n")
    assert link.run_json(request(), tmp_path, runner, login=lambda root: "shipmill-o[bot]") == ("linked", None)
    assert ran[0][2:] == ["link", "o/r#5", "--blocked-by", "o/r#4", "--bot-login", "shipmill-o[bot]", "--json"]

    ran.clear()
    assert link.run_json(request(), tmp_path, runner, login=lambda root: None) == ("linked", None)
    assert ran[0][2:] == ["link", "o/r#5", "--blocked-by", "o/r#4", "--json"]


def test_3110_f1_the_bot_login_comes_from_the_checkouts_app(tmp_path: Path) -> None:
    key = tmp_path / "app.pem"
    key.write_text("key", encoding="utf-8")
    environ = {"SHIPMILL_APP_KEY": str(key)}
    asked: list[tuple[int, Path]] = []

    def login(app_id: int, path: Path) -> str:
        asked.append((app_id, path))
        return "shipmill-o[bot]"

    with_app = config_checkout(tmp_path / "app", APP_CONFIG)
    assert link.app_bot_login(with_app, environ, tmp_path, login) == "shipmill-o[bot]"
    assert asked == [(123, key)]

    # no [agents] app_id: no login read, and none passed
    without = config_checkout(tmp_path / "none", None)
    assert link.app_bot_login(without, environ, tmp_path, login) is None
    # the App's key isn't on this host: no login read, chains.py counts a Bot's records (D-62)
    assert link.app_bot_login(with_app, {"SHIPMILL_APP_KEY": str(tmp_path / "gone.pem")}, tmp_path, login) is None
    assert asked == [(123, key)]


# -- F-2: chains.py link --json on a cursor that doesn't advance


class StuckForge(LongForge):
    """A forge whose older page names the cursor it was read with again"""

    def __call__(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        asked = OLDER.search(query)
        if asked is None:
            return super().__call__(query, variables)
        self.calls.append((query, variables))
        return older_answer({"pageInfo": {"hasPreviousPage": True, "startCursor": asked[2]}, "nodes": []})


@pytest.mark.parametrize("command", ["link", "unlink"])
def test_3110_f2_a_stuck_cursor_prints_the_failure_object(
    ch: ModuleType, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    forge = StuckForge(ch)
    long_thread(forge)
    argv = [command, "o/r#5", "--blocked-by", "o/r#4", "--json", "--bot-login", "shipmill[bot]"]
    with pytest.raises(SystemExit) as exit_:
        ch.main(argv, **waits.writers(forge))
    assert exit_.value.code == 2
    lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    found = json.loads(lines[-1])
    assert found["ok"] is False and found["code"] == "FAILED"
    assert "o/r#5" in found["message"] and "did not advance" in found["message"]
    assert forge.writes() == []


def test_3110_f2_a_stuck_cursor_in_the_cycle_walk_prints_the_failure_object(
    ch: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = StuckForge(ch)
    forge.add("o/r#6")
    forge.add("o/r#7")
    forge.add("o/r#5")
    forge.wait("o/r#7", "o/r#5")  # link's cycle walk reads #7's hold #5, whose cursor sticks
    for n in range(triage.THREAD_WINDOW + 1):
        forge.said("o/r#5", f"+1 ({n})", login="eve", association="OWNER")
    argv = ["link", "o/r#6", "--blocked-by", "o/r#7", "--json", "--bot-login", "shipmill[bot]"]
    with pytest.raises(SystemExit) as exit_:
        ch.main(argv, **waits.writers(forge))
    assert exit_.value.code == 2
    lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    found = json.loads(lines[-1])
    assert found["ok"] is False and found["code"] == "FAILED"
    assert "o/r#5" in found["message"] and "did not advance" in found["message"]
    assert forge.writes() == []


# -- F-3: waits_on reads older comments only when the newest window has no pair


def test_3110_f3_waits_on_stops_at_the_newest_window_when_it_holds_the_pair() -> None:
    queries: list[str] = []
    newest = {
        "pageInfo": {"hasPreviousPage": True, "startCursor": "c2"},
        "nodes": [*noise(3), own_comment(threads.waits_on("o/r#12", "the schema", repo="o/r")), *noise(2)],
    }
    older = {"pageInfo": {"hasPreviousPage": False, "startCursor": "c1"}, "nodes": []}

    def graphql(query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        queries.append(query)
        if 'before: "c2"' in query:
            return older_answer(older)
        return {"data": {"repository": {"i7": {"comments": newest}}}}

    assert walk.waits_on("o/r", [7], "shipmill-o[bot]", graphql) == {7: ItemRef("o/r", 12)}
    assert len(queries) == 1  # the pair in the newest window: no older page read


def test_3110_f3_the_newest_pair_wins_over_an_older_pages() -> None:
    queries: list[str] = []
    newest = {
        "pageInfo": {"hasPreviousPage": True, "startCursor": "c2"},
        "nodes": [own_comment(threads.waits_on("o/r#12", "the schema", repo="o/r")), *noise(2)],
    }
    older = {
        "pageInfo": {"hasPreviousPage": False, "startCursor": "c1"},
        "nodes": [own_comment(threads.waits_on("o/r#9", "the old one", repo="o/r"))],
    }

    def graphql(query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        queries.append(query)
        if 'before: "c2"' in query:
            return older_answer(older)
        return {"data": {"repository": {"i7": {"comments": newest}}}}

    assert walk.waits_on("o/r", [7], "shipmill-o[bot]", graphql) == {7: ItemRef("o/r", 12)}
    assert len(queries) == 1


def test_3110_f3_waits_on_pages_back_when_the_newest_window_has_no_pair() -> None:
    queries: list[str] = []
    newest = {"pageInfo": {"hasPreviousPage": True, "startCursor": "c2"}, "nodes": noise(5)}
    older = {
        "pageInfo": {"hasPreviousPage": False, "startCursor": "c1"},
        "nodes": [own_comment(threads.waits_on("o/r#9", "the old one", repo="o/r"))],
    }

    def graphql(query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        queries.append(query)
        if 'before: "c2"' in query:
            return older_answer(older)
        return {"data": {"repository": {"i7": {"comments": newest}}}}

    assert walk.waits_on("o/r", [7], "shipmill-o[bot]", graphql) == {7: ItemRef("o/r", 9)}
    assert len(queries) == 2


# -- F-4: the pool's first comment page is small, a longer thread paged back whole

LAST = re.compile(r"comments\(last: (\d+)\)")
BEFORE = re.compile(r'issueOrPullRequest\(number: (\d+)\) .*comments\(last: (\d+), before: "c(\d+)-(\d+)"\)')


def test_3110_f4_the_pool_reads_a_small_first_page_and_pages_a_long_thread_back() -> None:
    threads = {4: noise(25), 5: noise(4)}  # #4 longer than the first page, #5 within it
    queries: list[str] = []

    def window(number: int, end: int, size: int) -> dict[str, Any]:
        start = max(0, end - size)
        info = {"hasPreviousPage": start > 0, "startCursor": f"c{number}-{start}"}
        return {"pageInfo": info, "nodes": threads[number][start:end]}

    def graphql(query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        queries.append(query)
        older = BEFORE.search(query)
        if older is not None:
            number, size, end = int(older[1]), int(older[2]), int(older[4])
            return older_answer(window(number, end, size))
        if "issues(" in query:
            size = int(LAST.findall(query)[0])
            nodes = [{**pools.gnode(n), "comments": window(n, len(threads[n]), size)} for n in sorted(threads)]
            page = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": nodes}
            return {"data": {"repository": {"issues": page}}}
        page = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}
        return {"data": {"repository": {"pullRequests": page}}}

    assert "comments(last: 10)" in pool_reads.ISSUE_FIELDS
    found, cut = pool_reads.read_full(pools.REPO, graphql)
    assert not cut
    read = {i.ref.number: [c.body for c in i.comments] for i in found}
    assert read == {n: [c["body"] for c in thread] for n, thread in threads.items()}  # no comment lost
    older = [q for q in queries if BEFORE.search(q)]
    assert len(older) == 1 and "number: 4)" in older[0]  # #4 alone paged back, in one page
    assert len(queries) == 3  # the issues, the pull requests, #4's older page
