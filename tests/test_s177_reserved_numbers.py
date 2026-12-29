"""Spec 177, sections 1 to 3: a new decision, spec, direction item or review rule takes a number reserved on
GitHub as a ref, and CI refuses a number nobody reserved. origin is a bare repo on this machine, which git
lists and fetches, and `replay.Replay` is the GitHub a ref is created on"""

import json
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.reserved import ReservedId, Series
from shipmill.host.git import Git

from .test_direction_edit import REVIEW
from .test_product import WELL_FORMED
from .write_world import CONFIG, REPO, Answered, World, with_origin

IDS = "refs/shipmill/ids/"
LOG = "docs/decisions.md"
DIRECTION = "docs/product.md"
SPEC = "docs/specs/004-old.md"


def entry(number: int, *more: str) -> str:
    lines = ["Decided: 2026-10-03, in o/r#1", "Rule: r", "Why: w", "Applies to: x", "Enforced by: review", *more]
    return f"## D-{number}: Rule {number}\n\n" + "".join(f"- {line}\n" for line in lines)


FILES = {
    LOG: f"# Decisions\n\n{entry(1)}\n{entry(2)}",
    DIRECTION: WELL_FORMED,
    "REVIEW.md": REVIEW,
    SPEC: "# S-004: Old\n",
}
DECISION: tuple[str, ...] = (
    *("script", "decisions", "add", "--title", "New", "--rule", "r", "--why", "w", "--applies", "src/a.py"),
    *("--enforced", "review", "--source", "romamo/demo#7"),
)
ADDS: Mapping[str, tuple[str, ...]] = {
    "D": DECISION,
    "S": ("script", "specs", "new", "dry-run"),
    "G": ("product", "add", "goals", "New"),
    "I": ("review", "add-rule", "New"),
}
"""Each of the four commands, by the series it takes a number of"""
NEXT = {"D": 3, "S": 5, "G": 4, "I": 4}
"""The number each takes in FILES"""


def world_at(tmp_path: Path, config: str = CONFIG) -> World:
    world = World.at(tmp_path, files=FILES, config=config)
    with_origin(world.root)
    return world


@pytest.fixture
def world(tmp_path: Path) -> World:
    return world_at(tmp_path)


def commit(root: Path, files: Mapping[str, str], message: str = "change") -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    Git(root).run("add", "-A")
    Git(root).run("commit", "-q", "-m", message)


def lands(world: World, files: Mapping[str, str]) -> None:
    """Another branch's files on origin's main, of which this checkout knows nothing yet"""
    git = Git(world.root)
    git.run("switch", "-q", "-c", "theirs")
    commit(world.root, files)
    git.run("push", "-q", "origin", "theirs:main")
    git.run("switch", "-q", "main")
    git.run("branch", "-q", "-D", "theirs")
    git.run("update-ref", "refs/remotes/origin/main", "main")


def reserved_on_origin(world: World, *ids: str) -> None:
    """Refs git lists there, and GitHub refuses to create again"""
    for id_ in ids:
        Git(world.root).run("push", "-q", "origin", f"main:{IDS}{id_}")
        world.replay.state["refs"][IDS + id_] = Git(world.root).sha("main")


def refs(world: World) -> list[str]:
    """The numbers this run reserved, in order"""
    return [write["body"]["ref"].removeprefix(IDS) for write in world.replay.writes]


def tree(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file() and ".git/" not in str(p)}


def refused_naming_the_option(done: Answered) -> None:
    assert done.code == 2, done.out
    assert "--unreserved" in str(done.json["refusals"][0]["fix"])


# -- S-177-1, S-177-12: a number is reserved before its file is written ------------------------------------


@pytest.mark.parametrize("prefix", ADDS)
def test_s177_1_each_command_reserves_its_number_before_it_writes_its_file(world: World, prefix: str) -> None:
    before = tree(world.root)
    seen: list[bool] = []
    answer = world.replay.answer

    class Watched(type(world.replay)):  # type: ignore[misc]
        def answer(self, args: Any, stdin: str | None = None) -> tuple[int, str, str]:
            seen.append(tree(world.root) == before)
            return answer(args, stdin)

    world.replay = Watched(world.replay.state)
    done = world.run(*ADDS[prefix])
    assert (done.code, done.json["reserved"]) == (0, True), done.out
    assert refs(world) == [f"{prefix}-{NEXT[prefix]}"]
    assert seen and all(seen)
    assert tree(world.root) != before
    # the ref points at the default branch's commit, so no commit is made for it
    assert world.replay.writes[0]["body"]["sha"] == Git(world.root).sha("origin/main")


