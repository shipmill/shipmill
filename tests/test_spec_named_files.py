"""Spec 122, point (d): the files an approved spec names are allowed to its build, end to end
through pr_gate.py with test_pr_gate.py's stand-in gh on PATH (S-122-7 to S-122-9). The spec an
issue builds is the `item builds=` pair opening shipmill's own body or the `read builds=` reading
of a person's, never a path its prose names (#3039)"""

from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.gate.spec_text import spec_paths
from shipmill.domain.items import item_marks
from shipmill.domain.marks import agent_marker

from . import gate_command as gate
from .test_allowed_files import answered, gated, held, outside, ready, verdict
from .test_pr_gate import SCRIPT, at, body_read, branched, checkout, headed, ready_line, thread

SPEC = "docs/specs/054-release-digest.md"
NAMING = """\
# S-054: Release digest

status: approved
serves: G-1

## Problem

Nobody reads `src/c.py`.

## Behaviour

A digest is posted by `src/b.py` with each release, read as `docs/` and `*.toml` say.

## Acceptance criteria

- S-054-1: a digest is posted with each release, through `src/cli.py`

## Issues

## Verification
"""


BUILDS = agent_marker.marked(f"{item_marks.pair(item_marks.HOME, builds=SPEC)}\n\nBuilds part of the digest.\n")
PROSE = f"Build of {SPEC}.\n"  # a person's words naming the spec, read as nothing (#3039)


def issue(body: str = BUILDS, **kw: Any) -> dict[str, Any]:
    """#12, the App's, whose body's item pair builds the spec, its verdict allowing src/a.py alone"""
    return {**thread(verdict("src/a.py"), **kw), "body": body}


def persons(*read: dict[str, Any], body: str = PROSE, **kw: Any) -> dict[str, Any]:
    """#12 opened by the maintainer, its body read by the App's readings comments read"""
    owner = issue(body, author={"login": "romamo", "__typename": "User"}, association="OWNER", **kw)
    owner["comments"]["nodes"].extend(read)
    return owner


# S-122-7


@pytest.mark.parametrize("named", ["src/b.py", "src/cli.py"])
def test_s122_7_a_path_the_approved_spec_names_is_allowed(tmp_path: Path, named: str) -> None:
    work = checkout(tmp_path, {SPEC: NAMING})
    ready(gated(tmp_path, ("src/a.py", named), {12: issue()}, work=work))


@pytest.mark.parametrize("status", ["approved", "built"])
def test_s122_7_a_path_named_only_in_another_section_still_asks(tmp_path: Path, status: str) -> None:
    work = checkout(tmp_path, {SPEC: NAMING.replace("status: approved", f"status: {status}")})
    assert held(gated(tmp_path, ("src/a.py", "src/c.py"), {12: issue()}, work=work)) == [outside("src/c.py")]


def test_s122_7_a_draft_spec_allows_nothing(tmp_path: Path) -> None:
    work = checkout(tmp_path, {SPEC: NAMING.replace("status: approved", "status: draft")})
    assert held(gated(tmp_path, ("src/a.py", "src/b.py"), {12: issue()}, work=work)) == [outside("src/b.py")]


def test_s122_7_an_issue_naming_no_spec_allows_nothing_more(tmp_path: Path) -> None:
    work = checkout(tmp_path, {SPEC: NAMING})
    proc = gated(tmp_path, ("src/a.py", "src/b.py"), {12: issue("No spec here.\n")}, work=work)
    assert held(proc) == [outside("src/b.py")]


def test_s122_7_a_glob_or_folder_in_a_code_span_allows_nothing(tmp_path: Path) -> None:
    """`docs/` and `*.toml` are no file a spec names: a span with a glob character, or a folder,
    would allow far more than the spec's build"""
    work = checkout(tmp_path, {SPEC: NAMING})
    assert spec_paths(NAMING) == ["src/b.py", "src/cli.py"]
    proc = gated(tmp_path, ("src/a.py", "docs/x.md", "pyproject.toml"), {12: issue()}, work=work)
    assert held(proc) == [outside("docs/x.md"), outside("pyproject.toml")]


@pytest.mark.parametrize(
    "named",
    [
        pytest.param(issue(author={"login": "mallory", "__typename": "User"}, association="NONE"), id="an outsider's"),
        pytest.param(issue(PROSE), id="the App's prose naming the spec"),
        pytest.param(persons(body_read()), id="a maintainer's prose read as building nothing"),
    ],
)
def test_s122_7_an_untrusted_issue_body_names_no_spec(tmp_path: Path, named: dict[str, Any]) -> None:
    """anyone may write an issue's body: an outsider's widens nothing, even with the App's pair
    pasted in it, and a spec path in prose, the App's or a trusted person's, builds nothing
    (D-106's reading of an allowance, #3039)"""
    work = checkout(tmp_path, {SPEC: NAMING})
    assert held(gated(tmp_path, ("src/a.py", "src/b.py"), {12: named}, work=work)) == [outside("src/b.py")]


