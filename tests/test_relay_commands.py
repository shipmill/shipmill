"""The rules every command that records a maintainer's words on an item shares (spec 171 section 2),
each tested once with a row per command. A command that moves onto `commands.frame.relay` adds its
row to `RELAYS` and tests here nothing else"""

import datetime as dt
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from shipmill.host.git import Git
from shipmill.host.origin_head import state_folder

from . import questions
from .test_plans import POSTED as PLAN
from .write_world import BOT, CONFIG, REPO, World, comment, item, landed

TESTS = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Relay:
    """One command: the arguments of a run that posts and takes `label` off, and the item it needs"""

    args: tuple[str, ...]
    item: Mapping[str, Any] = field(default_factory=dict)
    label: str | None = "needs-decision"
    steps: tuple[str, ...] = ()  # what a dry run says of the writes after it

    @property
    def writes(self) -> int:
        """How many writes a whole run makes"""
        return 1 + (self.label is not None) + len(self.steps)


ASKED = comment(101, BOT, questions.question("which way?", ("Take it: lands", "Keep it: waits"), to="amy"))
DECIDED = comment(
    102, BOT, questions.decided("contract-change", dt.datetime(2026, 12, 27, tzinfo=dt.UTC), "drop it", to="amy")
)
HEAD = {"labels": ("project",)}
IN_FOCUS = {"labels": ("project", "focus")}
HELD = {"labels": ("project", "held")}
IDLE = {"labels": ("project", "needs-decision"), "comments": (ASKED,)}
WISH = {"labels": ("opportunity",)}
RELAYS = {
    "decision answer": Relay(("decision", "answer", "7", "1"), {"labels": ("needs-decision",), "comments": (ASKED,)}),
    "decision veto": Relay(("decision", "veto", "7", "--text", "keep it"), {"comments": (DECIDED,)}, None),
    "goal-plan answer": Relay(
        ("goal-plan", "answer", "7", "hold", "--until", "2027-01-15"),
        {"labels": ("goal-plan", "needs-decision"), "comments": (ASKED,), "body": PLAN},
    ),
    "project add": Relay(("project", "add", "7"), label=None, steps=("label: add `project`",)),
    "project focus": Relay(("project", "focus", "7"), HEAD, None, ("label: add `focus`",)),
    "project unfocus": Relay(("project", "unfocus", "7"), IN_FOCUS, None, ("label: remove `focus`",)),
    "project continue": Relay(("project", "continue", "7"), IDLE),
    "project hold": Relay(("project", "hold", "7"), IDLE, steps=("label: add `held`",)),
    "project resume": Relay(("project", "resume", "7"), HELD, None, ("label: remove `held`",)),
    "project stop": Relay(("project", "stop", "7", "--reason", "done elsewhere"), IDLE),
    "opportunity accept": Relay(("opportunity", "accept", "7", "new"), WISH, None, ("label: add `planned`",)),
    "opportunity decline": Relay(
        ("opportunity", "decline", "7", "--reason", "a tool covers it"), WISH, None, ("close: as not planned",)
    ),
    "decision note": Relay(("decision", "note", "7", "--text", "keep it"), label=None),
}
HEADS = ("project focus", "project unfocus", "project hold", "project resume")  # those that read the heads
LABELLED = {name: relay for name, relay in RELAYS.items() if relay.label is not None}
BY_AMY = re.compile(r"^<!-- shipmill:(relay|decision-note) by=amy ", re.MULTILINE)
POST = f"POST repos/{REPO}/issues/7/comments"

every = pytest.mark.parametrize("relay", RELAYS.values(), ids=RELAYS)
every_whole = pytest.mark.parametrize(
    "relay", [relay for name, relay in RELAYS.items() if name not in HEADS], ids=[n for n in RELAYS if n not in HEADS]
)
every_labelled = pytest.mark.parametrize("relay", LABELLED.values(), ids=LABELLED)


def world_of(tmp_path: Path, relay: Relay, **kw: Any) -> World:
    world = World.at(tmp_path, **{**relay.item, **kw})
    world.replay.state["items"]["50"] = {"issue": {**item(), "number": 50}, "comments": []}  # a head's check issue
    return world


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
    assert "ed by Codex." in world.bodies[-1]  # relayed, or a note recorded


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
    off = [] if relay.label is None else [f"{relay.label}: comes off"]
    assert found["lines"][1:] == [*off, *relay.steps]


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
    assert world.steps.count(POST) == 1 and relay.label not in world.labels
    last = world.run(*argv(relay))
    assert (last.code, last.json["label_removed"]) == (0, False)  # nothing is left


