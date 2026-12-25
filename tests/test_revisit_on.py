"""Spec 061's Revisit on: line: a postponed issue comes back when what it waits on changed"""

import json
import subprocess
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.domain.items import item_rules
from shipmill.forge import repo_reads
from shipmill.state import triage as triage_state

from . import tag_reads, triage_rules, verdicts
from .in_process import gh_answering, triage_run

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "github-issue-triage" / "scripts" / "triage_state.py"
REPO = ("o", "r")
POSTPONE = verdicts.postponed(", no goal it serves yet.", "src/a/**")
# #1766: a postpone counts only from a trusted author (D-16)
MAINTAINER = {"author": {"__typename": "User", "login": "ana"}, "authorAssociation": "MEMBER"}
TAGS = [
    ("v1.1.0", "2026-08-01T10:00:00Z"),
    ("v1.2.0", "2026-09-01T10:00:00Z"),
    ("v1.3.0.dev1", "2026-09-15T10:00:00Z"),
    ("v1.3.0", "2026-10-01T10:00:00Z"),
]


@pytest.fixture(scope="module")
def ts() -> ModuleType:
    return triage_state


def tag(name: str, date: str) -> dict[str, Any]:
    return {"name": name, "target": {"tagger": {"date": date}}}


def tags(cursor: str | None = None, names: list[tuple[str, str]] = TAGS) -> dict[str, Any]:
    nodes = [tag(n, d) for n, d in names]
    return {"pageInfo": {"hasPreviousPage": cursor is not None, "startCursor": cursor}, "nodes": nodes}


def postponed(body: str = POSTPONE, at: str = "2026-09-10T10:00:00Z", number: int = 7) -> dict[str, Any]:
    return {
        "number": number,
        "title": f"issue {number}",
        "body": "",
        "labels": {"nodes": [{"name": "postponed"}]},
        "comments": {"nodes": [{"createdAt": at, "body": body, **MAINTAINER}]},
        "timelineItems": {"nodes": []},
    }


class Compare:
    """A stand-in for `gh api repos/o/r/compare/...`: each call answers the next page"""

    def __init__(self, *pages: list[str], code: int = 0) -> None:
        self.pages = list(pages)
        self.code = code
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        self.calls.append(cmd)
        index = len(self.calls) - 1
        files = self.pages[index] if index < len(self.pages) else []
        out = json.dumps({"status": "ahead", "files": [{"filename": f} for f in files]})
        return subprocess.CompletedProcess(cmd, self.code, out, "gh: Not Found (HTTP 404)\n" if self.code else "")


def no_graphql(query: str, variables: dict[str, str | int]) -> dict[str, Any]:
    raise AssertionError("no older tags were due")


def read(item: dict[str, Any], gh: Compare, connection: dict[str, Any] | None = None) -> tuple[str, str]:
    connection = connection or tags()
    revisits = tag_reads.revisits(connection, no_graphql, gh)
    stable = triage_rules.latest_stable(connection["nodes"])
    state: tuple[str, str] = triage_rules.classify_open(
        item, "Triage:", "postponed", {}, stable, REPO, revisits=revisits
    )
    return state


def test_s061_14_a_postpone_whose_paths_did_not_change_waits() -> None:
    gh = Compare(["docs/a.md", "src/b/a.py", "src/a"])
    assert read(postponed(), gh) == ("POSTPONED", "waits on src/a/**")
    # the base is the newest stable tag before the comment, not a dev tag or the newest
    assert gh.calls == [["gh", "api", "repos/o/r/compare/v1.2.0...v1.3.0?per_page=100&page=1"]]


def test_s061_14_a_postpone_whose_path_changed_is_revisited_naming_it() -> None:
    gh = Compare(["docs/a.md", "src/a/b/c.py"])
    assert read(postponed(), gh) == ("REVISIT", "postponed before v1.3.0; src/a/b/c.py changed")


