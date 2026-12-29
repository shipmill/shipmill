"""Spec 169 slice 5 (S-169-15): `domain.RepoReads` is read live by `forge`, kept by `store` for the
max_age asked for, and `RuleReads` derives what the triage rules ask from it"""

import ast
import datetime as dt
import json
import subprocess
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest

from shipmill import domain
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import item_rules
from shipmill.domain.items.repo_reads import Answer
from shipmill.domain.items.source import AS_IS
from shipmill.forge.repo_reads import COMPARE_FILES_CAP, GitHubRepoReads
from shipmill.store.answers import ANSWER_AGE, KeptRepoReads
from shipmill.store.cache import Cache, NoReads

from . import questions
from .test_v2_imports import SRC

REPO = "acme/widget"
T0 = dt.datetime(2026, 12, 20, 9, 0, tzinfo=dt.UTC)
LIVE = dt.timedelta(0)
SECOND = dt.timedelta(seconds=1)
LOCAL = "/dev/disk3s5 on / (apfs, local, journaled)\n"
RECORD = {"goals": [{"id": "G-1", "state": None}, {"id": "G-2", "state": "dropped"}], "non_goals": [{"id": "N-1"}]}


def iso(at: dt.datetime) -> str:
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


def tag(name: str, days: int) -> dict[str, Any]:
    return {"name": name, "target": {"tagger": {"date": iso(T0 - dt.timedelta(days=days))}}}


def pull(number: int, days: int, comments: list[dict[str, Any]], more: bool = False) -> dict[str, Any]:
    at = iso(T0 - dt.timedelta(days=days))
    files = {"pageInfo": {"hasNextPage": more, "endCursor": "f1" if more else None}, "nodes": [{"path": "a.md"}]}
    return {"number": number, "mergedAt": at, "updatedAt": at, "files": files, "comments": {"nodes": comments}}


NEWEST = {"pageInfo": {"hasPreviousPage": True, "startCursor": "c1"}, "nodes": [tag("v1.2.0", 9), tag("v1.3.0", 2)]}
OLDER = {"pageInfo": {"hasPreviousPage": False, "startCursor": None}, "nodes": [tag("v1.0.0", 60), tag("nightly", 30)]}


