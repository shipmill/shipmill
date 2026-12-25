"""The rules every command that records a maintainer's words on an item shares (spec 171 section 2),
each tested once with a row per command. A command that moves onto `commands.frame.relay` adds its
row to `RELAYS` and tests here nothing else"""

import io
import json
import os
import sqlite3
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from shipmill.gitrepo import Git
from shipmill.store.files import state_folder

from . import questions
from .write_world import BOT, CONFIG, REPO, World, comment, landed

TESTS = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Relay:
    """One command: the arguments of a run that posts and takes `label` off, and the item it needs"""

    args: tuple[str, ...]
    item: Mapping[str, Any] = field(default_factory=dict)
    label: str | None = "needs-decision"


ASKED = comment(101, BOT, questions.question("which way?", ("Take it: lands", "Keep it: waits"), to="amy"))
RELAYS = {
    "decision answer": Relay(("decision", "answer", "7", "1"), {"labels": ("needs-decision",), "comments": (ASKED,)}),
}
LABELLED = {name: relay for name, relay in RELAYS.items() if relay.label is not None}
POST = f"POST repos/{REPO}/issues/7/comments"

every = pytest.mark.parametrize("relay", RELAYS.values(), ids=RELAYS)
every_labelled = pytest.mark.parametrize("relay", LABELLED.values(), ids=LABELLED)


def world_of(tmp_path: Path, relay: Relay, **kw: Any) -> World:
    return World.at(tmp_path, **{**relay.item, **kw})


def argv(relay: Relay, *more: str, by: str = "amy") -> tuple[str, ...]:
    return (*relay.args, "--by", by, *more)


@every
def test_s171_2_only_a_maintainers_words_on_one_line_are_recorded(tmp_path: Path, relay: Relay) -> None:
    world = world_of(tmp_path, relay)
    done = world.run(*argv(relay, "--relayed-by", "a\nb", by="zed"))
    assert (done.code, done.codes, world.steps) == (2, ["NOT_MAINTAINER", "BAD_ARGUMENTS"], [])


@every
def test_s107_1_with_no_maintainer_role_the_hosts_login_is_the_maintainer(tmp_path: Path, relay: Relay) -> None:
    world = world_of(tmp_path, relay, config=CONFIG.replace('maintainer = ["amy"]', ""))
    assert world.run(*argv(relay, by="bob")).codes == ["NOT_MAINTAINER"]
    assert world.run(*argv(relay, "--relayed-by", "Codex", by="@Amy")).code == 0  # `World`'s host is amy
    assert "Relayed by Codex." in world.bodies[-1]


@every
def test_s038_3_a_product_that_names_its_own_repo_as_home_is_refused(tmp_path: Path, relay: Relay) -> None:
    world = world_of(tmp_path, relay, config=f'{CONFIG}\n[product]\nhome = "{REPO}"\n')
    done = world.run(*argv(relay))
    assert (done.code, world.steps) == (2, []) and "[product]" in done.json["refusals"][0]["message"]


# proves: S-107-10, S-171-4
@every
def test_s171_4_a_dry_run_shows_the_comment_and_writes_nothing(tmp_path: Path, relay: Relay) -> None:
    world = world_of(tmp_path, relay)
    world.seed()
    before = world.row()
    shown = world.run(*argv(relay, "--dry-run"))
    found = shown.json
    assert (shown.code, found["dry_run"], found["comment"]) == (0, True, None)
    assert world.run(*argv(relay, "--dry-run"), tty=True).out == "".join(f"{line}\n" for line in found["lines"])
    assert (world.steps, world.row()) == ([], before)
    assert world.run(*argv(relay)).code == 0
    assert world.bodies[-1].startswith(found["lines"][0])  # what it showed is what it writes
    assert found["lines"][1:] == ([] if relay.label is None else [f"{relay.label}: comes off"])


@every
def test_s171_4_a_folder_in_no_checkout_is_refused_before_any_read(tmp_path: Path, relay: Relay) -> None:
    world = world_of(tmp_path, relay)
    bare = tmp_path / "bare"
    bare.mkdir()
    for folder in (bare, tmp_path / "missing"):
        done = world.run(*argv(relay), repo=folder)
        assert (done.code, done.codes, world.replay.state["calls"]) == (2, ["FAILED"], [])


# proves: S-171-3, S-143-3
@every_labelled
@pytest.mark.parametrize("landed", [False, True], ids=["not made", "made, its answer lost"])
def test_s171_3_a_label_that_fails_names_the_comment_and_a_retry_finishes(
    tmp_path: Path, relay: Relay, landed: bool
) -> None:
    world = world_of(tmp_path, relay)
    world.fail(1, "HTTP 502: Bad Gateway", landed=landed)
    broken = world.run(*argv(relay))
    posted = world.item["comments"][-1]["html_url"]
    assert (broken.code, broken.codes, broken.json["written"]) == (2, ["FAILED"], [posted])
    again = world.run(*argv(relay))
    assert (again.code, again.json["comment"], again.json["already"]) == (0, posted, True)
    assert again.json["label_removed"] is not landed
    assert world.steps.count(POST) == 1 and world.labels == []
    last = world.run(*argv(relay))
    assert (last.code, last.json["label_removed"]) == (0, False)  # nothing is left


