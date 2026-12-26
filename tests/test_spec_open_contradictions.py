"""Spec 099, #1699: `shipmill spec open` runs `specs.py contradictions` on the spec against origin's
default branch before its first write, and stops on a finding with nothing written"""

from pathlib import Path, PurePosixPath

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.host.spec_tree import SpecTree

from .test_spec_open import EVERY, LOG, SPEC, git, on_origin, opened, pushed, refused, spec_text, write
from .test_specs import DECISIONS
from .write_world import World

ORIGINAL = "Adds the `--dry-run` flag."
CARRIED = "Writes `src/tool/state.json` and the `--dry-run` flag, as D-9 says."


@pytest.fixture
def world(tmp_path: Path) -> World:
    return on_origin(tmp_path)


def line_of(world: World, text: str) -> int:
    lines = (world.root / SPEC).read_text(encoding="utf-8").splitlines()
    return next(n for n, line in enumerate(lines, 1) if text in line)


def findings(world: World) -> list[str]:
    """What the refusal lists, under its first line"""
    [refusal] = refused(world)
    rest: list[str]
    first, *rest = refusal["message"].splitlines()
    assert (refusal["code"], refusal["rule"]) == ("SPEC_UNREADY", "S-099-9")
    assert first == f"{SPEC} names what origin/main or the decisions log lacks:"
    assert "`Adds:`" in refusal["fix"]
    return rest


def test_s099_9_a_finding_stops_spec_open_before_any_write(world: World) -> None:
    write(world, SPEC, spec_text().replace(ORIGINAL, "Writes `src/tool/gone.py`, as D-9 says."))
    at = line_of(world, "gone.py")
    assert findings(world) == [
        f"{SPEC}:{at}: missing decision: D-9: not in docs/decisions.md",
        f"{SPEC}:{at}: missing path: src/tool/gone.py: not in origin/main",
    ]


def test_s099_9_a_decision_the_with_file_adds_counts_and_the_spec_opens(world: World) -> None:
    write(world, SPEC, spec_text().replace(ORIGINAL, "Adds the `--dry-run` flag, as D-3 says."))
    decision = "\n## D-3: Dry runs\n\n- Decided: 2026-10-03, in o/r#3\n- Rule: r\n- Why: w\n- Applies to: x\n"
    write(world, LOG, DECISIONS + decision + "- Enforced by: review\n")
    assert opened(world, "--with", LOG).code == 0
    assert world.steps == EVERY and pushed(world)


def carried(world: World) -> None:
    """The spec, with CARRIED's two findings, merged on origin's main"""
    write(world, SPEC, spec_text().replace(ORIGINAL, CARRIED))
    git(world.root, "add", SPEC)
    git(world.root, "commit", "-q", "-m", "Spec 1")
    git(world.root, "push", "-q", "origin", "main")


def test_s099_15_an_amendment_whose_every_finding_the_default_branch_has_opens(world: World) -> None:
    carried(world)
    amended = spec_text().replace(ORIGINAL, f"Moved down.\n\n{CARRIED}").replace("writes nothing", "writes no file")
    write(world, SPEC, amended)
    assert opened(world).code == 0
    assert world.steps == EVERY and pushed(world)


def test_s099_15_a_finding_the_amendment_adds_is_refused_naming_only_it(world: World) -> None:
    carried(world)
    write(world, SPEC, spec_text().replace(ORIGINAL, f"Moved down.\n\n{CARRIED}\n\nAnd `src/tool/gone.py`."))
    at = line_of(world, "gone.py")
    assert findings(world) == [f"{SPEC}:{at}: missing path: src/tool/gone.py: not in origin/main"]


def test_contradictions_that_cant_run_raise_rather_than_read_as_none(world: World) -> None:
    tree = SpecTree(world.root)
    with pytest.raises(ShipmillError, match=r"no spec file docs/specs/002-gone\.md"):
        tree.contradictions("main", PurePosixPath("docs/specs/002-gone.md"))
    assert tree.contradictions("main", PurePosixPath(SPEC)) == ()


def test_code_that_is_no_text_raises_rather_than_read_as_none(world: World) -> None:
    (world.root / "pyproject.toml").write_bytes(b"# caf\xe9\n[project]\nname = 'tool'\n")  # not UTF-8
    git(world.root, "add", "pyproject.toml")
    git(world.root, "commit", "-q", "-m", "Latin-1")
    git(world.root, "push", "-q", "origin", "main")
    write(world, SPEC, spec_text().replace(ORIGINAL, "Runs `tool run`."))  # a command, looked up there
    with pytest.raises(ShipmillError, match="is not UTF-8 text"):
        SpecTree(world.root).contradictions("main", PurePosixPath(SPEC))
