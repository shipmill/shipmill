"""Spec 158's S-158-23 over every command that writes on an item: after its run, the item cache holds no
row that shows what the item was before. A command is found by its module, not by a list, so a new one
without a run here fails, and so does one that doesn't follow its writes"""

import dataclasses
import datetime as dt
import importlib
import os
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from shipmill import commands, ops
from shipmill.commands import frame
from shipmill.commands.gh import Place
from shipmill.commands.zone_classify import Reads
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.reference import ItemRef
from shipmill.forge.pull_gh import PullGh
from shipmill.forge.record_gh import RecordGh
from shipmill.forge.writer import Writer

from . import revert_world as red_repo
from . import test_item_done as item_done
from . import test_relay_commands as relays
from . import test_revert as revert
from . import test_s171_project_check as check
from . import test_spec_adopt as adopt
from . import test_spec_open as spec
from . import text_runs
from .gh_main import runs_of
from .replay_runs import args_of, kept, replays, world_of
from .script_gh import script_read
from .write_world import CACHED_AT, NUMBER, REPO, World

NOT_ON_ITEMS = {
    "claim": "writes a claim's ref, which is no row's fact (spec 158 section 11)",
    "gate": "a tick runs in no `World`: a limit end's status comment is `progress`'s own write, which has its run "
    "here, and what a sweep files follows by `test_s173_command.py`'s test for S-158-23",
    "marker_render": "prints a pair, and writes nothing",
    "readings_show": "reads",
    **dict.fromkeys(
        ("product_add", "review_add__rule", "adr_add", "script_ids_reserve", "spec_new"),
        "creates a number's ref, which is no row's fact (spec 177)",
    ),
    "state_setup": "creates labels and turns on a setting of the repository, which no item's row shows",
}
"""The commands that hold a part a write needs, and write on no item or are held by another test"""


def writes(name: str) -> bool:
    """Whether a command's module can write: it takes the write frame or a writer, or returns what an
    operation that writes did"""
    module = importlib.import_module(f"shipmill.commands.{name}")
    parts = (frame.At, frame.desk, Writer, ops.Effect)
    return any(value is part for value in vars(module).values() for part in parts) or "Effect" in str(
        module.run.__annotations__["return"]
    )


WRITERS = sorted(name for name in commands.MOVED.values() if writes(name) and name not in NOT_ON_ITEMS)

type Run = tuple[World, tuple[str, ...], ItemRef]
"""A world, the arguments of a run that writes, and the item it writes on"""


def recorded(name: str, *words: str, number: int = 7) -> Callable[[Path], Run]:
    """The first run of a recording that writes, with other words before its arguments when given"""

    def make(tmp_path: Path) -> Run:
        held = kept(name)
        run, replay = next(r for r in replays(held) if r[0]["code"] == 0 and r[0]["writes"])
        args = args_of(run, tmp_path)
        repo = replay.state["repo"]
        world = world_of(held, tmp_path, replay)
        if name == "review_record":
            path = f"{replay.install(tmp_path / 'bin')}:{os.environ['PATH']}"
            read = script_read(world.root, Path(shutil.which("gh", path=path) or "gh"))
            world.given[name] = {"reads": lambda root: Reads(PullGh(read), RecordGh(read), None)}
        if words:  # `script chains`'s form of `link` or `unlink`, which names each item in full
            args = [*words, *(f"{repo}{arg}" if arg.startswith("#") else arg for arg in args[1:])]
        return world, tuple(args), ItemRef(repo, number)

    return make


def relayed(name: str) -> Callable[[Path], Run]:
    def make(tmp_path: Path) -> Run:
        relay = relays.RELAYS[name]
        return relays.world_of(tmp_path, relay), relays.argv(relay), ItemRef(REPO, 7)

    return make


def pooled(run_name: str, number: int = 12) -> Callable[[Path], Run]:
    """A run of the pool's recording, at the time it was made, after the runs before it; the record issue is #12"""

    def make(tmp_path: Path) -> Run:
        held = kept("pool")
        for run, replay in replays(held):
            place = tmp_path if run["name"] == run_name else tmp_path / "before"  # a cache of their own
            place.mkdir(exist_ok=True)
            world = world_of(held, place, replay)
            world.now = dt.datetime.fromisoformat(run["at"])
            if run["name"] == run_name:
                replay.state["writes"].clear()
                return world, tuple(run["args"]), ItemRef(REPO, number)
            assert world.run(*run["args"]).code == run["code"], run["name"]
        raise AssertionError(f"no run {run_name!r}")

    return make