def test_s061_14_a_renamed_file_matches_by_its_old_name() -> None:
    def renamed(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        out = json.dumps({"files": [{"filename": "lib/c.py", "previous_filename": "src/a/c.py"}]})
        return subprocess.CompletedProcess(cmd, 0, out, "")

    revisits = tag_reads.revisits(tags(), no_graphql, renamed)
    stable = triage_rules.latest_stable(tags()["nodes"])
    assert triage_rules.classify_open(postponed(), "Triage:", "postponed", {}, stable, REPO, revisits=revisits) == (
        "REVISIT",
        "postponed before v1.3.0; src/a/c.py changed",
    )


def test_s061_14_a_re_decision_after_the_newest_tag_waits_without_a_compare() -> None:
    gh = Compare()
    assert read(postponed(at="2026-10-05T10:00:00Z"), gh) == ("POSTPONED", "waits on src/a/**")
    assert gh.calls == []


def test_s061_15_the_compare_is_read_once_per_base_tag() -> None:
    gh = Compare(["docs/a.md"])
    revisits = tag_reads.revisits(tags(), no_graphql, gh)
    stable = triage_rules.latest_stable(tags()["nodes"])
    for number, at in ((7, "2026-09-10T10:00:00Z"), (8, "2026-09-20T10:00:00Z")):
        item = postponed(at=at, number=number)
        state = triage_rules.classify_open(item, "Triage:", "postponed", {}, stable, REPO, revisits=revisits)
        assert state == ("POSTPONED", "waits on src/a/**")
    assert len(gh.calls) == 1


def test_s061_15_a_full_page_of_files_reads_the_next_page() -> None:
    gh = Compare([f"docs/{i}.md" for i in range(100)], ["src/a/x.py"])
    assert read(postponed(), gh) == ("REVISIT", "postponed before v1.3.0; src/a/x.py changed")
    assert [c[-1].rsplit("&", 1)[-1] for c in gh.calls] == ["page=1", "page=2"]
    assert all("per_page=100" in c[-1] for c in gh.calls)


def test_s061_15_a_compare_at_githubs_cap_of_300_files_reads_revisit() -> None:
    gh = Compare([f"docs/{i}.md" for i in range(300)])
    assert read(postponed(), gh) == ("REVISIT", "postponed before v1.3.0")
    assert len(gh.calls) == 1


def test_s061_15_no_stable_tag_before_the_comment_reads_revisit() -> None:
    gh = Compare()
    assert read(postponed(at="2026-07-01T10:00:00Z"), gh) == ("REVISIT", "postponed before v1.3.0")
    assert gh.calls == []


def test_s061_15_older_tags_are_paged_back_to_the_base() -> None:
    calls: list[str | int] = []

    def older(query: str, variables: dict[str, str | int]) -> dict[str, Any]:
        assert query == repo_reads.TAGS_PAGE
        calls.append(variables["cursor"])
        return {"data": {"repository": {"tags": tags(None, [("v1.0.0", "2026-06-01T10:00:00Z")])}}}

    connection = tags("t1", [("v1.3.0", "2026-10-01T10:00:00Z")])
    gh = Compare(["docs/a.md"])
    revisits = tag_reads.revisits(connection, older, gh)
    stable = triage_rules.latest_stable(connection["nodes"])
    item = postponed(at="2026-07-01T10:00:00Z")
    state = triage_rules.classify_open(item, "Triage:", "postponed", {}, stable, REPO, revisits=revisits)
    assert state == ("POSTPONED", "waits on src/a/**")
    assert calls == ["t1"]
    assert gh.calls[0][-1].startswith("repos/o/r/compare/v1.0.0...v1.3.0?")


def test_s061_15_a_compare_gh_refuses_exits_2(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(item_rules.RulesFailed) as exc:
        read(postponed(), Compare(code=1))
    assert "compare/v1.2.0...v1.3.0" in str(exc.value)


def test_s061_16_without_the_line_it_reads_as_before() -> None:
    gh = Compare()
    plain = verdicts.verdict("postponed", ", no goal it serves yet.")
    assert read(postponed(plain), gh) == ("REVISIT", "postponed before v1.3.0")
    assert read(postponed(plain, at="2026-10-05T10:00:00Z"), gh) == ("POSTPONED", "")
    assert gh.calls == []


@pytest.mark.parametrize(
    "line",
    [
        "Revisit on: `src/a/**`",
        "Revisit on: src/a/**",
        "Revisit on:",
        "```\nRevisit on: src/a\n```",
    ],
)
def test_s061_17_a_revisit_line_in_the_prose_counts_for_nothing(line: str) -> None:
    """Spec 160: the paths are the verdict marker's revisit key; a prose line, readable or not,
    reads as no paths at all"""
    body = verdicts.verdict("postponed", f".\n\n{line}")
    assert read(postponed(body), Compare()) == ("REVISIT", "postponed before v1.3.0")
    assert read(postponed(body, at="2026-10-05T10:00:00Z"), Compare()) == ("POSTPONED", "")


def test_s061_14_several_paths_are_listed_in_the_note() -> None:
    body = verdicts.postponed(".", "docs/product.md", "docs/product/**")
    gh = Compare(["src/a.py"])
    assert read(postponed(body), gh) == ("POSTPONED", "waits on docs/product.md, docs/product/**")


@pytest.mark.parametrize(
    ("path", "filename", "matches"),
    [
        ("src/**", "src/a/b.py", True),
        ("src/**", "src/a.py", True),
        ("src/*.py", "src/a.py", True),
        ("src/*.py", "src/a/b.py", False),
        ("src/?.py", "src/a.py", True),
        ("src/?.py", "src/ab.py", False),
        ("src/?", "src//", False),
        ("src/[ab].py", "src/a.py", False),
        ("src/[ab].py", "src/[ab].py", True),
        ("docs/product.md", "docs/product.md", True),
        ("docs/product.md", "docs/productxmd", False),
        ("docs/product.md", "docs/product.md.bak", False),
        ("**/gate.py", "src/shipmill/gate.py", True),
    ],
)
def test_s061_18_a_path_matches_by_its_own_glob_rules(path: str, filename: str, matches: bool) -> None:
    assert item_rules.glob_match(path, filename) is matches


def test_s061_14_the_script_reads_the_compare_for_a_postponed_issue(tmp_path: Path) -> None:
    page = {
        "open": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [postponed()]},
        "tags": tags(),
        "closed": {"nodes": []},
        "vetoable": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []},
    }
    page["open"]["nodes"][0]["labels"]["pageInfo"] = {"hasNextPage": False}
    page["open"]["nodes"][0]["timelineItems"]["pageInfo"] = {"hasNextPage": False, "endCursor": None}
    data = json.dumps({"data": {"repository": page}})
    compared: list[str] = []

    def answer(args: list[str]) -> str:
        """The stand-in gh: the page for a GraphQL read, else a compare, its endpoint recorded"""
        if args[0:2] == ["api", "graphql"]:
            return data
        compared.append(args[1])
        return json.dumps({"files": [{"filename": "src/a/x.py"}]})

    # a checkout without docs/product.md: spec 111's reads stay off; main in this process (#3141)
    proc = triage_run(tmp_path, gh_answering(answer), "o/r", "--json")
    assert proc.returncode == 1, proc.stderr
    assert [json.loads(line) for line in proc.stdout.splitlines()] == [
        {
            "number": 7,
            "state": "REVISIT",
            "title": "issue 7",
            "note": "postponed before v1.3.0; src/a/x.py changed",
            "tier": 6,  # spec 127: its state's row
            "place": 25,
            "holder": "agent",
            "step": "triage",
        }
    ]
    assert compared == ["repos/o/r/compare/v1.2.0...v1.3.0?per_page=100&page=1"]


