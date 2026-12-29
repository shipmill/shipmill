"""Spec 176, slice 4: the workflows and the docs name the major tag `@v1`, and the changelog's `### Breaking`
entry says what an owner has to change"""

import json
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from shipmill import commands
from shipmill.commands import entry
from shipmill.domain.release.land_job import LOCAL_LAND
from shipmill.host import land_job
from shipmill.policy.upgrade_catalogue import removed_keys

from .workflow_yaml import Yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
SOURCE = "git+https://github.com/shipmill/shipmill"
OLD = re.compile(r"@v0(?![.\w])")
"""The old major tag, never an exact one such as `@v0.448.2`"""

STAYS = re.compile(r"`@v0`[^.]*\bstays? on the last 0\.x")
GONE: dict[str, tuple[str, ...]] = {
    "0.292.0": ("labels",),
    "0.337.0": ("link #1 --blocked-by #2 --migrate", "link #1 --blocked-by #2 --dry-run"),
    "0.343.0": (
        "queue",
        "status --item 1",
        "status --summary",
        "status --full",
        "items show 1 --compare",
        "state watch o/r --item 1",
        "state watch o/r --open-items",
        "state watch o/r --triage-out rows.json",
    ),
    "0.352.0": ("items show 1 -v",),
    "0.402.0": ("state intake o/r --tool shipmill", "state intake o/r --stale-report"),
    "0.410.0": ("progress 1 --text done --dry-run --product o/r",),
    "0.412.0": ("wait 1 --on #2 --linked", "script chains link o/r#1 --blocked-by o/r#2 --by-wait"),
    "0.413.0": ("evals check", "evals compare", "evals explain"),
    "0.440.0": ("launchd o/r --print --every 60",),
    "0.448.0": ("deprecations", "script gh-call"),
}
"""What 0.x dropped, by the first release without it, each as a call that names it: read from the parsers of
all 600 releases up to 0.448.3"""


def tool_default(text: str, name: str) -> object:
    found: object = Yaml(text, name).mapping()
    for key in ("on", "workflow_call", "inputs", "tool", "default"):
        assert isinstance(found, dict), (name, key)
        found = found[key]
    return found


# proves: S-176-9
@pytest.mark.parametrize("name", ["prepare.yml", "land.yml", "operate.yml", "downstream.yml"])
def test_s176_9_the_tool_default_names_the_new_major_tag(name: str) -> None:
    assert tool_default((WORKFLOWS / name).read_text(encoding="utf-8"), name) == f"{SOURCE}@v1"


# proves: S-176-9
def test_s176_9_a_local_land_job_written_now_names_it_too() -> None:
    assert tool_default(land_job.text(), LOCAL_LAND.name) == f"{SOURCE}@v1"


def pages() -> Iterator[Path]:
    """What a reader sets shipmill up from: `docs/` without the records of what was decided or happened
    (its folders and decisions.md), the README, the site and the skills"""
    yield ROOT / "README.md"
    yield from (page for page in (ROOT / "docs").glob("*.md") if page.name != "decisions.md")
    for folder in ("site", "skills"):
        yield from (page for page in (ROOT / folder).rglob("*") if page.suffix in {".md", ".html"})


def pins_old(text: str) -> list[str]:
    """The paragraphs that name `@v0` and don't say that it stays on 0.x"""
    paragraphs = [" ".join(part.split()) for part in re.split(r"\n\s*\n", text)]
    return [part for part in paragraphs if OLD.search(part) and not STAYS.search(part)]


# proves: S-176-9
def test_s176_9_no_page_tells_a_reader_to_pin_the_old_major_tag() -> None:
    read = {str(page.relative_to(ROOT)): page.read_text(encoding="utf-8") for page in pages()}
    assert {"README.md", "docs/release-lanes.md", "docs/install.md", "skills/shipmill-setup/SKILL.md"} <= set(read)
    assert {name: found for name, text in read.items() if (found := pins_old(text))} == {}
    assert "prepare.yml@v1" in read["docs/release-lanes.md"]


def breaking() -> str:
    """The `### Breaking` entries that name the move, one string: a fragment until the release writes it into
    its section of CHANGELOG.md and deletes it, that section after"""
    files = [ROOT / "CHANGELOG.md", *(p for p in (ROOT / "changelog.d").glob("*.md") if p.name != "README.md")]
    blocks = [
        " ".join(block.split())
        for file in files
        for block in re.findall(r"^### Breaking\n(.*?)(?=^##|\Z)", file.read_text(encoding="utf-8"), re.M | re.S)
    ]
    [found] = [block for block in blocks if "`@v1`" in block]
    return found


# proves: S-176-10
def test_s176_10_the_breaking_entry_names_the_move_and_the_local_land_job() -> None:
    said = breaking()
    assert "changes `@v0` to `@v1`" in said and "`@v0` stays on the last 0.x release" in said
    assert f"`{LOCAL_LAND.as_posix()}`" in said and "workflows-major" in said


# proves: S-176-10
def test_s176_10_the_breaking_entry_names_every_removed_config_key() -> None:
    said = breaking()
    names = {f"`{table} {key}`" if table else f"`[{key}]`" for table, key in removed_keys()}
    assert len(names) == 9
    assert {name for name in names if name not in said} == set()


def dropped() -> dict[str, str]:
    """The entry's list of removed commands and options: each release with what it says of it"""
    parts = re.split(r" - (0\.\d+\.\d+): ", breaking())
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def option_of(call: str) -> str | None:
    """The dropped option a call ends with, its value left out; None for a dropped command"""
    options = [word for word in call.split() if word.startswith("-")]
    return options[-1] if options else None


# proves: S-176-10
def test_s176_10_the_breaking_entry_lists_what_each_0x_release_dropped() -> None:
    said = dropped()
    assert list(said) == list(GONE)
    for version, calls in GONE.items():
        for call in calls:
            option = option_of(call)
            found = commands.find(call.split())
            name = call if found is None else " ".join(found.words)
            assert f"`shipmill {name}" in said[version], (version, call)
            assert option is None or re.search(rf"[` ]{option}`", said[version]), (version, call)


# proves: S-176-10
@pytest.mark.parametrize("call", [call for calls in GONE.values() for call in calls])
def test_s176_10_a_dropped_command_or_option_is_refused(
    call: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    option = option_of(call)
    assert (commands.find(call.split()) is None) == (option is None)
    assert entry.answered(["--repo", str(tmp_path), *call.split()]) == 2  # an empty folder: nothing to write to
    [refusal] = json.loads(capsys.readouterr().out)["refusals"]
    if option is not None:
        shown = "--summary" if option == "--full" else option  # status refuses the two in one line
        assert re.search(rf"(unrecognized arguments:|^status) {shown}\b", refusal["message"])


# proves: S-176-9
def test_s176_9_the_package_index_calls_the_release_stable() -> None:
    status = re.findall(r'"(Development Status :: [^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert status == ["Development Status :: 5 - Production/Stable"]