def checked(tmp_path: Path) -> Run:
    return check.world(tmp_path, check.head()), tuple(check.argv(tmp_path)), ItemRef(REPO, 7)


def spec_opened(tmp_path: Path) -> Run:
    argv = ("spec", "open", spec.SPEC, "--issue", str(NUMBER), "--session", "none")
    return spec.on_origin(tmp_path), argv, ItemRef(REPO, NUMBER)


def spec_adopted(tmp_path: Path) -> Run:
    return adopt.pull_world(tmp_path), ("spec", "adopt", str(adopt.PULL)), ItemRef(REPO, adopt.PULL)


def reverted(tmp_path: Path) -> Run:
    red = revert.Red(tmp_path)
    return red.world, ("revert", "open", "12", "--run", red_repo.RUN), ItemRef(red_repo.REPO, 7)  # an issue it reopens


def through_gh(tmp_path: Path) -> Run:
    """A comment typed as gh's own words"""
    world = text_runs.world(tmp_path)
    environ = {"PATH": str(world.replay.install(tmp_path / "bin"))}
    given: dict[str, Any] = {
        "environ": environ,
        "home": world.home,
        "private_home": world.home,
        "runs": runs_of(world.replay),
    }
    world.given["gh"] = {"place": Place(**given)}
    return world, ("gh", "issue", "comment", str(NUMBER), "--body", "Fixed in the parser."), ItemRef(REPO, NUMBER)


def done_relayed(tmp_path: Path) -> Run:
    """#3876: a person's done report on their handed-off item"""
    return item_done.world(tmp_path, item_done.HANDED), (*item_done.ITEM_DONE, "--by", "bob"), ItemRef(REPO, NUMBER)


RUNS: dict[str, Callable[[Path], Run]] = {
    **{name.replace("-", "__").replace(" ", "_"): relayed(name) for name in relays.RELAYS},
    **{name: recorded(name) for name in ("decision_ask", "decision_decide", "link", "progress", "triage_verdict")},
    **{name: recorded(name) for name in ("unlink", "wait")},
    "gh": through_gh,
    "item_done": done_relayed,
    "pool_propose_cluster": pooled("propose"),
    "pool_review": pooled("review"),
    "pool_take": pooled("take a duplicate", number=8),
    "pr_open": recorded("pr_open", number=1),  # the pull request it opens
    "project_check": checked,
    "readings_record": recorded("readings_record", number=2496),
    "revert_open": reverted,
    "review_record": recorded("review_record", number=3548),
    "script_chains_link": recorded("link", "script", "chains", "link"),
    "script_chains_unlink": recorded("unlink", "script", "chains", "unlink"),
    "spec_adopt": spec_adopted,
    "spec_open": spec_opened,
}


# proves: S-158-23
def test_s158_23_every_command_that_writes_has_a_run_here() -> None:
    assert set(RUNS) == set(WRITERS), "give a new command that writes a run in RUNS"


# proves: S-158-23
@pytest.mark.parametrize("name", WRITERS)
def test_s158_23_no_row_shows_what_an_item_was_before_a_commands_write(tmp_path: Path, name: str) -> None:
    world, argv, ref = RUNS[name](tmp_path)
    before = ItemFacts(ref, Kind.ISSUE, title="before the write")
    other = dataclasses.replace(before, ref=ItemRef(ref.repo, 99))
    cache = world.cache()
    try:
        assert cache.write(before, CACHED_AT) and cache.write(other, CACHED_AT)
    finally:
        cache.close()
    done = world.run(*argv)
    assert done.code == 0 and world.replay.writes, (done.out, done.err)
    cache = world.cache()
    try:
        row, kept_row = cache.known(ref), cache.known(other.ref)
    finally:
        cache.close()
    assert row is None or row.facts != before
    assert kept_row is not None and kept_row.facts == other  # an item it wrote nothing on keeps its row