@pytest.mark.parametrize("prefix", ADDS)
def test_s177_1_the_number_is_above_every_ref_reserved(world: World, prefix: str) -> None:
    reserved_on_origin(world, f"{prefix}-{NEXT[prefix] + 5}", f"{prefix}-{NEXT[prefix]}")
    assert world.run(*ADDS[prefix]).json["reserved"] is True
    assert refs(world) == [f"{prefix}-{NEXT[prefix] + 6}"]


@pytest.mark.parametrize(
    ("prefix", "files"),
    [
        ("D", {LOG: f"{FILES[LOG]}\n{entry(3)}\n{entry(4)}"}),
        ("S", {"docs/specs/005-theirs.md": "# S-005: Theirs\n", "docs/specs/006-more.md": "# S-006: More\n"}),
        ("G", {DIRECTION: WELL_FORMED.replace("- G-3: Buyers", "- G-5: A new one\n- G-3: Buyers")}),
        ("I", {"lib/REVIEW.md": "## Important\n\n- I-5: Theirs\n"}),  # one series for every REVIEW.md
    ],
)
def test_s177_1_the_number_is_above_every_one_on_the_default_branch(
    world: World, prefix: str, files: dict[str, str]
) -> None:
    lands(world, files)
    assert world.run(*ADDS[prefix]).json["reserved"] is True
    assert refs(world) == [f"{prefix}-{NEXT[prefix] + 2}"]


def test_s177_1_a_number_of_the_working_tree_that_nobody_committed_counts(world: World) -> None:
    (world.root / "lib").mkdir()
    (world.root / "lib" / "REVIEW.md").write_text("## Important\n\n- I-8: Ours\n", encoding="utf-8")
    (world.root / "docs/specs/011-ours.md").write_text("# S-011: Ours\n", encoding="utf-8")
    assert world.run(*ADDS["I"]).code == world.run(*ADDS["S"]).code == 0
    assert refs(world) == ["I-9", "S-12"]


def test_s177_1_a_log_and_a_specs_folder_given_are_read_at_the_default_branch_too(world: World) -> None:
    lands(world, {"adr/log.md": f"# Log\n\n{entry(7)}", "adr/specs/021-theirs.md": "# S-021: Theirs\n"})
    assert world.run(*DECISION, "--file", "adr/log.md").json["decision"] == "D-8"
    assert world.run(*ADDS["S"], "--dir", "adr/specs").json["path"] == "adr/specs/022-dry-run.md"


def test_s177_12_a_single_file_log_gets_the_entry_with_its_reserved_number(world: World) -> None:
    reserved_on_origin(world, "D-3")
    done = world.run(*DECISION, "--supersedes", "D-1")
    assert (done.json["decision"], done.json["reserved"]) == ("D-4", True)
    text = (world.root / LOG).read_text(encoding="utf-8")
    assert text.startswith(f"# Decisions\n\n{entry(1, 'Superseded by: D-4')}\n{entry(2)}\n## D-4: New\n")
    assert world.run("script", "decisions", "check").code == 0
    assert not (world.root / "docs/decisions").exists()


def test_s177_1_a_log_or_folder_given_counts_beside_the_standard_ones(world: World) -> None:
    """One series for the repo, so a second log doesn't start at D-1 again"""
    assert world.run(*DECISION, "--file", "adr/log.md").json["decision"] == "D-3"
    assert world.run(*ADDS["S"], "--dir", "adr/specs").json["path"] == "adr/specs/005-dry-run.md"
    (world.root / "sub").mkdir()
    assert world.run("script", "specs", "new", "deeper", "--repo", str(world.root / "sub")).code == 0
    assert refs(world) == ["D-3", "S-5", "S-6"]