class GitHub:
    """GitHub's answers by query, naming each read it is asked; `down`, every read fails"""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.down = False
        self.pulls = [pull(7, 1, []), pull(5, 13, [])]
        self.changed = [{"filename": "src/b.py", "previous_filename": "src/a.py"}]

    def run(self, query: str, variables: Mapping[str, str | int]) -> dict[str, Any]:
        assert (variables["owner"], variables["name"]) == ("acme", "widget")
        found: dict[str, Any]
        if "tags: refs" in query:
            older = "cursor" in variables
            name, found = ("tags before c1", {"tags": OLDER}) if older else ("tags", {"tags": NEWEST})
        elif "decided: pullRequests" in query:
            page = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": self.pulls}
            name, found = "decided", {"decided": page}
        elif "files(first: $size" in query:
            page = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [{"path": "b.md"}]}
            name, found = f"files of {variables['number']}", {"pullRequest": {"files": page}}
        else:
            nodes = [{"oid": "abc1234def", "committedDate": iso(T0 - dt.timedelta(days=3))}]
            target = {"file": {"nodes": nodes}, "folder": {"nodes": []}}
            name, found = "history", {"defaultBranchRef": {"target": target}}
        self.asked.append(name)
        if self.down:
            return {"errors": [{"type": "INTERNAL", "message": "down"}]}
        copied: dict[str, Any] = json.loads(json.dumps({"data": {"repository": found}}))
        return copied

    def execute(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        self.asked.append(cmd[2].split("?")[0].removeprefix(f"repos/{REPO}/"))
        if self.down:
            return subprocess.CompletedProcess(cmd, 1, "", "gh: down\n")
        return subprocess.CompletedProcess(cmd, 0, json.dumps({"files": self.changed}), "")

    def said(self, name: str, answer: str) -> str:
        self.asked.append(name)
        if self.down:
            raise ShipmillError("down")
        return answer

    def direction(self) -> Answer:
        self.asked.append("direction")
        return RECORD

    def live(self) -> GitHubRepoReads:
        return GitHubRepoReads(
            self.run,
            self.execute,
            self.direction,
            lambda: self.said("viewer", "amy"),
            lambda: self.said("app", "acme-app[bot]"),
        )


class Clock:
    def __init__(self) -> None:
        self.at = T0

    def __call__(self) -> dt.datetime:
        return self.at


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def cache(tmp_path: Path, clock: Clock) -> Iterator[Cache]:
    found = Cache(tmp_path / "shipmill", NoReads(), clock, listed_mounts=LOCAL)
    yield found
    found.close()


type Read = Callable[[domain.RepoReads, dt.timedelta], object]
KEPT: dict[str, Read] = {
    "tags": lambda reads, age: reads.tags(REPO, max_age=age),
    "older tags": lambda reads, age: reads.tags(REPO, "c1", max_age=age),
    "compare": lambda reads, age: reads.compare(REPO, "v1.2.0", "v1.3.0", max_age=age),
    "history": lambda reads, age: reads.direction_history(REPO, max_age=age),
    "decided": lambda reads, age: reads.decided(REPO, T0, max_age=age),
    "viewer": lambda reads, age: reads.viewer(max_age=age),
    "app": lambda reads, age: reads.app(max_age=age),
}
each_read = pytest.mark.parametrize("read", KEPT.values(), ids=KEPT)


def rules_over(reads: domain.RepoReads, max_age: dt.timedelta = LIVE, steered: bool = True) -> item_rules.RuleReads:
    class NoWork:
        def spec_status(self, repo: str, path: str) -> str | None:
            return None

        def plan_state(self, repo: str, number: int, maintainers: frozenset[str]) -> str | None:
            return None

    return item_rules.RuleReads(reads, NoWork(), lambda name: name.startswith("v"), steered, max_age)


def test_s169_15_one_protocol_has_the_name_and_both_readers_fit_it(cache: Cache) -> None:
    """S-169-15: `domain.RepoReads` is the one class of that name in the package"""
    named = [
        path.relative_to(SRC).as_posix()
        for path in SRC.rglob("*.py")
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.ClassDef) and node.name == "RepoReads"
    ]
    assert named == ["domain/items/repo_reads.py"]
    live: domain.RepoReads = GitHub().live()  # typed, so mypy checks each against the protocol
    kept: domain.RepoReads = KeptRepoReads(cache, live)
    assert kept.compare(REPO, "a", "b", max_age=LIVE) == ("src/b.py", "src/a.py")


@each_read
def test_s169_15_forge_reads_each_answer_live(read: Read) -> None:
    """S-169-15: with no store in front, each ask is a read of GitHub, whatever its max_age"""
    github = GitHub()
    live = github.live()
    assert read(live, AS_IS) == read(live, LIVE)
    assert len(github.asked) == 2


@each_read
def test_s169_15_store_keeps_an_answer_for_the_max_age_asked_for(cache: Cache, clock: Clock, read: Read) -> None:
    """S-169-15, D-196, D-211: a kept answer is the live one, served while it is young enough for the
    max_age asked; an older one is read again, AS_IS takes any age, and max_age 0 reads anew"""
    github = GitHub()
    fresh = read(GitHub().live(), LIVE)
    kept = KeptRepoReads(cache, github.live(), app_id=12)
    assert read(kept, ANSWER_AGE) == fresh and len(github.asked) == 1
    clock.at = T0 + ANSWER_AGE
    assert read(kept, ANSWER_AGE) == fresh and len(github.asked) == 1  # just young enough
    assert read(kept, dt.timedelta(minutes=10)) == fresh and len(github.asked) == 2  # too old for this one
    clock.at += ANSWER_AGE + SECOND
    assert read(kept, AS_IS) == fresh and len(github.asked) == 2  # any age
    assert read(kept, ANSWER_AGE) == fresh and len(github.asked) == 3  # older than its max_age: read again
    clock.at += SECOND
    assert read(kept, LIVE) == fresh and len(github.asked) == 4
    with pytest.raises(ValueError, match="D-196"):
        read(kept, ANSWER_AGE + SECOND)