def git(root: Path, *args: str) -> None:
    named = ("-c", "user.name=ana", "-c", "user.email=ana@example.com", "-c", "commit.gpgsign=false")
    subprocess.run(["git", "-C", str(root), *named, *args], check=True, capture_output=True)


def released(
    root: Path, origin: str = "https://github.com/o/r.git", moves: bool = False, touches: bool = False
) -> None:
    """The checkout at root with the stable tags v1.2.0 and v1.3.0, 301 files under docs/ changed between
    them, past GitHub's 300-file cap; ``touches`` changes src/a/x.py too, ``moves`` renames it out of src/a"""
    git(root, "remote", "set-url", "origin", origin)
    (root / "src" / "a").mkdir(parents=True)
    (root / "src" / "a" / "x.py").write_text("one = 1\ntwo = 2\nthree = 3\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    git(root, "tag", "v1.2.0")
    (root / "docs").mkdir()
    for number in range(301):
        (root / "docs" / f"{number}.md").write_text(f"{number}\n", encoding="utf-8")
    if touches:
        (root / "src" / "a" / "x.py").write_text("one = 2\n", encoding="utf-8")
    if moves:
        (root / "lib").mkdir()
        (root / "src" / "a" / "x.py").rename(root / "lib" / "x.py")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "next")
    git(root, "tag", "v1.3.0")


