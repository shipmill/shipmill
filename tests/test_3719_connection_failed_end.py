"""#3719: a session that ends because Claude's API can't be reached reads network (D-183), by its result's
api_error or, in a log without the field, by Claude Code's own text; a project's own output never does"""

import json
from pathlib import Path

import pytest

from shipmill.domain.gate.gate_records import End
from shipmill.store.session_log import SessionLog

from .test_gate_ends import INIT
from .test_gate_outside_ends import failed, used

TEXT = "API Error: Can't reach the API server \u2014 check your internet or DNS (ENOTFOUND)"
FAILED: dict[str, object] = {"type": "result", "subtype": "success", "is_error": True, "api_error_status": None}
OTHER = "API Error: the response stopped halfway"


def end(tmp_path: Path, *events: object, stopped: bool = False) -> End | None:
    path = tmp_path / "session.log"
    path.write_text("".join((e if isinstance(e, str) else json.dumps(e)) + "\n" for e in events), encoding="utf-8")
    return SessionLog(path, "a").end(stopped)


@pytest.mark.parametrize(
    "result",
    [
        FAILED | {"api_error": "connection_failed", "result": TEXT},
        FAILED | {"api_error": "connection_failed", "result": OTHER},
        FAILED | {"api_error": "connection_failed"},
        FAILED | {"result": TEXT},
        FAILED | {"result": "API Error: getaddrinfo ENOTFOUND api.anthropic.com"},
        FAILED | {"result": "API Error: Can\u2019t reach the API server"},
    ],
    ids=["both", "field over text", "field alone", "text alone", "enotfound", "curly apostrophe"],
)
def test_an_unreached_api_ends_the_session_network(tmp_path: Path, result: dict[str, object]) -> None:
    assert end(tmp_path, INIT, result) is End.NETWORK


@pytest.mark.parametrize("more", [{}, {"api_error": None}, {"api_error": "server_error"}])
def test_any_other_failed_result_still_ends_error(tmp_path: Path, more: dict[str, object]) -> None:
    assert end(tmp_path, INIT, FAILED | {"result": OTHER} | more) is End.ERROR


def test_an_ok_result_that_names_the_failure_ends_ok(tmp_path: Path) -> None:
    done = {"type": "result", "subtype": "success", "is_error": False, "result": f"Fixed: {TEXT}"}
    assert end(tmp_path, INIT, done) is End.OK


def test_a_commands_enotfound_is_the_projects(tmp_path: Path) -> None:
    tests = (used("Bash", "npm test"), failed("Error: getaddrinfo ENOTFOUND db.local"))
    assert end(tmp_path, INIT, *tests, FAILED | {"result": OTHER}) is End.ERROR


def test_a_stalled_session_stopped_by_a_tick_ends_error(tmp_path: Path) -> None:
    assert end(tmp_path, INIT, FAILED | {"api_error": "connection_failed"}, stopped=True) is End.ERROR