@every
@pytest.mark.parametrize("landed", [False, True], ids=["not made", "made, its answer lost"])
def test_s171_3_a_first_write_that_may_have_landed_says_so_and_a_retry_finds_it(
    tmp_path: Path, relay: Relay, landed: bool
) -> None:
    world = world_of(tmp_path, relay)
    world.fail(0, "gh: Validation Failed (HTTP 422)")
    refused = world.run(*argv(relay))
    assert (refused.code, refused.codes, "written" in refused.json) == (2, ["FAILED"], False)
    world.fail(1, "HTTP 502: Bad Gateway", landed=landed)
    unsure = world.run(*argv(relay))
    [refusal] = unsure.json["refusals"]
    assert (unsure.code, refusal["code"], unsure.json["written"]) == (2, "FAILED", [])
    assert f"on {REPO}#7 failed and may have gone through" in refusal["message"]
    assert refusal["fix"].startswith("run the same command again: it looks for what this run wrote")
    if landed:
        assert world.run(*argv(relay)).json["already"] and world.steps.count(POST) == 2
    else:
        assert not world.run(*argv(relay)).json["already"] and world.steps.count(POST) == 3
    assert len([body for body in world.bodies if "shipmill:relay" in body]) == 1


class Shut(io.StringIO):
    """A stdout whose reader has gone"""

    def write(self, text: str) -> int:
        raise BrokenPipeError("Broken pipe")


@every
def test_s171_3_a_stdout_that_takes_nothing_still_says_what_was_written(tmp_path: Path, relay: Relay) -> None:
    world = world_of(tmp_path, relay)
    done = world.run(*argv(relay), out=Shut())
    assert done.code == 2
    assert json.loads(done.err)["written"] == [world.item["comments"][-1]["html_url"]]


@every
def test_s171_3_a_closed_pipe_ends_the_process_with_the_same_code(tmp_path: Path, relay: Relay) -> None:
    """The whole path: the console script, `forge.call`, and a gh on `PATH`"""
    world = world_of(tmp_path, relay)
    bin_ = world.replay.install(tmp_path / "gh")
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "HOME": str(world.home)}
    env.pop("GH_TOKEN", None)
    reader, writer = os.pipe()
    os.close(reader)
    code = "from shipmill.commands.entry import run; run()"
    cmd = [sys.executable, "-c", code, "--repo", str(world.root), *argv(relay)]
    done = subprocess.run(cmd, stdout=writer, stderr=subprocess.PIPE, text=True, env=env, cwd=TESTS.parent)
    os.close(writer)
    assert done.returncode == 2, done.stderr
    state = json.loads((tmp_path / "gh" / "state.json").read_text(encoding="utf-8"))
    assert state["items"]["7"]["comments"][-1]["html_url"] in done.stderr
    assert len(state["writes"]) == (1 if relay.label is None else 2) and state["unknown"] == []


# -- the item cache ----------------------------------------------------------------------------


# proves: S-171-5
@every_labelled
@pytest.mark.parametrize("breaks", [False, True], ids=["whole", "partial"])
def test_s171_5_the_caches_row_shows_the_writes_that_landed(tmp_path: Path, relay: Relay, breaks: bool) -> None:
    world = world_of(tmp_path, relay)
    world.seed()
    if breaks:
        world.fail(1)
    assert world.run(*argv(relay)).code == (2 if breaks else 0)
    row = world.row()
    assert row is not None
    [posted] = row.comments
    assert posted.opening is not None and posted.author.login == BOT
    assert (relay.label in [str(name) for name in row.labels]) is breaks


@every
def test_s171_5_a_write_that_may_have_landed_drops_the_row(tmp_path: Path, relay: Relay) -> None:
    world = world_of(tmp_path, relay)
    world.seed()
    world.fail(0, "HTTP 502: Bad Gateway")
    assert world.run(*argv(relay)).code == 2
    assert world.row() is None


@every
def test_s171_5_a_cache_that_cant_be_written_changes_neither_result_nor_code(tmp_path: Path, relay: Relay) -> None:
    world = world_of(tmp_path, relay)
    world.seed()
    folder = state_folder(world.root)
    assert folder is not None
    [path] = folder.glob("items-v*.db")
    held = sqlite3.connect(path, isolation_level=None)
    for table in ("items", "forgotten"):
        held.execute(f"DROP TABLE {table}")
    held.close()
    done = world.run(*argv(relay), "--json")
    assert (done.code, done.json["ok"]) == (0, True), done
    assert len(world.steps) == (1 if relay.label is None else 2)


# -- the settings ------------------------------------------------------------------------------


# proves: S-171-48
@every
def test_s171_48_without_origin_head_it_is_refused_before_any_write(tmp_path: Path, relay: Relay) -> None:
    world = world_of(tmp_path, relay)
    Git(world.root).run("symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
    done = world.run(*argv(relay))
    [refusal] = done.json["refusals"]
    assert (done.code, world.steps) == (2, [])
    said = f"{refusal['message']} {refusal['fix']}"
    assert "fetch origin" in said and "remote set-head origin" in said


@every
def test_s171_48_a_key_origin_heads_config_doesnt_declare_is_refused(tmp_path: Path, relay: Relay) -> None:
    world = world_of(tmp_path, relay)
    landed(world.root, CONFIG.replace("[agents]\n", "[agents]\nnonesuch = 1\n"))
    done = world.run(*argv(relay))
    assert (done.codes, world.steps) == (["BAD_ARGUMENTS"], [])
    assert "nonesuch" in done.json["refusals"][0]["message"]


@every
def test_s107_9_a_repo_whose_owner_lets_no_agent_write_is_refused_before_any_call(tmp_path: Path, relay: Relay) -> None:
    world = world_of(tmp_path, relay, config=CONFIG.replace('identity = "host"', 'identity = "none"'))
    done = world.run(*argv(relay))
    assert (done.code, world.replay.state["calls"]) == (2, [])
    assert "owner chose that agents don't write" in done.json["refusals"][0]["message"]
    assert world.run(*argv(relay, "--dry-run")).code == 0  # it writes nothing, so it needs nobody's leave