def test_s122_7_a_maintainers_issue_body_read_as_building_the_spec(tmp_path: Path) -> None:
    """S-160-22: the App read the maintainer's body as `read builds=`"""
    work = checkout(tmp_path, {SPEC: NAMING})
    ready(gated(tmp_path, ("src/a.py", "src/b.py"), {12: persons(body_read(builds=SPEC))}, work=work))


def test_s122_7_a_body_edited_after_its_reading_builds_nothing(tmp_path: Path) -> None:
    """a reading binds the body at its edited time: an edit after it binds none, so the edit can't
    keep the old reading's allowance (S-160-12)"""
    work = checkout(tmp_path, {SPEC: NAMING})
    edited = {**persons(body_read(builds=SPEC)), "lastEditedAt": at(11)}
    proc = gated(tmp_path, ("src/a.py", "src/b.py"), {12: edited}, work=work)
    assert outside("src/b.py") in proc.stdout.splitlines()[1:], proc.stdout + proc.stderr


def test_s122_7_a_reading_of_a_path_that_is_no_spec_builds_nothing(tmp_path: Path) -> None:
    work = checkout(tmp_path, {SPEC: NAMING, "src/b.py": "b = 1\n"})
    owner = persons(body_read(builds="src/b.py"))
    assert held(gated(tmp_path, ("src/a.py", "src/b.py"), {12: owner}, work=work)) == [outside("src/b.py")]


# S-122-8


@pytest.mark.parametrize("path", ["tests/conftest.py", "tests/__init__.py", ".github/workflows/test_release.yml"])
def test_s122_8_a_fixture_or_workflow_is_no_test_file(tmp_path: Path, path: str) -> None:
    _, proc = built(tmp_path, {"src/a.py": "a = 1\n", path: "# proves: S-054-1\n"})
    assert proc.stdout.splitlines()[1:] == [outside(path)]


def built(tmp_path: Path, files: dict[str, str]) -> Any:
    """The gate on #7, the App's PR at a commit of files on a checkout whose main holds the spec"""
    work = checkout(tmp_path, {SPEC: NAMING})
    head = branched(tmp_path, work, files)
    data = headed(head, ((head, at(9)),), body="Fixes #12", files=tuple(files))
    return head, answered(tmp_path, data, thread(), issue(), work)


@pytest.mark.parametrize(
    "test",
    [
        pytest.param("def test_s054_1_a_digest_is_posted():\n    pass\n", id="a test named for the criterion"),
        pytest.param("# proves: S-054-1\ndef test_digest():\n    pass\n", id="a proves line"),
    ],
)
def test_s122_8_a_test_file_proving_a_criterion_of_the_spec_is_allowed(tmp_path: Path, test: str) -> None:
    head, proc = built(tmp_path, {"src/a.py": "a = 1\n", "tests/test_digest.py": test})
    assert (proc.returncode, proc.stdout) == (0, ready_line(head)), proc.stdout + proc.stderr


@pytest.mark.parametrize(
    "test",
    [
        pytest.param("def test_digest():\n    pass\n", id="no criterion"),
        pytest.param("def test_s054_2_more():\n    pass\n", id="a criterion the spec lacks"),
        pytest.param("def test_s099_1_other():\n    pass\n", id="another spec's criterion"),
    ],
)
def test_s122_8_a_test_file_naming_no_criterion_of_the_spec_still_asks(tmp_path: Path, test: str) -> None:
    _, proc = built(tmp_path, {"src/a.py": "a = 1\n", "tests/test_digest.py": test})
    assert proc.returncode == gate.NEEDS_DECISION, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == [outside("tests/test_digest.py")]


def test_s122_8_only_a_test_file_is_read_for_a_criterion(tmp_path: Path) -> None:
    _, proc = built(tmp_path, {"src/a.py": "a = 1\n", "src/d.py": "def test_s054_1_x():\n    pass\n"})
    assert proc.stdout.splitlines()[1:] == [outside("src/d.py")]


# S-122-9


def test_s122_9_the_implement_template_lists_the_specs_files() -> None:
    text = (SCRIPT.parents[2] / "github-issue-triage" / "references" / "comments.md").read_text(encoding="utf-8")
    assert (
        "A spec's build issue lists its spec file, `docs/specs/NNN-<slug>.md`, since the build issue that ends the "
        "spec fills in its Issues and Verification; on its `Files:` line it also lists the paths the spec names, and "
        "the file that defines the command-line entry point a criterion runs through"
    ) in text
