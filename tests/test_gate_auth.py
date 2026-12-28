"""#500: the gate asks whether Claude Code can authenticate before a launch, and a session that
ended dead doesn't count toward retry_hours. Never the real claude: a fake runner answers
`claude auth status --json`, and gate.json and the session logs are written by hand"""

import json
import subprocess
import uuid
from dataclasses import dataclass, field

import pytest

from shipmill.commands._doctor.session_rows import auth_row
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.credential import ClaudeAuth, Token
from shipmill.domain.gate.launch import Launch, Process
from shipmill.host.claude import COMMAND, claude_auth
from shipmill.host.git import Git, state_dir
from shipmill.store.launches import RECORD, load_launch

from .test_gate import NOW
from .test_gate_headless import STARTED, checkout

__all__ = ["checkout"]  # the fixture, imported for the tests below

FIRST = uuid.UUID("11111111-1111-4111-8111-111111111111")
LOGGED_OUT = ClaudeAuth("claude auth status says not logged in")


def done(code: int, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(COMMAND, code, stdout, stderr)


@dataclass
class FakeAuth:
    """`claude auth status --json`, answered from a list, one answer per call"""

    answers: list[ClaudeAuth]
    asked: int = 0
    tokens: list[Token | None] = field(default_factory=list)  # the token each call was given (spec 035)

    def __call__(self, token: Token | None) -> ClaudeAuth:
        self.asked += 1
        self.tokens.append(token)
        return self.answers.pop(0)


# the preflight's reading of `claude auth status --json`


def test_claude_missing_is_a_problem_doctor_only_warns_about() -> None:
    def missing(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError(cmd[0])

    for found in (claude_auth(missing), claude_auth(missing, None)):
        assert (found.missing, auth_row(found).status) == (True, "WARN")


def test_doctor_passes_a_login_and_fails_a_lost_one_with_the_fix() -> None:
    asked: list[list[str]] = []

    def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        asked.append(cmd)
        return done(0, '{"loggedIn": true}')

    assert auth_row(claude_auth(run, "/bin/claude")).status == "PASS"
    assert asked == [["/bin/claude", "auth", "status", "--json"]]
    failed = auth_row(LOGGED_OUT)
    assert (failed.status, failed.name, failed.detail) == (
        "FAIL",
        "claude auth",
        "claude auth status says not logged in: claude auth login",
    )


# point 1: the preflight


# point 2: a dead session isn't an attempt


# point 2 for an interactive session: `claude agents` shows how it ended, as it leaves no log


def test_a_gate_json_from_before_500_still_reads(checkout: Git) -> None:
    path = state_dir(checkout) / RECORD
    path.parent.mkdir(parents=True)
    old = {"fingerprint": "f", "session": str(FIRST), "at": NOW.isoformat(), "mode": "headless", "pid": 7}
    path.write_text(json.dumps({**old, "started": STARTED}), encoding="utf-8")
    assert load_launch(path) == Launch("f", str(FIRST), NOW, Process(7, STARTED))


@pytest.mark.parametrize("dead", [[], {"count": 1}, {"count": 0, "since": NOW.isoformat()}, {"count": 1, "since": "x"}])
def test_a_malformed_dead_record_is_refused(checkout: Git, dead: object) -> None:
    path = state_dir(checkout) / RECORD
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"fingerprint": "f", "session": "s1", "at": NOW.isoformat(), "dead": dead}))
    with pytest.raises(ShipmillError, match="is malformed"):
        load_launch(path)