def test_s177_1_a_link_is_followed_in_the_working_tree_and_at_the_default_branch(world: World) -> None:
    git = Git(world.root)
    for name, target in {LOG: "../adr/log.md", "docs/specs": "../rfcs", "REVIEW.md": "docs/rubric.md"}.items():
        git.run("rm", "-rq", name)
        (world.root / name).parent.mkdir(exist_ok=True)
        (world.root / name).symlink_to(target)
    held = {
        "adr/log.md": f"# Log\n\n{entry(7)}",
        "rfcs/021-old.md": "# S-021: Old\n",
        "docs/rubric.md": REVIEW.replace("I-3", "I-9"),
    }
    commit(world.root, held)
    git.run("push", "-q", "origin", "main")
    assert world.run("script", "ids", "reserve", "D-7", "S-21", "I-9").json["taken"] == ["D-7", "S-21", "I-9"]
    assert world.run(*ADDS["D"]).json["decision"] == "D-8"
    assert world.run(*ADDS["S"]).json["path"] == "docs/specs/022-dry-run.md"
    assert check(world).json["unreserved"] == ["D-8", "S-22"]


def test_s177_1_a_file_name_that_is_no_utf_8_stops_nothing(world: World) -> None:
    git = Git(world.root)
    blob = git.run("hash-object", "-w", "REVIEW.md").strip()
    listed = f"100644 {blob}\t".encode() + b"caf\xe9.txt\0"  # by git's index, since macOS refuses the name
    subprocess.run(["git", "-C", str(world.root), "update-index", "-z", "--index-info"], input=listed, check=True)
    git.run("commit", "-q", "-m", "a name")
    git.run("push", "-q", "origin", "main")
    assert [world.run(*ADDS[prefix]).code for prefix in ADDS] == [0, 0, 0, 0]
    assert check(world).code == 1


# -- S-177-2: two callers, two numbers ---------------------------------------------------------------------


@pytest.mark.parametrize("prefix", ADDS)
def test_s177_2_two_callers_that_read_the_same_refs_take_two_numbers(tmp_path: Path, prefix: str) -> None:
    one = world_at(tmp_path / "one")
    two = world_at(tmp_path / "two")
    two.replay = one.replay  # one GitHub; git lists no ref to either, as when both read before either wrote
    assert one.run(*ADDS[prefix]).code == two.run(*ADDS[prefix]).code == 0
    assert refs(one) == [f"{prefix}-{NEXT[prefix]}", f"{prefix}-{NEXT[prefix] + 1}"]


# -- S-177-3, S-177-4: a refusal uses no number up, and a failed create writes no file ---------------------


@pytest.mark.parametrize(
    ("argv", "files"),
    [
        pytest.param(DECISION[:-2], {}, id="a missing option"),
        pytest.param((*DECISION, "--supersedes", "D-9"), {}, id="a superseded id that names no entry"),
        pytest.param((*DECISION, "--date", "yesterday"), {}, id="a date that doesn't read"),
        pytest.param(DECISION, {LOG: f"{FILES[LOG]}\n{entry(2)}"}, id="a log that fails its check"),
        pytest.param(("script", "specs", "new", "Bad_Slug"), {}, id="a bad slug"),
        pytest.param(("script", "specs", "new", "old"), {}, id="a slug that is used"),
        pytest.param(("script", "specs", "new", "a" * 260), {}, id="a slug too long for a file name"),
        pytest.param((*ADDS["S"], "--dir", LOG), {}, id="a specs folder that is a file"),
        pytest.param((*DECISION, "--file", "docs/specs"), {}, id="a log that is a folder"),
        pytest.param((*DECISION, "--file", f"{LOG}/x.md"), {}, id="a log under a file"),
        pytest.param(ADDS["S"], {"docs/specs/TEMPLATE.md": "# <title>\n"}, id="a template without its placeholder"),
        pytest.param(("product", "add", "goals", " padded"), {}, id="a text with whitespace around it"),
        pytest.param(("product", "add", "goals", "Held: x"), {}, id="a text that would fail product check"),
        pytest.param(ADDS["G"], {DIRECTION: "# Widgets\n"}, id="a direction that fails its check"),
        pytest.param(ADDS["I"], {"REVIEW.md": "## Important\n\nprose\n"}, id="a review file that fails its check"),
    ],
)
def test_s177_3_a_refusal_that_needs_no_number_reserves_none(
    world: World, argv: tuple[str, ...], files: dict[str, str]
) -> None:
    if files:
        commit(world.root, files)
    before = tree(world.root)
    assert world.run(*argv).code == 2
    assert (refs(world), tree(world.root)) == ([], before)
    assert world.replay.state["calls"] == []


