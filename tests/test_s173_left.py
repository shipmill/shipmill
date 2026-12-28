"""Spec 173, slice 22: what only a whole tick of the old gate's tests showed until they went: a state file that
can't be read, what a dry run leaves alone, and how often an outage is asked about"""

import dataclasses
import json
import uuid
from pathlib import Path

import pytest

from shipmill.commands import gate
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.bucket import HOST
from shipmill.domain.gate.gate_records import End
from shipmill.domain.gate.launch import Launch, Process
from shipmill.domain.gate.precheck import KeptRead, Prechecks
from shipmill.domain.gate.preflight_pause import REFUSED_EVERY, Preflight, PreflightPause
from shipmill.domain.items.listing import Listing, ListingRead
from shipmill.host.git import Git
from shipmill.policy.agents import AgentsConfig, Mode
from shipmill.policy.autonomy import Hold
from shipmill.reconcile.state_read import StateRead
from shipmill.store.gate_records import HANDED, load_handed
from shipmill.store.gate_snapshot import not_taken
from shipmill.store.precheck import PRECHECK, PRECHECK_GONE, keep_prechecks, load_prechecks
from shipmill.store.preflight_pauses import (
    EndReads,
    EndSeams,
    github_held,
    load_preflight,
    noted_by_end,
    preflight_path,
    start_preflight,
)

from .test_gate import FakeClaude, checkout
from .test_gate_walk import Source
from .tick_world import MINUTE, NOW

__all__ = ["checkout"]  # the fixture, imported for the tests below

REPO = "acme/widgets"
KEPT = Prechecks((KeptRead("p", '"e"', "d"),), NOW, ("#77",), None, "main", False)


def called(git: Git, dry_run: bool = False, **more: object) -> gate.Tick:
    """A tick of the command on this checkout, which starts nothing and reads no GitHub"""

    def settings() -> AgentsConfig:
        return AgentsConfig(prompt="/t", prs=None, retry_hours=24, mode=Mode.HEADLESS, stall_minutes=5)

    made = gate.Tick(git, REPO, settings, FakeClaude(), lambda _: Source(), NOW, Hold, lambda now, dry: ())
    return dataclasses.replace(made, dry_run=dry_run, clock=lambda: NOW, **more)


# -- a state file that can't be read


# proves: S-103-8
@pytest.mark.parametrize("text", ["{", "[]", "{}", '{"of_a_later_release": 1}'])
def test_s103_8_a_malformed_precheck_json_is_refused_with_its_fix_and_stays(tmp_path: Path, text: str) -> None:
    path = tmp_path / PRECHECK
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ShipmillError, match=r"precheck\.json is malformed") as refused:
        load_prechecks(tmp_path)
    assert refused.value.fix == f"rm {path}" and path.read_text(encoding="utf-8") == text


def test_s103_8_precheck_json_reads_back_as_written_and_a_dry_run_writes_none(tmp_path: Path) -> None:
    keep_prechecks(tmp_path, True, KEPT)
    assert load_prechecks(tmp_path) is None and not list(tmp_path.iterdir())
    keep_prechecks(tmp_path, False, KEPT)
    assert load_prechecks(tmp_path) == KEPT


def test_s138_14_the_keys_spec_138_ended_are_read_past_and_not_written_again(tmp_path: Path) -> None:
    keep_prechecks(tmp_path, False, KEPT)
    path = tmp_path / PRECHECK
    kept = json.loads(path.read_text(encoding="utf-8"))
    assert not PRECHECK_GONE & kept.keys()
    path.write_text(json.dumps(kept | dict.fromkeys(PRECHECK_GONE, NOW.isoformat())), encoding="utf-8")
    found = load_prechecks(tmp_path)
    assert found == KEPT
    keep_prechecks(tmp_path, False, found)
    assert json.loads(path.read_text(encoding="utf-8")) == kept


@pytest.mark.parametrize("text", ["{", "[]", '{"PRS_OPEN #7": {"session": ""}}'])
def test_s138_10_a_malformed_handed_json_is_refused_with_its_fix(tmp_path: Path, text: str) -> None:
    path = tmp_path / HANDED
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ShipmillError, match=r"handed\.json is malformed") as refused:
        load_handed(path)
    assert refused.value.fix == f"rm {path}"


