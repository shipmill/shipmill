"""S-052-10: a gate tick on a config that sets a refused key runs as it would without the key,
its decision line ends with the refusal, and tick.json records it; the tick is never an ERROR
tick, and `shipmill status` and `shipmill factory` read its tick.json as they do any other.
The refusals come from the config the tick reads: a tick that reads no config (RUNNING, HELD)
names none and still reads none"""

import dataclasses
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from shipmill.agents import AgentsConfig
from shipmill.autonomy import Hold
from shipmill.domain.gate.gate_records import ERROR, Action, InFlight, LastResult, TickRecord
from shipmill.domain.gate.gate_session import GateSession, ItemLine
from shipmill.errors import ReleaseError
from shipmill.host.git import Git, state_dir
from shipmill.refused import PLUGIN_UPDATE
from shipmill.store.gate_records import TICK
from tests.test_gate import ISSUES, NO_PRUNE, NOW, FakeClaude, bg, host
from tests.test_gate_tick_report import AT, SINCE, gate_line, ticked

from .old_tick import Decision, load_tick, tick_lines
from .tick_cases import gate

REPO = "romamo/demo"
AGENTS = '[agents]\nprompt = "/t"\n'
REFUSED = f"{AGENTS}plugin_update = true\n"
SUFFIX = "; refused: [agents] plugin_update (spec 031)"
RECORDED = {
    "key": "[agents] plugin_update",
    "spec": "031",
    "off": "nothing: gate sessions load the installed plugin",
    "fix": "delete it",
}
NO_HOLD = Hold()
HELD = Hold(("#5 hold the releases",))


def checkout(root: Path, config: str) -> Git:
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    git = Git(root)
    git.run("remote", "add", "origin", f"https://github.com/{REPO}.git")
    (root / ".github").mkdir()
    (root / ".github" / "shipmill.toml").write_text(config, encoding="utf-8")
    return git


def run(git: Git, claude: FakeClaude, hold: Hold = NO_HOLD, **flags: Any) -> tuple[Decision, str | None]:
    """A real tick on the checkout's own config, as `shipmill gate` reads it"""
    decision, launched, _, _ = gate(
        git,
        REPO,
        lambda: AgentsConfig.load(git.root, REPO),
        claude,
        lambda _: [ISSUES],
        NOW,
        lambda: hold,
        NO_PRUNE,
        login=host,
        **flags,
    )
    return decision, launched


def tick_json(git: Git) -> dict[str, object]:
    found: dict[str, object] = json.loads((state_dir(git) / TICK).read_text(encoding="utf-8"))
    return found


def test_s052_10_a_tick_with_plugin_update_launches_as_without_it_and_names_the_refusal(tmp_path: Path) -> None:
    plain = checkout(tmp_path / "plain", AGENTS)
    refused = checkout(tmp_path / "refused", REFUSED)
    plain_claude, refused_claude = FakeClaude(), FakeClaude()
    without, launched_without = run(plain, plain_claude)
    with_key, launched_with = run(refused, refused_claude)

    assert with_key.action is Action.LAUNCH
    assert dataclasses.replace(with_key, refused=()) == without  # the same decision, the same work
    assert launched_with == launched_without
    # spec 103: each prompt names its own checkout's snapshot.json, the rest is the same
    named = [(n, t.replace(str(state_dir(refused)), "STATE")) for n, t in refused_claude.launched]
    assert named == [(n, t.replace(str(state_dir(plain)), "STATE")) for n, t in plain_claude.launched]
    assert with_key.refused == (PLUGIN_UPDATE,) and without.refused == ()

    first = tick_lines(with_key, launched_with, (), (), dry_run=False)[0]
    assert first.endswith(SUFFIX) and first == tick_lines(without, launched_without, (), (), dry_run=False)[0] + SUFFIX

    written = tick_json(refused)
    assert written["action"] == "LAUNCH" != ERROR and written["failing"] is None
    assert written["refused"] == [RECORDED]
    assert written["reason"] == tick_json(plain)["reason"]  # the line's suffix is not the reason's
    assert "refused" not in tick_json(plain)  # a tick.json without a refusal reads as before
    loaded = load_tick(state_dir(refused) / TICK)
    assert loaded is not None and loaded.refused == (PLUGIN_UPDATE,)


@pytest.mark.parametrize(
    ("claude", "hold", "action"),
    [
        (FakeClaude([bg("a", "busy", "working")]), NO_HOLD, Action.RUNNING),
        (FakeClaude(), HELD, Action.HELD),
    ],
)
def test_s052_10_a_tick_that_reads_no_config_names_no_refusal(
    tmp_path: Path, claude: FakeClaude, hold: Hold, action: Action
) -> None:
    git = checkout(tmp_path / "demo", REFUSED)
    decision, launched = run(git, claude, hold)
    assert decision.action is action and decision.refused == ()
    assert not tick_lines(decision, launched, (), (), dry_run=False)[0].endswith(SUFFIX)
    assert "refused" not in tick_json(git) and tick_json(git)["failing"] is None


def test_s052_10_a_running_tick_on_a_config_with_a_toml_error_keeps_todays_result(tmp_path: Path) -> None:
    git = checkout(tmp_path / "demo", f"{REFUSED}this is not toml\n")
    decision, launched = run(git, FakeClaude([bg("a", "busy", "working")]))
    assert (decision.action, launched, decision.refused) == (Action.RUNNING, None, ())
    assert tick_json(git)["action"] == "RUNNING"


def test_s052_10_a_blocked_session_tick_reads_the_config_and_names_the_refusal(tmp_path: Path) -> None:
    git = checkout(tmp_path / "demo", REFUSED)
    decision, launched = run(git, FakeClaude([bg("a", "idle", "blocked")]))
    assert decision.action is Action.WAITING and decision.refused == (PLUGIN_UPDATE,)
    assert tick_lines(decision, launched, (), (), dry_run=False)[0].endswith(SUFFIX)


def test_s052_10_an_error_tick_after_the_config_read_records_its_refusals(tmp_path: Path) -> None:
    git = checkout(tmp_path / "demo", REFUSED)
    with pytest.raises(ReleaseError, match="--app-key names an App's key"):
        run(git, FakeClaude(), app_key_named=True)  # refused after the config read: no app_id
    written = tick_json(git)
    assert written["action"] == ERROR and written["refused"] == [RECORDED]  # the error is another key's


def test_s052_10_a_tick_json_refusal_must_be_well_formed(tmp_path: Path) -> None:
    path = tmp_path / TICK
    record = TickRecord(AT, "QUIET", "no change", None, None, refused=(PLUGIN_UPDATE,)).record()
    for bad in ({**RECORDED, "key": "plugin_update"}, {"key": "[agents] plugin_update"}, "plugin_update"):
        path.write_text(json.dumps({**record, "refused": [bad]}), encoding="utf-8")
        with pytest.raises(ReleaseError, match="malformed"):
            load_tick(path)


def test_s052_10_status_and_factory_read_a_refused_tick_as_its_decision() -> None:
    """The gate log's line ends with the suffix; the record is still the tick behind it"""
    flight = InFlight((771,), (), (), None, result=LastResult(GateSession("s5"), ItemLine("PRS_OPEN #770"), SINCE))
    reason = f"no change since 2026-10-07T09:00; {flight.line(AT)}"
    record = TickRecord(AT, "QUIET", reason, None, None, None, flight, (PLUGIN_UPDATE,))
    check = gate_line(ticked(record, f"QUIET: {reason}{SUFFIX}", exit_code="0"))
    assert check.value.startswith("quiet: in flight: 1 waits on CI (#771)")
    assert check.ok and check.fixes == ()