# proves: S-171-3, S-171-26
@every
@pytest.mark.parametrize("landed", [False, True], ids=["not made", "made, its answer lost"])
def test_s171_3_the_last_write_that_fails_is_the_one_a_retry_makes(tmp_path: Path, relay: Relay, landed: bool) -> None:
    world, last = world_of(tmp_path, relay), relay.writes - 1
    if last:
        world.fail(last, "HTTP 502: Bad Gateway", landed=landed)
        broken = world.run(*argv(relay))
        assert (broken.code, broken.codes, broken.json["written"]) == (2, ["FAILED"], [url_of(world)])
    assert world.run(*argv(relay)).code == 0
    made = [step for step in world.steps if step != POST]
    assert world.steps.count(POST) == 1 and len(made) == last + (1 if last and not landed else 0)
    before = list(world.steps)
    again = world.run(*argv(relay))
    assert (again.code, again.json["already"], again.json["comment"]) == (0, True, url_of(world))
    assert world.steps == before  # nothing is left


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
    assert len([body for body in world.bodies if BY_AMY.search(body)]) == 1


def url_of(world: World) -> str:
    """The comment the run posted"""
    return str(world.item["comments"][-1]["html_url"])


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


@every_whole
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
    assert len(state["writes"]) == relay.writes and state["unknown"] == []


# proves: S-158-7, S-108-15
@every
def test_1947_a_run_reads_the_comments_once_and_nothing_after_its_first_write(tmp_path: Path, relay: Relay) -> None:
    world = world_of(tmp_path, relay)
    assert world.run(*argv(relay)).code == 0
    calls = [" ".join(call) for call in world.replay.state["calls"]]
    assert sum(call.startswith(f"api --paginate repos/{REPO}/issues/7/comments") for call in calls) == 1
    first = calls.index(f"api repos/{REPO}/issues/7/comments --input -")
    assert len(calls) - first == relay.writes


# -- the item cache ----------------------------------------------------------------------------


# proves: S-143-2, S-158-33, S-171-1
@every
def test_s158_33_the_result_names_the_comment_and_the_row_shows_the_item_as_it_is_now(
    tmp_path: Path, relay: Relay
) -> None:
    world = world_of(tmp_path, relay)
    world.seed()
    done = world.run(*argv(relay), "--json")
    assert (done.code, done.json["ok"], done.json["item"]) == (0, True, f"{REPO}#7")
    assert done.json["command"] == " ".join(relay.args[:2]) and "#issuecomment-" in done.json["comment"]
    assert (done.json["dry_run"], done.json["label_removed"]) == (False, relay.label is not None)
    row = world.row()
    assert row is not None and row.comments[-1].author.login == BOT
    assert sorted(str(name) for name in row.labels) == sorted(world.labels)


# proves: S-143-5
@every
def test_s143_5_a_read_that_fails_is_refused_as_failed(tmp_path: Path, relay: Relay) -> None:
    world = world_of(tmp_path, relay)
    done = world.run(*(("8" if word == "7" else word) for word in argv(relay)))
    [refusal] = done.json["refusals"]
    assert (done.code, refusal["code"], refusal["rule"]) == (2, "FAILED", None)
    assert (refusal["fix"], refusal["next"], world.steps) == (None, "you", [])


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
    posted = row.comments[-1]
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
    assert len(world.steps) == relay.writes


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


# proves: S-107-9, S-108-11
@every
def test_s107_9_a_repo_whose_owner_lets_no_agent_write_is_refused_before_any_call(tmp_path: Path, relay: Relay) -> None:
    world = world_of(tmp_path, relay, config=CONFIG.replace('identity = "host"', 'identity = "none"'))
    done = world.run(*argv(relay))
    assert (done.code, world.replay.state["calls"]) == (2, [])
    assert "owner chose that agents don't write" in done.json["refusals"][0]["message"]
    assert world.run(*argv(relay, "--dry-run")).code == 0  # it writes nothing, so it needs nobody's leave


# proves: S-107-9, S-108-11
@every
def test_s107_9_an_app_with_no_key_here_is_refused_before_any_call(tmp_path: Path, relay: Relay) -> None:
    world = world_of(tmp_path, relay, config=CONFIG.replace('identity = "host"', "app_id = 1"))
    done = world.run(*argv(relay))
    assert (done.code, world.replay.state["calls"]) == (2, [])
    assert "no App private key at" in done.json["refusals"][0]["message"]
