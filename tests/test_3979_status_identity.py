"""Issue 3979, D-98: the github app check `status` and `factory` read (S-009-5, S-011-14)
reads `[agents] identity` where the gate has no App, as the watch's GATE_NO_APP row does: "host" is
the owner's finished choice and no step, "none" is a step whose fix names the identity choice, and
no recorded identity still waits for an App, word for word as before"""

import dataclasses
import json

import pytest

from shipmill.commands._state_setup.config_rows import NO_WRITE
from shipmill.domain.gate.watch_host import gate_app_rows
from shipmill.ops.host_checks import github_app_check
from shipmill.ops.status_report import report
from shipmill.policy.agents import WriteAs
from shipmill.policy.gate_job import Gate
from tests.status_said import steps
from tests.test_status_picture import AGENTS, REPO, checked, facts, gate

NO_APP_WHY = "the gate has no App: sessions write as your gh login"
NO_APP_FIX = "shipmill app-create, then set app_id under [agents] in .github/shipmill.toml (shipmill-setup's App step)"


def chose(identity: WriteAs) -> Gate:
    return gate(agents=dataclasses.replace(AGENTS, app_id=None, identity=identity), app=None)


def test_s009_5_identity_host_is_no_step_and_says_whom_sessions_write_as() -> None:
    found = facts(gate=chose(WriteAs.HOST))
    assert '  github app     none: identity = "host", sessions write as the host\'s gh login' in checked(found)
    assert steps(report(found)) == []
    assert report(found).machinery.ok


def test_s011_14_identity_none_is_a_step_whose_fix_names_the_identity_choice() -> None:
    found = facts(gate=chose(WriteAs.NONE))
    ((action, about, step),) = steps(report(found))
    assert (action, about) == ("do", 'identity = "none": the gate\'s sessions stop at their first write')
    assert step.startswith("remove the [agents] prompt")
    assert 'identity = "host"' in step
    assert "set app_id under [agents]" not in step


def test_s009_5_no_recorded_identity_still_waits_for_an_app() -> None:
    found = facts(gate=chose(WriteAs.APP))
    assert steps(report(found)) == [("do", NO_APP_WHY, NO_APP_FIX)]
    assert "  github app     not active" in checked(found)


def test_an_app_id_is_still_active() -> None:
    found = facts()
    assert "  github app     active" in checked(found)
    assert steps(report(found)) == []


@pytest.mark.parametrize("identity", list(WriteAs))
def test_the_check_and_the_watch_agree(identity: WriteAs) -> None:
    watched = gate_app_rows({"prompt": '"/t"', "identity": json.dumps(identity.value)})
    assert github_app_check(chose(identity), REPO, "shipmill").ok is (watched == [])


def test_status_factory_setup_and_the_watch_give_one_fix_for_identity_none() -> None:
    (row,) = gate_app_rows({"prompt": '"/t"', "identity": '"none"'})
    (fix,) = github_app_check(chose(WriteAs.NONE), REPO, "shipmill").fixes
    assert row.fix == fix
    assert NO_WRITE.endswith(f"; {fix}")
