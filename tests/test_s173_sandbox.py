"""S-173-6: the sandbox's settings and the grants read from labels are built in `host`, and equal the
last release's for each case of `tests/sandbox_cases.py`"""

import json
from pathlib import Path

import pytest

from shipmill.commands.gate import STATE_FILES
from shipmill.host.sandbox_grant import granted
from shipmill.policy.sandbox import GrantKind, SandboxConfig

from . import sandbox_cases

SRC = Path(__file__).resolve().parents[1] / "src" / "shipmill"
RELEASE = Path(__file__).parent / "fixtures" / "sandbox"


# proves: S-173-6
def test_s173_6_each_case_answers_as_the_last_release(tmp_path: Path) -> None:
    released = json.loads((RELEASE / "release.json").read_text(encoding="utf-8"))
    found = sandbox_cases.cases(sandbox_cases.current(), tmp_path)
    assert found.keys() == released.keys()
    for group, answers in released.items():
        got = found[group]
        assert isinstance(got, dict) and got.keys() == answers.keys(), group
        assert [name for name in answers if got[name] != answers[name]] == [], group


# proves: S-173-6
def test_s173_6_a_session_is_denied_every_state_file_the_last_release_denied() -> None:
    assert set((RELEASE / "state_files.txt").read_text(encoding="utf-8").split()) <= set(STATE_FILES)


# proves: S-173-6
@pytest.mark.parametrize("name", ["sandbox.py", "sandbox_grant.py"])
def test_s173_6_the_sandbox_is_in_host_and_no_old_module_is_left(name: str) -> None:
    assert (SRC / "host" / name).is_file() and not (SRC / name).exists()


# proves: S-173-6
def test_s173_6_a_refused_label_takes_nothing_from_the_granted_one_beside_it() -> None:
    table, _ = SandboxConfig.parse({"grant": sandbox_cases.GRANT}, "[agents]")
    pairs = (("sandbox:domains", sandbox_cases.AMY, True), ("sandbox:write", sandbox_cases.BOT, True))
    found = granted(7, table.grant, sandbox_cases.Reads(("sandbox:domains", "sandbox:write"), pairs, "write"))
    assert found.kinds == (GrantKind.DOMAINS,)
    assert found.lines == (
        "sandbox grant #7: domains by @amy",
        f"sandbox grant refused: sandbox:write by @{sandbox_cases.BOT.login}",
    )
