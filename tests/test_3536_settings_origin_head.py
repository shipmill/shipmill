"""#3536: a command that reads the settings reads the ones the default branch has, at origin/HEAD, so a
branch can't set the rules it is read by; --config wins where a command takes it"""

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands import (
    decide_classify,
    decide_record,
    items_show,
    product_plans,
    review_history,
    roles,
    script_trends,
    state_intake,
    state_triage,
    state_upstream,
    state_watch,
    usage,
)
from shipmill.commands.decide_classify import Reads
from shipmill.policy.table import CONFIG_PATH
from shipmill.store import checkout

from .conftest import POLICY, Repo, at_origin_head, inited_checkout
from .moved_commands import answer, command, refused_by
from .test_area_record import FakeReads
from .test_decide_cli import LOG, FakePulls, commit

REPO = "acme/widgets"
READERS: Sequence[tuple[Any, Sequence[str]]] = (
    (items_show, ("7",)),
    (product_plans, (REPO,)),
    (review_history, ("7",)),
    (roles, ()),
    (script_trends, (REPO,)),
    (state_intake, (REPO,)),
    (state_triage, (REPO,)),
    (state_upstream, (REPO,)),
    (state_watch, (REPO,)),
    (usage, ()),
)
EACH = pytest.mark.parametrize(("module", "words"), READERS, ids=[module.NAME for module, _ in READERS])


def written(root: Path, data: bytes) -> Path:
    path = root / CONFIG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def naming(login: str) -> bytes:
    return f'{POLICY}\n[agents]\nprompt = "/t"\n\n[agents.roles]\nmaintainer = ["{login}"]\n'.encode()


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = tmp_path / "checkout"
    inited_checkout(folder)
    return folder


@EACH
def test_3536_the_config_is_read_at_origin_head_whatever_the_working_tree_has(
    module: Any, words: Sequence[str], root: Path
) -> None:
    """origin/HEAD's has a key no reader knows, and the branch's working tree a clean one"""
    written(root, b"no_such_key = 1\n" + naming("amy"))
    at_origin_head(root)
    written(root, POLICY.encode())
    found = command(module, "--repo", str(root), "--json", *words)
    if module is roles:  # the merge gate runs it, so it lists the key (#3550)
        assert [key["key"] for key in answer(found)["refused"]] == ["top level no_such_key"]
        return
    said = refused_by(found)
    assert "no_such_key" in said and f"{CONFIG_PATH} at origin/HEAD" in said


@EACH
def test_3536_a_config_that_is_not_utf_8_is_refused_by_name(module: Any, words: Sequence[str], root: Path) -> None:
    written(root, b'name = "\xff"\n')
    at_origin_head(root)
    said = refused_by(command(module, "--repo", str(root), "--json", *words))
    assert f"{CONFIG_PATH} at origin/HEAD is not UTF-8 text" in said


@EACH
def test_3536_without_origin_head_the_command_names_what_sets_it(module: Any, words: Sequence[str], root: Path) -> None:
    checkout.git(root, "symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
    written(root, POLICY.encode())
    said = refused_by(command(module, "--repo", str(root), "--json", *words))
    assert "origin/HEAD names no commit" in said and "remote set-head origin --auto" in said


def test_3536_roles_names_the_default_branchs_maintainer_and_config_wins(root: Path) -> None:
    written(root, naming("amy"))
    at_origin_head(root)
    own = written(root, naming("bob"))

    def maintainer(*words: str) -> object:
        given: dict[str, Any] = {"login": lambda: "hostuser", "environ": {}}
        found = answer(command(roles, "--repo", str(root), "--json", *words, **given))
        return found["roles"]["maintainer"]["users"]

    assert maintainer() == ["amy"]
    assert maintainer("--config", str(own)) == ["bob"]


def test_3536_a_default_branch_without_a_config_has_the_defaults(root: Path) -> None:
    written(root, POLICY.encode())
    assert checkout.landed_settings(root) is None


def deciders(root: Path) -> Sequence[tuple[Any, Sequence[str], dict[str, Any]]]:
    """`decide classify` and `decide record`, each with its reads of GitHub, made for root alone"""

    def at_top[T](found: T) -> Callable[[Path], T]:
        def reads(folder: Path) -> T:
            assert folder == root.resolve(), folder
            return found

        return reads

    paths = ("--files", "docs/product.md", ".github/shipmill.toml")
    return (
        (decide_classify, paths, {"reads": at_top(Reads(FakePulls(), FakeReads(), None))}),
        (decide_record, (), {"reads": at_top(FakeReads())}),
    )


def test_3536_the_two_decide_commands_answer_in_a_subfolder_as_at_the_top(repo: Repo) -> None:
    """In a subfolder `decide classify` lost the decisions that may cover the change, and `decide
    record` found no settings"""
    commit(repo, **{"docs/decisions.md": LOG})
    for module, words, given in deciders(repo.root):
        top, inside = (
            answer(command(module, "--repo", str(folder), "--json", *words, **given))
            for folder in (repo.root, repo.root / "docs")
        )
        assert inside == top, module.NAME
        assert module is decide_record or top["candidates"]


def test_3536_the_two_decide_commands_refuse_a_folder_in_no_checkout(tmp_path: Path) -> None:
    for module, words, given in deciders(tmp_path):
        said = refused_by(command(module, "--repo", str(tmp_path), "--json", *words, **given))
        assert "is not a git checkout" in said, module.NAME