def _dangling(name: str) -> Callable[[Path], None]:
    def link(root: Path) -> None:
        Git(root).run("rm", "-rq", name)
        (root / name).parent.mkdir(exist_ok=True)
        (root / name).symlink_to("nowhere/at/all")

    return link


@pytest.mark.parametrize(
    ("prefix", "unwritable"),
    [
        pytest.param("S", _dangling("docs/specs"), id="a specs folder that is a link to nothing"),
        pytest.param("D", _dangling(LOG), id="a log that is a link into a missing folder"),
        pytest.param("G", lambda root: (root / "docs").chmod(0o555), id="a read-only folder of the direction"),
        pytest.param("I", lambda root: root.chmod(0o555), id="a read-only folder of the review file"),
    ],
)
def test_s177_3_a_file_that_cannot_be_written_reserves_none(
    world: World, prefix: str, unwritable: Callable[[Path], None]
) -> None:
    unwritable(world.root)
    try:
        done = world.run(*ADDS[prefix])
    finally:
        for folder in (world.root, world.root / "docs"):
            folder.chmod(0o755)
    assert (done.code, refs(world)) == (2, []), done.out
    assert "can't be written" in done.json["refusals"][0]["message"]


@pytest.mark.parametrize("prefix", ADDS)
@pytest.mark.parametrize(
    "stderr",
    [
        "gh: Resource not accessible by integration (HTTP 403)",
        "gh: Object does not exist (HTTP 422)",  # a 422 too, and not of a ref that is there
        "gh: Server Error (HTTP 502)",
    ],
)
def test_s177_4_any_other_failure_of_the_create_stops_with_no_file(world: World, prefix: str, stderr: str) -> None:
    before = tree(world.root)
    world.fail(0, stderr, landed="502" in stderr)
    done = world.run(*ADDS[prefix])
    refused_naming_the_option(done)
    assert tree(world.root) == before
    assert [call for call in world.replay.state["calls"] if "matching-refs" in str(call)] == []  # never read back
    if "502" in stderr:  # it was created all the same: a gap, and a rerun takes the next number
        assert world.run(*ADDS[prefix]).code == 0
        assert refs(world)[-1] == f"{prefix}-{NEXT[prefix] + 1}"


# -- S-177-5: a retired id is never given again ------------------------------------------------------------


@pytest.mark.parametrize("where", ["the current branch", "the default branch"])
def test_s177_5_an_id_retired_on_either_branch_is_skipped(world: World, where: str) -> None:
    held = {
        DIRECTION: WELL_FORMED.replace("- G-3: Buyers", "- G-6: Gone\n- G-3: Buyers"),
        "lib/REVIEW.md": "## Important\n\n- I-7: Gone\n",
    }
    gone = {DIRECTION: WELL_FORMED, "lib/REVIEW.md": "## Important\n\n"}
    if where == "the current branch":
        commit(world.root, held)
        commit(world.root, gone)
    else:
        lands(world, held)
        Git(world.root).run("fetch", "-q", "origin", "main:late")
        Git(world.root).run("switch", "-q", "late")
        commit(world.root, gone)
        Git(world.root).run("push", "-q", "origin", "late:main")
        Git(world.root).run("switch", "-q", "main")
        Git(world.root).run("branch", "-q", "-D", "late")
    assert world.run(*ADDS["G"]).code == world.run(*ADDS["I"]).code == 0
    assert refs(world) == ["G-7", "I-8"]


# -- S-177-6: when no ref can be created -------------------------------------------------------------------


def _no_origin(world: World) -> None:
    Git(world.root).run("remote", "set-url", "origin", "https://example.com/a/b.git")


def _no_network(world: World) -> None:
    (world.root.parent / "github.com" / f"{REPO}.git").rename(world.root.parent / "elsewhere")


