"""Spec 111: a postpone's direction paths read by time against the default branch"""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from . import verdicts

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "github-issue-triage" / "scripts" / "triage_state.py"
REPO = ("o", "r")
POSTPONE = verdicts.postponed(", no goal it serves yet.", *verdicts.DIRECTION_FILES)
MAINTAINER = {"author": {"__typename": "User", "login": "ana"}, "authorAssociation": "MEMBER"}
STRANGER = {"author": {"__typename": "User", "login": "eve"}, "authorAssociation": "NONE"}
TAGS = [("v1.2.0", "2026-09-01T10:00:00Z"), ("v1.3.0", "2026-10-01T10:00:00Z")]
OID = "abcdef1234567890abcdef1234567890abcdef12"
WAITS = ("POSTPONED", "waits on docs/product.md, docs/product/**")


@pytest.fixture(scope="module")
def ts() -> ModuleType:
    spec = importlib.util.spec_from_file_location("triage_state", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def tags() -> dict[str, Any]:
    nodes = [{"name": n, "target": {"tagger": {"date": d}}} for n, d in TAGS]
    return {"pageInfo": {"hasPreviousPage": False, "startCursor": None}, "nodes": nodes}


def comment(body: str, at: str, author: dict[str, Any] = MAINTAINER) -> dict[str, Any]:
    return {"createdAt": at, "body": body, **author}


def postponed(*comments: dict[str, Any], number: int = 7) -> dict[str, Any]:
    return {
        "number": number,
        "title": f"issue {number}",
        "body": "",
        "labels": {"nodes": [{"name": "postponed"}]},
        "comments": {"nodes": list(comments) or [comment(POSTPONE, "2026-10-05T10:00:00Z")]},
        "timelineItems": {"nodes": []},
    }


def history(file: list[tuple[str, str]], folder: tuple[tuple[str, str], ...] = ()) -> dict[str, Any]:
    def nodes(commits: list[tuple[str, str]] | tuple[tuple[str, str], ...]) -> dict[str, Any]:
        return {"nodes": [{"oid": o, "committedDate": d} for o, d in commits]}

    return {"defaultBranchRef": {"target": {"file": nodes(file), "folder": nodes(folder)}}}


class Direction:
    """A stand-in GraphQL runner for the direction's history, counting its calls"""

    def __init__(self, repository: dict[str, Any]) -> None:
        self.repository = repository
        self.calls: list[tuple[str, dict[str, str | int]]] = []

    def __call__(self, query: str, variables: dict[str, str | int]) -> dict[str, Any]:
        self.calls.append((query, variables))
        return {"data": {"repository": self.repository}}


class Compare:
    """A stand-in for `gh api repos/o/r/compare/...` listing ``files``"""

    def __init__(self, files: list[str]) -> None:
        self.files = files
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        self.calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, json.dumps({"files": [{"filename": f} for f in self.files]}), "")


def no_graphql(query: str, variables: dict[str, str | int]) -> dict[str, Any]:
    raise AssertionError("no older tags were due")


def revisits(ts: ModuleType, direction: Direction | None, gh: Compare) -> Any:
    reader = None if direction is None else ts.DirectionHistory("o", "r", direction)
    return ts.Revisits("o", "r", tags(), run=no_graphql, execute=gh, direction=reader)


def read(ts: ModuleType, item: dict[str, Any], direction: Direction | None, gh: Compare | None = None) -> Any:
    found = revisits(ts, direction, gh or Compare([]))
    stable = ts.latest_stable(tags()["nodes"])
    return ts.classify_open(item, "Triage:", "postponed", {}, stable, REPO, revisits=found)


def test_s111_1_a_direction_commit_after_the_postpone_reads_revisit(ts: ModuleType) -> None:
    # the comment is newer than the newest stable tag: no tag after it
    gh = Compare([])
    state = read(ts, postponed(), Direction(history([(OID, "2026-10-10T10:00:00Z")])), gh)
    assert state == ("REVISIT", "direction changed in abcdef1 after the postpone")
    assert gh.calls == []