@each_read
def test_s169_15_a_read_github_refuses_keeps_nothing(cache: Cache, read: Read) -> None:
    """S-169-15: a refused read raises as it came, and the next ask reads again"""
    github = GitHub()
    kept = KeptRepoReads(cache, github.live(), app_id=12)
    github.down = True
    with pytest.raises(ShipmillError):
        read(kept, AS_IS)
    github.down = False
    assert read(kept, AS_IS) == read(GitHub().live(), LIVE)
    assert len(github.asked) == 2


def test_s169_15_a_compare_past_githubs_cap_is_kept_as_none(cache: Cache) -> None:
    """S-169-15: "GitHub can't list every file" is an answer too, kept like the others"""
    github = GitHub()
    github.changed = [{"filename": f"f{n}"} for n in range(COMPARE_FILES_CAP)]
    kept = KeptRepoReads(cache, github.live())
    assert kept.compare(REPO, "a", "b", max_age=AS_IS) is None
    assert kept.compare(REPO, "a", "b", max_age=AS_IS) is None
    assert len(github.asked) == 1


def test_s169_15_each_apps_login_is_kept_apart(cache: Cache) -> None:
    """S-169-15: the App is named by its id in the key, and with none named its login isn't kept"""
    first, second = GitHub(), GitHub()
    for github, app_id in ((first, 1), (second, 2)):
        for _ in range(2):
            KeptRepoReads(cache, github.live(), app_id).app(max_age=AS_IS)
    assert (first.asked, second.asked) == (["app"], ["app"])
    unnamed = GitHub()
    for _ in range(2):
        KeptRepoReads(cache, unnamed.live()).app(max_age=AS_IS)
    assert unnamed.asked == ["app", "app"]


def test_s169_15_the_direction_is_read_from_the_checkout_each_time(cache: Cache) -> None:
    """S-169-15, D-196: the direction is never kept, so two worktrees over one cache read their own"""
    github = GitHub()
    kept = KeptRepoReads(cache, github.live())
    assert kept.direction(REPO, max_age=AS_IS) == kept.direction(REPO, max_age=AS_IS) == RECORD
    assert github.asked == ["direction", "direction"]
    other = KeptRepoReads(cache, GitHubRepoReads(direction=lambda: {"goals": [], "non_goals": []}))
    assert other.direction(REPO, max_age=AS_IS) == {"goals": [], "non_goals": []}


def test_s169_15_a_kept_answer_of_another_shape_is_refused(cache: Cache) -> None:
    """S-169-15: a kept row that isn't the answer its key names fails, and is never guessed at"""
    asked = json.dumps({"read": "compare", "repo": REPO, "base": "a", "head": "b"}, sort_keys=True)
    cache.keep_answer(asked, '{"files": 1}', T0)
    with pytest.raises(ValueError, match="another shape"):
        KeptRepoReads(cache, GitHub().live()).compare(REPO, "a", "b", max_age=AS_IS)


def answers_of(rules: item_rules.RuleReads) -> list[object]:
    revisits, ids = rules.revisits(REPO), rules.direction(REPO)
    assert revisits.direction is not None and ids is not None
    return [
        rules.stable(REPO),
        revisits.base(T0 - dt.timedelta(days=5)),
        revisits.base(T0 - dt.timedelta(days=20)),  # before the newest page's stable tags
        revisits.base(T0 - dt.timedelta(days=90)),
        revisits.changed("v1.2.0", "v1.3.0"),
        revisits.direction.newest(),
        [p["number"] for p in rules.decided(REPO, T0)],
        ids.ids(),
    ]


def test_s169_15_rule_reads_answer_alike_with_the_store_and_without_it(cache: Cache) -> None:
    """S-169-15: the rules' answers are the same live, on an empty store and on a warm one, which
    reads no GitHub; only the checkout's direction is read again"""
    live, stored = GitHub(), GitHub()
    expected = answers_of(rules_over(live.live()))
    assert expected[:4] == [(T0 - dt.timedelta(days=2), "v1.3.0"), "v1.2.0", "v1.0.0", None]
    assert expected[4:7] == [["src/b.py", "src/a.py"], (T0 - dt.timedelta(days=3), "abc1234def"), [7, 5]]
    assert answers_of(rules_over(KeptRepoReads(cache, stored.live()), AS_IS)) == expected
    assert stored.asked == live.asked  # a cold store asks what a live read asks
    stored.asked.clear()
    assert answers_of(rules_over(KeptRepoReads(cache, stored.live()), AS_IS)) == expected
    assert stored.asked == ["direction"]


