"""S-173-37: what a tick's records say word for word, and the rules beside them that the tick's own tests fake: the
claims it releases, the grant of a launch's item, and the files and settings it refuses"""

import datetime as dt
import json
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.decision import TickDecision
from shipmill.domain.gate.gate_records import (
    Action,
    NotTaken,
    Running,
    Waits,
)
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.session_state import Dead, Deaths
from shipmill.domain.gate.session_waits import Asked, Waiting
from shipmill.domain.gate.tick_answer import answer
from shipmill.domain.gate.walk_order import order
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.state import StateName
from shipmill.domain.items.step import Step
from shipmill.host.sandbox_grant import Grant
from shipmill.host.session_sandbox import item_granting
from shipmill.ops.claim import release_held
from shipmill.policy.sandbox import GrantKind
from shipmill.refused import agents_load
from shipmill.store.gate_records import TICKS, append, load_tick
from shipmill.store.gate_snapshot import listed_readings
from shipmill.store.session_waits import ask

from .test_claim import GATE, MINE, Claims, said
from .test_claim import NOW as CLAIMED
from .test_claim import claims as claims  # the fixture
from .test_history import LATER, NOW, ends, launch_line, quiet, write_log
from .test_history_session_did import OK, use
from .test_history_session_did import answer as answered
from .test_s173_gate_text import report
from .test_sandbox_grant_labels import AMY, DECLARED, labelled
from .tick_parts import history_step
from .tick_world import issue

REPO = "acme/web"
MINUTE = dt.timedelta(minutes=1)


# proves: S-003-15
def test_s173_37_a_blocked_sessions_record_word_for_word() -> None:
    waiting = Waiting(GateSession("s8"), "a name", NOW, 61, True)
    assert waiting.record() == {
        "session": "s8",
        "name": "a name",
        "since": NOW.isoformat(),
        "waited_minutes": 61,
        "stopped": True,
    }


# proves: S-005-15
def test_s173_37_a_dead_interactive_sessions_record_word_for_word() -> None:
    dead = Dead(GateSession("s0"), None, 4, False, "", Deaths(2, NOW), state="failed")
    assert dead.record() == {
        "session": "s0",
        "log": None,
        "seconds": 4,
        "auth": False,
        "last_line": "",
        "count": 2,
        "since": NOW.isoformat(),
        "state": "failed",
    }


# proves: S-048-16
def test_s173_37_a_stalled_tick_answers_the_session_it_waits_on() -> None:
    running = Running("s1", "ISSUES NEW #3", 95, 61)
    found = answer(report(TickDecision(Action.STALLED, "silent", running=running)), dry_run=False)
    assert found["running"] == {"session": "s1", "item": "ISSUES NEW #3", "minutes": 95, "log_grew": 61}


# proves: S-005-15
def test_s173_37_an_items_wait_is_counted_in_whole_hours_passed(tmp_path: Path) -> None:
    path = tmp_path / "needs-decision.json"
    ask(path, (7,), NOW, False)
    assert ask(path, (7,), NOW + 119 * MINUTE, False) == (Asked(7, NOW, 1),)


def test_2486_sixty_issues_on_the_maintainer_name_five_and_count_the_rest() -> None:
    waits = tuple(Waits(n, StateName("NEEDS_DECISION"), Holder.MAINTAINER, Step.DECIDE) for n in range(100, 160))
    assert NotTaken(NOW, waits).line(NOW) == "waiting: 60 on you (#100, #101, #102, #103, #104, and 55 more)"


# proves: S-046-12
def test_s173_37_a_state_no_tier_names_is_walked_last() -> None:
    unnamed = WatchRow("SOMETHING_NEW", "o/r", "d", True)
    assert order([unnamed, issue(3)]) == [issue(3), unnamed]


def test_2497_a_tick_json_of_a_release_that_waited_for_pypi_still_reads(tmp_path: Path) -> None:
    path = tmp_path / "tick.json"
    kept = {"at": NOW.isoformat(), "action": "PYPI_WAIT", "reason": "waits for PyPI", "fix": None}
    path.write_text(json.dumps(kept | {"failing": None, "running": None, "in_flight": None}), encoding="utf-8")
    found = load_tick(path)
    assert found is not None and (found.action, found.switched) == ("PYPI_WAIT", None)
    assert "switched" not in found.record()


# proves: S-138-3
def test_s173_37_an_ended_sessions_line_names_the_items_its_log_wrote_to(tmp_path: Path) -> None:
    append(tmp_path / TICKS, launch_line("abc", NOW - 30 * MINUTE))
    wrote = use("a", "uvx shipmill gh issue comment 12 --body done")
    write_log(tmp_path, "abc", wrote, answered("a", "posted"), OK, written=NOW)
    record, decision = quiet()
    assert history_step(tmp_path, record, LATER, decision, None, repo=REPO) is None
    [end] = ends(tmp_path)
    assert end["touched"] == [12]


# proves: S-157-2
def test_s173_37_only_the_holders_own_live_claims_are_released(claims: Claims) -> None:
    mine, other = claims.hold(GATE, 30, 5), claims.hold(MINE, 30, 6)
    lapsed = claims.hold(GATE, -30, 8)
    done = release_held(claims.hub, [mine, other, lapsed], GATE, CLAIMED)
    assert not done.beaten and done.reads[1:] == (other, lapsed)
    assert [claims.read(n).claim for n in (5, 6, 8)] == [said(GATE, 0, 5), said(MINE, 30, 6), said(GATE, -30, 8)]


# proves: S-087-25
def test_s173_37_a_launchs_grant_is_read_when_its_sandbox_is_built_and_again_at_the_next() -> None:
    reads, found = labelled(("sandbox:domains", AMY), amy="write"), list[Grant]()
    granting = item_granting({7}, reads, None, found)
    assert granting is not None and reads.asked == []
    assert tuple(granting(DECLARED.grant)) == (GrantKind.DOMAINS,)
    reads.labels[7] = ()
    assert tuple(granting(DECLARED.grant)) == () and [one.kinds for one in found] == [()]


@pytest.mark.parametrize("numbers", [None, set(), {7, 8}], ids=["no subject", "none", "two"])
def test_s087_22_an_item_that_names_no_one_number_reads_no_label(numbers: set[int] | None) -> None:
    reads = labelled(("sandbox:domains", AMY), amy="write")
    assert item_granting(numbers, reads, None, []) is None and reads.asked == []


@pytest.mark.parametrize(
    "text", ["{", '{"triage": []}', '{"flags": [1]}', "[]"], ids=["cut", "readings", "flags", "not an object"]
)
def test_s141_1_a_listing_refuses_a_snapshot_it_cant_read(tmp_path: Path, text: str) -> None:
    path = tmp_path / "snapshot.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ShipmillError) as refused:
        listed_readings(path)
    assert str(path) in str(refused.value)


@pytest.mark.parametrize("table", [f'home = "{REPO}"', f'home = "{REPO.upper()}"', f'repos = ["{REPO}"]'])
def test_s038_3_the_gate_refuses_a_repo_that_names_itself(tmp_path: Path, table: str) -> None:
    path = tmp_path / ".github" / "shipmill.toml"
    path.parent.mkdir()
    path.write_text(f'[agents]\nprompt = "/t"\napp_id = 7\n\n[product]\n{table}\n', encoding="utf-8")
    assert agents_load(tmp_path).app_id == 7  # what repo it is can't be told
    assert agents_load(tmp_path, "acme/api").app_id == 7
    with pytest.raises(ShipmillError, match="a repo never names itself"):
        agents_load(tmp_path, REPO)
