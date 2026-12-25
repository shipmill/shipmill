"""Spec 171, slice 2: `decide classify` and `decide record` from `commands/`. CHANGES holds changes with what
shipmill 0.409.0, the last release with the old modules, answered for each: its exit code, level and zones"""

from dataclasses import dataclass
from typing import Any

import pytest

from shipmill import commands
from shipmill.commands import decide_classify, decide_record

from .conftest import POLICY, Repo
from .moved_commands import answer, ran, refused_by
from .test_decide_cli import classified, commit

DEPLOY = "on: workflow_dispatch\njobs:\n  ship:\n    environment: production\n    runs-on: x\n"
REVIEW = "## Protected areas\n\n- `src/land.py`: merges\n"
LEVELS = POLICY + '\n[decisions]\nsecurity = "notify"\nprotected = "never"\n'
PARTS = POLICY + '\n[decisions.paths.security]\n".github/workflows/**" = "notify"\n'
RELEASE = POLICY + '\n[decisions]\nrelease = "act"\n'


@dataclass(frozen=True)
class Change:
    name: str
    paths: tuple[str, ...]
    code: int
    level: str | None
    zones: dict[str, str]
    config: str = POLICY
    ref: str = "origin/HEAD"


CHANGES = (
    Change("code alone", ("src/x.py",), 0, None, {}),
    Change("the direction", ("docs/product.md",), 0, "never", {"direction": "never"}),
    Change("a workflow", (".github/workflows/ci.yml",), 0, "ask", {"security": "ask"}),
    Change(
        "the config",
        (".github/shipmill.toml",),
        0,
        "never",
        {"decision-policy": "never", "security": "ask"},
    ),
    Change("a protected path", ("src/land.py", "src/x.py"), 0, "ask", {"protected": "ask"}),
    Change("a deploy workflow", (".github/workflows/deploy.yml",), 0, "ask", {"security": "ask", "deploy-step": "ask"}),
    Change(
        "the config's levels",
        ("src/land.py", ".github/a.yml"),
        0,
        "never",
        {"security": "notify", "protected": "never"},
        LEVELS,
    ),
    Change("a part's level", (".github/workflows/ci.yml",), 0, "notify", {"security": "notify"}, PARTS),
    Change("a release stage in [decisions]", ("src/x.py",), 2, None, {}, RELEASE),
    Change("a ref the checkout lacks", ("src/x.py",), 2, None, {}, ref="nope"),
)


def base(repo: Repo, change: Change) -> list[str]:
    """The change's base committed, and the arguments that classify it there"""
    commit(repo, change.config, **{"REVIEW.md": REVIEW, ".github/workflows/deploy.yml": DEPLOY})
    return ["--ref", change.ref, "--files", *change.paths]


# proves: S-171-9
@pytest.mark.parametrize("change", CHANGES, ids=lambda c: c.name)
def test_s171_9_classify_gives_each_recorded_change_its_level_zones_and_exit_code(repo: Repo, change: Change) -> None:
    done = classified(repo, *base(repo, change))
    assert done.code == change.code, done
    if change.code:
        assert refused_by(done)
        return
    found: dict[str, Any] = answer(done)
    assert (found["level"], {z["zone"]: z["level"] for z in found["zones"]}) == (change.level, change.zones)


STRAYS = {
    "top": ("zzz = 1\n" + POLICY, "top level zzz"),
    "a table": (POLICY + "\n[zzz]\na = 1\n", "top level zzz"),
    "in [autonomy]": (POLICY + "\n[autonomy]\nzzz = 1\n", "[autonomy] zzz"),
    "in [operate]": (POLICY + "\n[operate]\nzzz = 1\n", "[operate] zzz"),
    "removed from [agents]": (POLICY + '\n[agents]\nprompt = "/t"\nstate_labels = true\n', "[agents] state_labels"),
}


@pytest.mark.parametrize("name", STRAYS)
def test_s171_9_a_key_shipmill_doesnt_know_is_listed_and_stops_no_classify(repo: Repo, name: str) -> None:
    """Spec 171 section 5: the merge gate runs the command on each pull request, the one that removes
    the key included"""
    config, key = STRAYS[name]
    commit(repo, config)
    found = answer(classified(repo, "--files", ".github/a.yml"))
    assert (found["level"], [r["key"] for r in found["refused"]]) == ("ask", [key])


@pytest.mark.parametrize(
    ("config", "says"),
    [
        (POLICY + '\n[decisions]\nsecurity = "maybe"\n', "security must be one of"),
        (POLICY + '\n[decisions]\nsecurty = "never"\n', "unknown key 'securty'"),
        (POLICY + '\n[autonomy]\nland = "maybe"\n', "land"),
    ],
)
def test_s171_9_a_malformed_setting_classify_uses_is_still_refused(repo: Repo, config: str, says: str) -> None:
    commit(repo, config)
    done = classified(repo, "--files", ".github/a.yml")
    assert says in refused_by(done)
    assert "the maintainer merges the fix by hand" in done.out


# proves: S-171-9
def test_s171_9_both_commands_run_from_commands_and_the_old_parser_knows_neither() -> None:
    for module in (decide_classify, decide_record):
        words = tuple(module.NAME.split())
        assert commands.MOVED[words] == module.__name__.rpartition(".")[2]
    assert ran("decide", "classify").code == 2  # neither --pr nor --files; `ran` fails when the old CLI is asked