def test_s169_15_rule_reads_ask_each_read_once_and_only_when_needed() -> None:
    """S-169-15: building the readers asks nothing, each answer is asked once a repo, and older tags
    only for a moment the newest page's stable tags don't reach"""
    github = GitHub()
    rules = rules_over(github.live())
    revisits = rules.revisits(REPO)
    rules.direction(REPO)
    assert github.asked == [] and revisits.tagged(["docs/product.md", "src/**"]) == ["src/**"]
    for _ in range(2):
        rules.stable(REPO)
        revisits.base(T0 - dt.timedelta(days=5))
    assert github.asked == ["tags"]
    answers_of(rules)
    answers_of(rules)
    once = ["tags", "tags before c1", "compare/v1.2.0...v1.3.0", "history", "decided", "direction"]
    assert github.asked == once


def test_s169_15_a_checkout_without_the_direction_reads_none() -> None:
    """S-169-15: a repo with no direction reads neither its ids nor its history"""
    rules = rules_over(GitHub().live(), steered=False)
    assert rules.direction(REPO) is None and rules.revisits(REPO).direction is None
    assert rules.revisits(REPO).tagged(["docs/product.md"]) == ["docs/product.md"]


def test_s169_15_a_kept_decided_pull_request_leaves_with_its_window(cache: Cache, clock: Clock) -> None:
    """S-169-15: an answer kept as it is holds a pull request whose last update has left the 14 days
    since; the rules drop it, as a live read does"""
    github = GitHub()
    kept = KeptRepoReads(cache, github.live())
    assert [p["number"] for p in rules_over(kept, AS_IS).decided(REPO, T0)] == [7, 5]
    clock.at = T0 + dt.timedelta(days=2)
    assert [p["number"] for p in rules_over(kept, AS_IS).decided(REPO, clock.at)] == [7]
    assert [p["number"] for p in rules_over(github.live()).decided(REPO, clock.at)] == [7]
    assert github.asked == ["decided", "decided"]


def test_s169_15_every_file_is_read_of_a_pull_request_that_opens_a_window() -> None:
    """S-169-15: the files past a page are read only of one with an accepted-spec decided comment"""
    opens = questions.decided("accepted-spec", T0 + dt.timedelta(days=2), "approve", to="amy")
    github = GitHub()
    github.pulls = [pull(8, 1, [{"body": opens}], more=True), pull(7, 1, [{"body": "a note"}], more=True)]
    found = github.live().decided(REPO, T0, max_age=LIVE)
    files = {p["number"]: p["files"]["nodes"] for p in found}  # type: ignore[index]
    assert files == {8: [{"path": "a.md"}, {"path": "b.md"}], 7: [{"path": "a.md"}]}
    assert github.asked == ["decided", "files of 8"]


def test_s169_15_a_refused_read_is_a_rules_refusal() -> None:
    """S-169-15: what GitHub refuses reaches the command line as a rule's refusal does (#3114)"""
    github = GitHub()
    github.down = True
    with pytest.raises(item_rules.RulesFailed, match="GraphQL errors"):
        rules_over(github.live()).stable(REPO)
    with pytest.raises(item_rules.RulesFailed, match=r"compare/a\.\.\.b\S* exited 1: gh: down"):
        rules_over(github.live()).revisits(REPO).changed("a", "b")


def test_3167_the_checkouts_answer_comes_first_and_is_never_kept(cache: Cache) -> None:
    """D-196: the files a checkout lists reach the rules with no read of GitHub and no kept answer; the
    compare is asked, and kept, once the checkout can't say"""
    github = GitHub()
    held: list[tuple[str, ...] | None] = [("src/one.py",), ("src/two.py",), None]
    said = iter(held)
    for files in (["src/one.py"], ["src/two.py"], ["src/b.py", "src/a.py"]):
        kept = KeptRepoReads(cache, github.live())
        revisits = item_rules.RepoRevisits(
            REPO, kept, lambda name: name.startswith("v"), True, AS_IS, lambda repo, base, head: next(said)
        )
        assert revisits.changed("v1.2.0", "v1.3.0") == revisits.changed("v1.2.0", "v1.3.0") == files
    assert len(github.asked) == 1
