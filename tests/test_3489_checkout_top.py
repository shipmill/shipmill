"""#3489: a command that reads a checkout's settings finds its top first, so a subfolder reads what the
top does, and a folder in no checkout is refused before any of them"""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands import (
    autonomy,
    decide_levels,
    evals_check,
    items_show,
    product_ids,
    product_plans,
    product_show,
    roles,
    script_trends,
    state_intake,
    state_triage,
    state_upstream,
    state_watch,
    usage,
    window,
)
from shipmill.domain.errors import ShipmillError
from shipmill.store import checkout

from .conftest import POLICY, Repo
from .moved_commands import answer, command, refused_by
from .test_decide_cli import commit
from .test_land_window import FakeGraphql
from .test_product import WELL_FORMED
from .test_s169_settings_readers import AGENTS, run_claude

CONFIG = POLICY + AGENTS + 'fanout_usage = 50\n\n[agents.roles]\nmaintainer = ["amy"]\n\n[decisions]\nveto_hours = 7\n'
READERS: Sequence[tuple[Any, Sequence[str]]] = (
    (autonomy, ()),
    (decide_levels, ()),
    (evals_check, ()),
    (items_show, ("7",)),
    (product_ids, ()),
    (product_plans, ("acme/widgets",)),
    (product_show, ()),
    (roles, ()),
    (script_trends, ("acme/widgets",)),
    (state_intake, ("acme/widgets",)),
    (state_triage, ("acme/widgets",)),
    (state_upstream, ("acme/widgets",)),
    (state_watch, ("acme/widgets",)),
    (usage, ()),
    (window, ()),
)


@pytest.fixture
def configured(repo: Repo) -> Repo:
    commit(repo, CONFIG, **{"docs/product.md": WELL_FORMED})
    return repo


@pytest.fixture
def path(tmp_path: Path) -> str:
    """A PATH with a claude no test runs"""
    program = tmp_path / "bin" / "claude"
    program.parent.mkdir()
    program.write_text("#!/bin/sh\nexit 99\n", encoding="utf-8")
    program.chmod(0o755)
    return str(program.parent)


def test_3489_a_subfolder_reads_what_the_top_does(configured: Repo, path: str) -> None:
    given: Sequence[tuple[Any, dict[str, Any]]] = (
        (autonomy, {"issues": lambda _root: configured.github}),
        (decide_levels, {}),
        (evals_check, {}),
        (product_ids, {}),
        (product_show, {}),
        (roles, {"login": lambda: "hostuser", "environ": {}}),
        (usage, {"environ": {"PATH": path}, "claude": run_claude}),
        (window, {"github": lambda _root: FakeGraphql()}),
    )
    for module, extra in given:
        top, inside = (
            answer(command(module, "--repo", str(folder), "--json", **extra))
            for folder in (configured.root, configured.root / "docs")
        )
        assert inside == top, module.NAME
    asked: dict[str, Any] = {"login": lambda: "hostuser", "environ": {}}
    found = answer(command(roles, "--repo", str(configured.root / "docs"), "--json", **asked))
    assert found["roles"]["maintainer"]["users"] == ["amy"]


@pytest.mark.parametrize(("module", "words"), READERS, ids=[module.NAME for module, _ in READERS])
def test_3489_a_folder_in_no_checkout_is_refused(module: Any, words: Sequence[str], tmp_path: Path) -> None:
    """The folder that isn't there, and one outside git, its config file never read"""
    plain = tmp_path / "plain"
    (plain / ".github").mkdir(parents=True)
    (plain / ".github" / "shipmill.toml").write_text("not read", encoding="utf-8")
    assert "is not a git checkout" in refused_by(command(module, "--repo", str(plain), "--json", *words))
    assert "is not a folder" in refused_by(command(module, "--repo", str(tmp_path / "none"), "--json", *words))


def test_3489_a_missing_folder_inside_a_checkout_is_not_read_as_its_top(configured: Repo) -> None:
    with pytest.raises(ShipmillError, match="is not a folder"):
        checkout.top(configured.root / "typo")


def test_3489_a_linked_worktree_is_its_own_top(configured: Repo, tmp_path: Path) -> None:
    linked = tmp_path / "linked"
    configured.git.run("worktree", "add", "-q", "--detach", str(linked))
    assert checkout.top(linked / "docs") == linked.resolve()