def _identity(choice: str) -> Callable[[World], None]:
    def write(world: World) -> None:
        text = CONFIG.replace('identity = "host"\n', choice)
        assert text != CONFIG or not choice
        commit(world.root, {".github/shipmill.toml": text})
        Git(world.root).run("push", "-q", "origin", "main")

    return write


UNREACHED = {
    "no GitHub origin": _no_origin,
    "no network": _no_network,
    "no identity chosen": _identity(""),
    "an owner who chose none": _identity('identity = "none"\n'),
    "no App key on the host": _identity("app_id = 12345\n"),
}


@pytest.mark.parametrize("why", UNREACHED)
@pytest.mark.parametrize("prefix", ADDS)
def test_s177_6_without_a_way_to_reserve_a_command_stops_and_unreserved_counts(
    world: World, prefix: str, why: str
) -> None:
    UNREACHED[why](world)
    before = tree(world.root)
    refused_naming_the_option(world.run(*ADDS[prefix]))
    assert (refs(world), tree(world.root)) == ([], before)
    done = world.run(*ADDS[prefix], "--unreserved")
    assert (done.code, done.json["reserved"]) == (0, False), done.out
    assert f"{prefix}-{NEXT[prefix]}" in json.dumps(done.json).replace("005-dry-run", "S-5")
    assert world.replay.state["calls"] == []


# -- S-177-7: numbers already written ----------------------------------------------------------------------


def test_s177_7_reserve_creates_the_ref_of_each_id(world: World) -> None:
    done = world.run("script", "ids", "reserve", "D-250", "S-007", "G-27", "D-250")
    assert (done.code, done.json["reserved"], done.json["taken"]) == (0, ["D-250", "S-7", "G-27"], [])
    assert refs(world) == ["D-250", "S-7", "G-27"]


def test_s177_7_an_id_with_a_ref_or_on_the_default_branch_is_taken(world: World) -> None:
    reserved_on_origin(world, "D-9")
    commit(world.root, {SPEC.replace("004-old", "008-ours"): "# S-008: Ours\n"})  # this branch's own is no hindrance
    done = world.run("script", "ids", "reserve", "D-9", "S-4", "I-3", "S-8", "--text")
    assert done.code == 1
    assert done.out.splitlines() == [
        "S-8: reserved",
        *(f"{id_}: taken, so renumber it" for id_ in ("D-9", "S-4", "I-3")),
    ]
    assert refs(world) == ["S-8"]


def test_s177_7_a_failure_names_what_was_reserved_before_it(world: World) -> None:
    world.fail(1, "gh: Server Error (HTTP 502)")
    done = world.run("script", "ids", "reserve", "D-10", "D-11")
    assert done.code == 2 and done.json["refusals"][0]["message"].endswith("reserved before it: D-10")


def test_s177_7_a_create_that_may_have_landed_says_a_taken_id_may_be_ones_own(world: World) -> None:
    world.fail(0, "gh: Server Error (HTTP 502)", landed=True)
    fix = world.run("script", "ids", "reserve", "D-50").json["refusals"][0]["fix"]
    assert "run it again for D-50" in fix and "this run may be what reserved it" in fix


@pytest.mark.parametrize("text", ["D-0", "D-01", "D250", "X-3", "d-3", "D-", "S-000", "G-1 ", f"D-{10**18}", "D-٣"])
def test_s177_7_a_text_that_is_no_id_is_refused_before_any_call(world: World, text: str) -> None:
    assert world.run("script", "ids", "reserve", "D-5", text).code == 2
    assert world.replay.state["calls"] == []


# -- S-177-8: the check -------------------------------------------------------------------------------------


NEW = {
    LOG: f"{FILES[LOG]}\n{entry(5)}",
    DIRECTION: WELL_FORMED.replace("- G-3: Buyers", "- G-9: New\n- G-3: Buyers"),
    "docs/specs/012-new.md": "# S-012: New\n",
    "lib/REVIEW.md": "## Important\n\n- I-1: Another file's\n",
}


def check(world: World, *more: str) -> Answered:
    return world.run("script", "ids", "check", *more)


