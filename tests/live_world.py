"""A gate with two sessions in gate.json (spec 116), and the logs that end one"""

import dataclasses
import uuid

from shipmill.domain.gate.credential_pause import LOGIN
from shipmill.domain.gate.gate_records import End
from shipmill.domain.gate.launch import Launch, Launches
from shipmill.host.git import Git, state_dir
from shipmill.policy.agents import AgentsConfig, Mode
from shipmill.store.launches import RECORD, save_launches

from .test_gate_ended_hands import ENDS
from .test_gate_ends import INIT, OK
from .test_gate_live_launches import NEWEST, OTHER, launch
from .test_gate_outside_ends import DISK_FULL, GH_LIMIT

FIRST = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
WORKING = ENDS[End.OK][:1]  # a log a running session wrote: its init alone
LIMIT_ENDS = {
    End.LIMIT: ENDS[End.LIMIT],
    End.AUTH: ENDS[End.AUTH],
    End.GITHUB_LIMIT: (INIT, GH_LIMIT, OK),
    End.DISK: (INIT, DISK_FULL, OK),
}


def agents(max_sessions: int) -> AgentsConfig:
    return AgentsConfig(
        prompt="/t", prs=False, retry_hours=24, mode=Mode.HEADLESS, max_sessions=max_sessions, claim_minutes=60
    )


def on_login(session: Launch) -> Launch:
    """The launch, run with the host's login, the credential a gate with no token file uses"""
    return dataclasses.replace(session, credential=LOGIN)


def two_live(git: Git, *, newest: Launch | None = None, other: Launch | None = None) -> tuple[Launch, Launch]:
    """gate.json with NEWEST as its newest launch and OTHER in live, both run with the login"""
    first = on_login(newest or launch(NEWEST, "NEW #842"))
    second = on_login(other or launch(OTHER, "NEW #900"))
    save_launches(state_dir(git) / RECORD, Launches(first, (second,)))
    return first, second