def triaged(root: Path) -> tuple[str, str, list[str]]:
    """The postponed issue's state and note as `state triage` reads them from the checkout at root, and the
    compares it asked GitHub for, each answered with a full 300 files, none under src/a"""
    page = {
        "open": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [postponed()]},
        "tags": tags(),
        "closed": {"nodes": []},
        "vetoable": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []},
    }
    page["open"]["nodes"][0]["labels"]["pageInfo"] = {"hasNextPage": False}
    page["open"]["nodes"][0]["timelineItems"]["pageInfo"] = {"hasNextPage": False, "endCursor": None}
    compared: list[str] = []

    def answer(args: list[str]) -> str:
        if args[0:2] == ["api", "graphql"]:
            return json.dumps({"data": {"repository": page}})
        compared.append(args[1])
        return json.dumps({"files": [{"filename": f"docs/{number}.md"} for number in range(300)]})

    proc = triage_run(root, gh_answering(answer), "o/r", "--json")
    assert proc.returncode in (0, 1), proc.stderr
    (row,) = [json.loads(line) for line in proc.stdout.splitlines()]
    return row["state"], row["note"], compared


def test_3167_past_300_files_the_checkouts_tags_say_the_paths_did_not_change(tmp_path: Path) -> None:
    released(tmp_path)
    assert triaged(tmp_path) == ("POSTPONED", "waits on src/a/**", [])


def test_3167_past_300_files_a_changed_path_is_still_named(tmp_path: Path) -> None:
    released(tmp_path, touches=True)
    assert triaged(tmp_path) == ("REVISIT", "postponed before v1.3.0; src/a/x.py changed", [])


def test_3167_a_file_renamed_out_of_a_path_matches_by_its_old_name(tmp_path: Path) -> None:
    released(tmp_path, moves=True)
    assert triaged(tmp_path) == ("REVISIT", "postponed before v1.3.0; src/a/x.py changed", [])


def test_3167_another_repos_checkout_leaves_the_answer_to_the_compare(tmp_path: Path) -> None:
    """A fork's or another repo's tags say nothing of o/r's: GitHub is asked, and its cap reads REVISIT"""
    released(tmp_path, origin="https://github.com/ana/r.git")
    state, note, compared = triaged(tmp_path)
    assert (state, note) == ("REVISIT", "postponed before v1.3.0")
    assert compared[0] == "repos/o/r/compare/v1.2.0...v1.3.0?per_page=100&page=1"


@pytest.mark.parametrize("missing", ["v1.2.0", "v1.3.0"])
def test_3167_a_tag_the_checkout_lacks_leaves_the_answer_to_the_compare(tmp_path: Path, missing: str) -> None:
    released(tmp_path)
    git(tmp_path, "tag", "-d", missing)
    state, note, compared = triaged(tmp_path)
    assert (state, note) == ("REVISIT", "postponed before v1.3.0")
    assert compared[0] == "repos/o/r/compare/v1.2.0...v1.3.0?per_page=100&page=1"


def test_3167_a_tag_whose_files_the_checkout_lacks_leaves_the_answer_to_the_compare(tmp_path: Path) -> None:
    """A clone without trees that can't reach origin has the tag's commit alone: the read goes on"""
    released(tmp_path)
    asked = ["git", "-C", str(tmp_path), "rev-parse", "v1.2.0^{tree}"]
    tree = subprocess.run(asked, check=True, capture_output=True, text=True).stdout.strip()
    (tmp_path / ".git" / "objects" / tree[:2] / tree[2:]).unlink()
    state, note, compared = triaged(tmp_path)
    assert (state, note) == ("REVISIT", "postponed before v1.3.0")
    assert compared[0] == "repos/o/r/compare/v1.2.0...v1.3.0?per_page=100&page=1"
