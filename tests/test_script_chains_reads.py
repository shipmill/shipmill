"""`script chains`' four reads run from `shipmill.commands` (spec 171, S-171-21), and the watch calls their read"""

import inspect
import json

import pytest

from shipmill import cli, commands
from shipmill.commands import entry, script_chains_show, state_watch
from shipmill.scripts import chains

from . import chains_out
from .moved_commands import command
from .test_chains_show import GATED, Forge, no_permission

READS = ("show", "impact", "stalled", "path")


@pytest.mark.parametrize("name", READS)
def test_s171_21_each_read_runs_from_commands_and_the_old_module_knows_none(
    name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    found = commands.find(["script", "chains", name, "o/r#1"])
    assert found is not None and found.words == ("script", "chains", name)
    with pytest.raises(SystemExit) as refused:
        chains.main([name, "o/r#1"])
    assert refused.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["link", "unlink"])
def test_s171_21_the_writes_stay_with_the_old_module(name: str) -> None:
    assert commands.find(["script", "chains", name, "o/r#1"]) is None


def test_s171_21_the_help_lists_the_writes_and_the_reads(capsys: pytest.CaptureFixture[str]) -> None:
    assert entry.route(["script", "chains", "--help"], cli.main, cli.knows) == 0
    shown = capsys.readouterr().out
    assert "{link,unlink}" in shown
    assert all(f"script chains {name} " in shown for name in READS)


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