def test_s177_8_check_names_each_new_number_without_a_ref_and_the_command(world: World) -> None:
    Git(world.root).run("switch", "-q", "-c", "topic")
    commit(world.root, NEW)
    reserved_on_origin(world, "S-12")
    done = check(world)
    assert (done.code, done.json["new"]) == (1, ["D-5", "G-9", "I-1", "S-12"])
    assert done.json["unreserved"] == ["D-5", "G-9", "I-1"]
    assert done.json["fix"].endswith("script ids reserve D-5 G-9 I-1")
    said = check(world, "--text").out
    assert "D-5: nobody reserved it\n" in said and "script ids reserve D-5 G-9 I-1`" in said
    reserved_on_origin(world, "D-5", "G-9", "I-1")
    assert check(world).code == 0
    assert world.replay.state["calls"] == []  # git reads the refs, so CI needs no token


def test_s177_8_a_number_not_committed_yet_is_new_too(world: World) -> None:
    (world.root / "docs/specs/012-new.md").write_text("# S-012: New\n", encoding="utf-8")
    assert check(world).json["unreserved"] == ["S-12"]


def test_s177_8_the_refs_are_not_read_without_a_new_number(world: World) -> None:
    Git(world.root).run("switch", "-q", "-c", "topic")
    commit(world.root, {SPEC: "# S-004: Reworded\n", "src/a.py": "x = 1\n"})
    _no_network(world)
    assert (check(world).code, check(world).json["new"]) == (0, [])
    commit(world.root, NEW)
    assert check(world).code == 2  # now it has to read them


def test_s177_8_the_base_is_the_merge_base_and_can_be_named(world: World) -> None:
    git = Git(world.root)
    git.run("switch", "-q", "-c", "topic")
    commit(world.root, {"docs/specs/012-new.md": "# S-012: New\n"})
    git.run("switch", "-q", "main")
    commit(world.root, {SPEC: "", "docs/specs/020-later.md": "# S-020: Later\n"})
    git.run("rm", "-q", SPEC)
    git.run("commit", "-q", "-m", "gone")
    git.run("update-ref", "refs/remotes/origin/main", "HEAD")
    git.run("switch", "-q", "topic")
    assert check(world).json["new"] == ["S-12"]  # neither main's own, nor one main dropped since
    assert check(world, "--base", "topic").json["new"] == []
    assert check(world, "--base", "nowhere").code == 2


def test_s177_8_a_number_that_was_there_before_is_never_asked_about(world: World) -> None:
    """Section 3: a file that moved, an item a revert brings back, and an entry main has by now"""
    git = Git(world.root)
    held = WELL_FORMED.replace("- G-3: Buyers", "- G-6: Back\n- G-3: Buyers")
    commit(world.root, {"lib/REVIEW.md": "## Important\n\n- I-7: Old\n", DIRECTION: held})
    commit(world.root, {DIRECTION: WELL_FORMED})
    git.run("push", "-q", "origin", "main")
    git.run("switch", "-q", "-c", "topic")
    (world.root / "pkg").mkdir()
    git.run("mv", "lib/REVIEW.md", "pkg/REVIEW.md")
    commit(world.root, {DIRECTION: held, LOG: NEW[LOG]})
    assert check(world).json["new"] == ["D-5"]
    git.run("switch", "-q", "main")
    lands(world, {LOG: NEW[LOG]})
    git.run("fetch", "-q", "origin")
    git.run("switch", "-q", "topic")
    assert check(world).json["new"] == []


def test_s177_8_another_item_that_took_the_number_on_the_base_since_is_named(world: World) -> None:
    """The two collide, so the base having the number by now is no answer"""
    git = Git(world.root)
    lands(world, {"docs/specs/005-theirs.md": "# S-005: Theirs\n", LOG: f"{FILES[LOG]}\n{entry(3)}"})
    git.run("fetch", "-q", "origin")
    git.run("switch", "-q", "-c", "topic", "main")
    mine = entry(3).replace("Rule 3", "Mine")
    commit(world.root, {"docs/specs/005-mine.md": "# S-005: Mine\n", LOG: f"{FILES[LOG]}\n{mine}"})
    assert check(world).json["unreserved"] == ["D-3", "S-5"]