def test_2486_a_snapshot_that_cant_be_read_as_written_lists_nobody(tmp_path: Path) -> None:
    """It is a cache the next read of tier 6 writes whole. A number `tick.json` can't read back is refused here"""
    path = tmp_path / "snapshot.json"
    row = {"number": 12, "state": "NEEDS_DECISION", "assignees": [], "teams": []}
    good = {"flags": ["--role", "maintainer=amy"], "triage": {"12": row}, "read": NOW.isoformat()}
    path.write_text(json.dumps(good), encoding="utf-8")
    found = not_taken(path)
    assert found is not None and [one.number for one in found.issues] == [12]
    for text in ("{not json", json.dumps(good | {"triage": {"12": row | {"number": "12"}}})):
        path.write_text(text, encoding="utf-8")
        assert not_taken(path) is None


# -- the command's own ports


class Lists:
    def __init__(self) -> None:
        self.asked = 0

    def listing(self) -> Listing:
        self.asked += 1
        return Listing({}, NOW)


@pytest.mark.parametrize("dry_run", [True, False])
def test_s158_38_only_a_real_tick_lists_through_the_item_cache(checkout: Git, dry_run: bool) -> None:
    """S-173-15, spec 166's S-4: a dry run reads GitHub once and keeps nothing"""
    folders: list[Path] = []

    def through(folder: Path, repo: str, login: object, read: object, clock: object) -> ListingRead:
        folders.append(folder)
        assert callable(read)
        return ListingRead(read(), None)

    lister, call = Lists(), called(checkout, dry_run, cache=through)
    gate.GitHub(call, lambda: "amy").listing(lister, StateRead())
    assert lister.asked == 1 and folders == ([] if dry_run else [call.state])


def test_s048_19_how_long_a_log_may_be_silent_is_the_configs(checkout: Git) -> None:
    assert called(checkout).stall() == 5


# -- the host's pauses


def test_2492_all_gates_together_ask_about_an_outage_once_in_five_minutes(tmp_path: Path) -> None:
    start_preflight(tmp_path, PreflightPause(Preflight.GITHUB, HOST.name, NOW, REPO, "502", "wait", checked=NOW))
    asked: list[int] = []
    up = False

    def held(minutes: int) -> bool:
        def answers() -> bool:
            asked.append(minutes)
            return up

        return github_held(tmp_path, HOST, answers, NOW + minutes * MINUTE, False) is not None

    # each call is another gate's tick: the pause's file is all they share
    assert all(held(minutes) for minutes in (1, 4, 6, 9)) and asked == [6]
    up = True
    assert not held(12) and asked == [6, 12]
    found = load_preflight(tmp_path, Preflight.GITHUB, HOST.name)
    assert found is not None and found.lifted == NOW + 12 * MINUTE


@pytest.mark.parametrize(("end", "lifts"), [(End.OK, True), (End.ERROR, False), (End.LIMIT, False)])
def test_2668_only_an_ok_end_of_the_probe_lifts_a_refusal_however_long_it_ran(
    tmp_path: Path, end: End, lifts: bool
) -> None:
    key = "0" * 15 + "1"
    refused = PreflightPause(Preflight.REFUSED, key, NOW, REPO, "Claude's API refused s0 (403)", "ask", session="s0")
    start_preflight(tmp_path, refused)
    assert preflight_path(tmp_path, Preflight.REFUSED, key).is_file()
    probe = Launch("fp", str(uuid.UUID(int=1)), NOW + REFUSED_EVERY, process=Process(7, "then"), credential=key)
    seams = EndSeams(tmp_path, HOST, REPO, key)
    over = probe.at + 36 * MINUTE
    noted_by_end(seams, probe, end, EndReads(lambda: over - MINUTE, lambda: False), over, False)
    found = load_preflight(tmp_path, Preflight.REFUSED, key)
    assert found is not None and found.holds is not lifts


@pytest.mark.parametrize("text", ["{", '{"cause": "claude_auth"}'])
def test_2492_a_malformed_pause_record_is_refused_naming_its_file(tmp_path: Path, text: str) -> None:
    path = preflight_path(tmp_path, Preflight.CLAUDE, "login")
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ShipmillError, match=r"login\.json is malformed"):
        load_preflight(tmp_path, Preflight.CLAUDE, "login")
    assert path.read_text(encoding="utf-8") == text
