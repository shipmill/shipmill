"""`script chains`' four reads run from `shipmill.commands` (spec 171, S-171-21), and the watch calls their read"""

import inspect
import json

import pytest

from shipmill.commands import script_chains_show, state_watch

from . import chains_out
from .moved_commands import command
from .test_chains_show import GATED, Forge, no_permission

READS = ("show", "impact", "stalled", "path")


def test_s171_21_state_watch_calls_shows_read() -> None:
    for reader in (state_watch.chain_read, state_watch.chain_rows, state_watch.tier_impact):
        assert inspect.signature(reader).parameters["read"].default is script_chains_show.read


def test_s171_21_the_answer_is_one_object_and_a_crash_is_named(capsys: pytest.CaptureFixture[str]) -> None:
    forge = Forge(chains_out)
    forge.issue("o/r#1")
    forge.configs = {"o/r": GATED}
    ran = command(script_chains_show, "o/r#1", gh=chains_out.gh_of(forge, no_permission))
    shown = json.loads(ran.out)
    assert ran.code == 0
    assert {key: shown[key] for key in ("ok", "command", "outcome", "notes")} == {
        "ok": True,
        "command": "script chains show",
        "outcome": "clear",
        "notes": [],
    }
    assert [row["ref"] for row in shown["rows"]] == ["o/r#1"]

    def broken(query: str, variables: object) -> dict[str, object]:
        raise KeyError("pageInfo")

    crashed = command(script_chains_show, "o/r#1", gh=chains_out.ChainGh(broken, forge.config, forge.standing))
    [only] = json.loads(crashed.out)["refusals"]
    assert (crashed.code, only["code"]) == (1, "INTERNAL")
    assert "pageInfo" in only["message"] and "Traceback" in crashed.err