def test_s177_8_a_backport_and_a_spec_brought_back_are_not_asked_about(world: World) -> None:
    git = Git(world.root)
    git.run("push", "-q", "origin", "main:rel")
    spec = {"docs/specs/005-theirs.md": "# S-005: Theirs\n", LOG: f"{FILES[LOG]}\n{entry(3)}"}
    lands(world, spec)
    git.run("fetch", "-q", "origin")
    git.run("switch", "-q", "-c", "hotfix", "origin/rel")
    commit(world.root, spec)
    assert check(world, "--base", "origin/rel").json["new"] == []
    git.run("switch", "-q", "main")
    git.run("rm", "-q", SPEC)
    git.run("commit", "-q", "-m", "gone")
    git.run("push", "-q", "--force", "origin", "main")
    commit(world.root, {SPEC: FILES[SPEC]})
    assert check(world).json["new"] == []


def test_s177_8_links_ask_about_nothing_that_was_there(world: World) -> None:
    """A REVIEW.md linked to another holds that one's rules, and a folder outside the checkout holds none"""
    git = Git(world.root)
    outside = world.root.parent / "outside"
    outside.mkdir()
    (outside / "031-x.md").write_text("# S-031: X\n", encoding="utf-8")
    git.run("rm", "-rq", "docs/specs")
    (world.root / "docs/specs").symlink_to(outside)
    (world.root / "lib").mkdir()
    (world.root / "lib/REVIEW.md").symlink_to("../REVIEW.md")
    (world.root / "lib/loop").symlink_to("loop/loop")
    git.run("add", "-A")
    assert check(world).json["new"] == []
    git.run("commit", "-q", "-m", "links")
    git.run("push", "-q", "origin", "main")
    assert check(world).json["new"] == []


def test_s177_8_a_base_that_is_missing_names_the_way_on(world: World) -> None:
    Git(world.root).run("update-ref", "-d", "refs/remotes/origin/main")
    done = check(world)
    assert done.code == 2
    fix = done.json["refusals"][0]["fix"]
    assert "--base" in fix and "fetch-depth: 0" in fix


# -- S-177-9: CI -------------------------------------------------------------------------------------------


def test_s177_9_ci_checks_the_ids_and_the_decisions_log_on_a_pull_request() -> None:
    text = (Path(__file__).parents[1] / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "\n  pull_request:" in text.partition("\njobs:")[0]
    beside = [step for step in text.split("\n      - ") if "script specs check" in step]
    assert len(beside) == 1 and "\n        if:" not in beside[0]
    lines = [line.strip() for line in beside[0].splitlines()]
    assert "uv run shipmill script ids check" in lines and "uv run shipmill script decisions check" in lines


# -- S-177-10: gaps and order ------------------------------------------------------------------------------


@pytest.mark.parametrize(("numbers", "problem"), [((1, 5, 3), None), ((1, 2, 1), "the id is there twice, first on")])
def test_s177_10_check_takes_a_gap_and_any_order_and_refuses_an_id_twice(
    world: World, numbers: tuple[int, ...], problem: str | None
) -> None:
    (world.root / LOG).write_text("# Decisions\n\n" + "\n".join(map(entry, numbers)), encoding="utf-8")
    done = world.run("script", "decisions", "check")
    assert done.code == (0 if problem is None else 1)
    assert (problem or "") in str(done.json["problems"])


def test_s177_10_an_entry_is_superseded_in_a_log_with_gaps(world: World) -> None:
    (world.root / LOG).write_text(f"# Decisions\n\n{entry(5)}\n{entry(3)}", encoding="utf-8")
    assert world.run(*DECISION, "--supersedes", "D-5", "--unreserved").json["decision"] == "D-6"
    text = (world.root / LOG).read_text(encoding="utf-8")
    assert text.startswith(f"# Decisions\n\n{entry(5, 'Superseded by: D-6')}\n{entry(3)}\n## D-6")


# -- The id itself -----------------------------------------------------------------------------------------


def test_s177_1_an_id_is_its_refs_name() -> None:
    assert ReservedId.parse("S-0178").ref == "refs/shipmill/ids/S-178"
    assert ReservedId.of_ref("refs/shipmill/ids/D-250") == ReservedId(Series.DECISION, 250)
    assert ReservedId.of_ref("refs/shipmill/ids/S-007") is ReservedId.of_ref("refs/shipmill/claims/7") is None
    with pytest.raises(ShipmillError, match="runs from 1"):
        ReservedId(Series.GOAL, 0)