def test_s111_1_a_commit_under_docs_product_counts_the_newest_of_both(ts: ModuleType) -> None:
    older = ("1111111aaaaaaa", "2026-09-01T10:00:00Z")
    direction = Direction(history([older], (("2222222bbbbbbb", "2026-10-06T10:00:00Z"),)))
    assert read(ts, postponed(), direction) == ("REVISIT", "direction changed in 2222222 after the postpone")


def test_s111_1_the_postpone_is_dated_by_the_newest_trusted_triage_comment(ts: ModuleType) -> None:
    # D-16: an untrusted triage comment after the commit doesn't move the postpone's date
    item = postponed(comment(POSTPONE, "2026-10-05T10:00:00Z"), comment(POSTPONE, "2026-10-20T10:00:00Z", STRANGER))
    direction = Direction(history([(OID, "2026-10-10T10:00:00Z")]))
    assert read(ts, item, direction) == ("REVISIT", "direction changed in abcdef1 after the postpone")


def test_s111_2_a_direction_commit_before_the_postpone_waits(ts: ModuleType) -> None:
    assert read(ts, postponed(), Direction(history([(OID, "2026-10-02T10:00:00Z")]))) == WAITS


def test_s111_2_direction_paths_are_not_read_by_the_tags(ts: ModuleType) -> None:
    # postponed before v1.3.0, whose compare lists docs/product.md: the paths read by time only
    item = postponed(comment(POSTPONE, "2026-09-10T10:00:00Z"))
    gh = Compare(["docs/product.md", "docs/product/goals.md"])
    assert read(ts, item, Direction(history([(OID, "2026-09-05T10:00:00Z")])), gh) == WAITS
    assert gh.calls == []


@pytest.mark.parametrize("repository", [history([]), {"defaultBranchRef": None}])
def test_s111_2_no_direction_commit_on_the_default_branch_waits(ts: ModuleType, repository: dict[str, Any]) -> None:
    assert read(ts, postponed(), Direction(repository)) == WAITS


def test_s111_2_another_path_on_the_line_reads_by_spec_061(ts: ModuleType) -> None:
    body = verdicts.postponed(".", "docs/product.md", "src/a/**")
    item = postponed(comment(body, "2026-09-10T10:00:00Z"))
    direction = Direction(history([(OID, "2026-09-05T10:00:00Z")]))
    changed = read(ts, item, direction, Compare(["src/a/x.py"]))
    assert changed == ("REVISIT", "postponed before v1.3.0; src/a/x.py changed")
    unchanged = read(ts, item, direction, Compare(["docs/product.md"]))
    assert unchanged == ("POSTPONED", "waits on docs/product.md, src/a/**")


def test_s111_3_one_query_per_run_for_both_paths(ts: ModuleType) -> None:
    direction = Direction(history([(OID, "2026-10-10T10:00:00Z")]))
    found = revisits(ts, direction, Compare([]))
    stable = ts.latest_stable(tags()["nodes"])
    for number in (7, 8):
        state = ts.classify_open(postponed(number=number), "Triage:", "postponed", {}, stable, REPO, revisits=found)
        assert state[0] == "REVISIT"
    assert len(direction.calls) == 1
    query, variables = direction.calls[0]
    assert query == ts.DIRECTION_HISTORY and variables == {"owner": "o", "name": "r"}
    assert 'path: "docs/product.md"' in query and 'path: "docs/product"' in query


def test_s111_3_no_query_without_a_direction_path_on_the_line(ts: ModuleType) -> None:
    direction = Direction(history([(OID, "2026-10-10T10:00:00Z")]))
    item = postponed(comment(verdicts.postponed(".", "src/a/**"), "2026-10-05T10:00:00Z"))
    assert read(ts, item, direction) == ("POSTPONED", "waits on src/a/**")
    plain = postponed(comment(verdicts.verdict("postponed", "."), "2026-10-05T10:00:00Z"))
    assert read(ts, plain, direction) == ("POSTPONED", "")
    assert direction.calls == []


FAKE_GH = """#!{python}
import json, os, sys
with open(os.environ["FAKE_GH_LOG"], "a") as log:
    if sys.argv[1:3] != ["api", "graphql"]:
        log.write(sys.argv[2] + "\\n")
    else:
        log.write(("direction" if "defaultBranchRef" in sys.argv[4] else "graphql") + "\\n")
if sys.argv[1:3] != ["api", "graphql"]:
    print(json.dumps({{"files": [{{"filename": "docs/product.md"}}]}}))
elif "search(" in sys.argv[4]:  # spec 111's declined requests: none
    print(json.dumps({{"data": {{"search": {{"nodes": []}}}}}}))
elif "defaultBranchRef" in sys.argv[4]:
    print(open(os.environ["FAKE_GH_HISTORY"]).read())
else:
    print(open(os.environ["FAKE_GH_DATA"]).read())
"""


def run_script(tmp_path: Path, cwd: Path, at: str) -> tuple[list[dict[str, Any]], list[str]]:
    fakes = tmp_path / "fakes"
    fakes.mkdir(exist_ok=True)
    gh = fakes / "gh"
    gh.write_text(FAKE_GH.format(python=sys.executable), encoding="utf-8")
    gh.chmod(0o700)
    item = postponed(comment(POSTPONE, at))
    item["labels"]["pageInfo"] = {"hasNextPage": False}
    item["timelineItems"]["pageInfo"] = {"hasNextPage": False, "endCursor": None}
    page = {
        "open": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [item]},
        "tags": tags(),
        "closed": {"nodes": []},
        "vetoable": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []},
    }
    data = tmp_path / "gh.json"
    data.write_text(json.dumps({"data": {"repository": page}}), encoding="utf-8")
    direction = tmp_path / "history.json"
    direction.write_text(json.dumps({"data": {"repository": history([(OID, "2026-10-10T10:00:00Z")])}}), "utf-8")
    log = tmp_path / "gh.log"
    log.write_text("", encoding="utf-8")
    env = {
        "PATH": os.pathsep.join([str(fakes), "/usr/bin", "/bin"]),
        "XDG_STATE_HOME": str(tmp_path / "host-state"),  # the test's own host state (spec 155)
        "FAKE_GH_DATA": str(data),
        "FAKE_GH_HISTORY": str(direction),
        "FAKE_GH_LOG": str(log),
    }
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "o/r", "--json"], capture_output=True, text=True, check=False, env=env, cwd=cwd
    )
    assert proc.returncode in (0, 1), proc.stderr
    return [json.loads(line) for line in proc.stdout.splitlines()], log.read_text(encoding="utf-8").splitlines()


def test_s111_3_the_script_runs_the_query_once_in_a_checkout_with_the_direction(tmp_path: Path) -> None:
    checkout = tmp_path / "checkout"
    (checkout / "docs").mkdir(parents=True)
    (checkout / "docs" / "product.md").write_text("# Product\n", encoding="utf-8")
    # postponed before v1.3.0: a line of direction paths alone starts no compare
    rows, calls = run_script(tmp_path, checkout, "2026-09-10T10:00:00Z")
    assert [(r["state"], r["note"]) for r in rows] == [("REVISIT", "direction changed in abcdef1 after the postpone")]
    assert calls.count("direction") == 1
    assert not any(c.startswith("repos/") for c in calls)


def test_s111_3_the_script_runs_no_query_without_docs_product_md(tmp_path: Path) -> None:
    bare = tmp_path / "bare"
    bare.mkdir()
    rows, calls = run_script(tmp_path, bare, "2026-09-10T10:00:00Z")
    # as before spec 111: the tags read the line, and the compare lists docs/product.md
    assert [(r["state"], r["note"]) for r in rows] == [("REVISIT", "postponed before v1.3.0; docs/product.md changed")]
    assert "direction" not in calls
