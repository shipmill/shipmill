"""Spec 169, slice 21 (S-169-32): `script fleet report`, `queue` and `overview` run from `commands/`, each
refusal an `ops.Refused` (O-6), and one repo's failure stays that repo's"""

import importlib.util
import json
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill import commands, script_commands
from shipmill.commands import script_fleet_overview, script_fleet_queue, script_fleet_report

from . import source_tree, watch_out
from .moved_commands import Ran, command, ran
from .test_fleet_queue import BOT, FLEET, NOW, FakeGh, ago, asked, child, watch_row

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "github-ship-watch" / "scripts" / "fleet.py"
MODULES = {"report": script_fleet_report, "queue": script_fleet_queue, "overview": script_fleet_overview}
STALE = watch_out.whole('[agents]\nprompt = "/t"\nnotify = true\n')  # a key the strict reader refuses


def fleet(tmp_path: Path, text: str = FLEET) -> str:
    path = tmp_path / "fleet.toml"
    path.write_text(text, encoding="utf-8")
    return str(path)


def answered(module: ModuleType, path: str, fake: FakeGh, *words: str) -> tuple[int, dict[str, Any]]:
    done = command(module, "--fleet", path, *words, execute=fake, clock=lambda: NOW)
    found: dict[str, Any] = json.loads(done.out)
    return done.code, found


def no_run(cmd: Sequence[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    raise AssertionError(f"ran {cmd}")


def refusal(done: Ran) -> tuple[str, str]:
    """The code and the message of the one refusal a command printed, exit 2"""
    found = json.loads(done.out)
    assert (done.code, found["ok"], done.err) == (2, False, "")
    [only] = found["refusals"]
    return only["code"], only["message"]


def two_questions(**given: Any) -> FakeGh:
    return FakeGh(
        watch={"o/r": [watch_row("NEEDS_DECISION", "o/r", "#1")], "o/s": [watch_row("NEEDS_DECISION", "o/s", "#2")]},
        github={"o/r": {1: asked(1, "Fine", ago(hours=1))}, "o/s": {2: asked(2, "Unread", ago(hours=2))}},
        **given,
    )


def test_s169_32_script_fleet_runs_from_commands_and_the_old_module_is_gone() -> None:
    for word in MODULES:
        found = commands.find(["script", "fleet", word, "--fleet", "fleet.toml"])
        assert found is not None and found.module == f"script_fleet_{word}"
        assert f"  script fleet {word} " in ran("script", "fleet", "--help").out
    assert "fleet" not in script_commands.COMMANDS[script_commands.SCRIPT]
    assert "fleet" not in script_commands.MOVED[script_commands.SCRIPT]
    assert not (source_tree.SRC / "scripts" / "fleet.py").exists()


@pytest.mark.parametrize("word", MODULES)
def test_s169_32_a_fleet_file_that_cant_be_read_is_refused_before_any_run(word: str, tmp_path: Path) -> None:
    for text, problem in (("", "no [[repos]]"), ('[[repos]]\nrepo = "o"\n', "is not in owner/name form")):
        path = fleet(tmp_path, text)
        code, message = refusal(command(MODULES[word], "--fleet", path, execute=no_run))
        assert code == "BAD_ARGUMENTS" and message.startswith(f"{path}: ") and problem in message
    missing = str(tmp_path / "absent.toml")
    assert refusal(command(MODULES[word], "--fleet", missing, execute=no_run)) == (
        "BAD_ARGUMENTS",
        f"{missing}: no such fleet file",
    )


@pytest.mark.parametrize("word", ["queue", "overview"])
def test_s169_32_a_login_that_is_none_is_refused_before_any_clone(word: str, tmp_path: Path) -> None:
    path = fleet(tmp_path)
    for flag in ("--login", "--bot-login"):
        code, message = refusal(command(MODULES[word], "--fleet", path, flag, "not a login", execute=no_run))
        assert code == "BAD_ARGUMENTS" and "GitHub login" in message

    def signed_out(cmd: Sequence[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        assert list(cmd[:3]) == ["gh", "api", "user"]
        return subprocess.CompletedProcess(list(cmd), 4, "", "HTTP 401\nmore")

    done = command(MODULES[word], "--fleet", path, execute=signed_out)
    assert refusal(done) == ("FAILED", "gh api user: HTTP 401")


def test_s169_32_a_config_the_strict_reader_refuses_is_its_own_repos_error(tmp_path: Path) -> None:
    """The maintainer's decision on #3375: that repo gets a REPO_ERROR and the run exits 2, the others as usual"""
    fake = two_questions(configs={"o/s": STALE})
    code, found = answered(script_fleet_queue, fleet(tmp_path), fake, "--bot-login", BOT)
    assert (code, found["ok"], found["outcome"]) == (2, True, "failed")
    assert [item["number"] for item in found["items"]] == [1]
    [failed] = found["errors"]
    assert (failed["repo"], failed["step"]) == ("o/s", ".github/shipmill.toml") and "notify" in failed["error"]


def test_s169_32_the_overview_is_the_two_commands_answers_on_one_clone_per_repo(tmp_path: Path) -> None:
    path, fake = fleet(tmp_path), two_questions()
    code, both = answered(script_fleet_overview, path, fake, "--bot-login", BOT)
    assert (code, both["outcome"]) == (1, "action")
    assert (1, both["report"]) == answered(script_fleet_report, path, two_questions())
    assert (1, both["queue"]) == answered(script_fleet_queue, path, two_questions(), "--bot-login", BOT)
    assert sorted(cmd[3] for cmd in fake.calls if cmd[:3] == ["gh", "repo", "clone"]) == ["o/r", "o/s"]


def test_s169_32_text_is_the_table_and_json_the_object(tmp_path: Path) -> None:
    path = fleet(tmp_path)

    def printed(*words: str, tty: bool = False) -> str:
        return command(
            script_fleet_queue,
            "--fleet",
            path,
            "--bot-login",
            BOT,
            *words,
            tty=tty,
            execute=two_questions(),
            clock=lambda: NOW,
        ).out

    assert json.loads(printed())["command"] == "script fleet queue"
    assert printed("--text").splitlines()[0].startswith("o/s QUESTION      #2     answer the needs-decision question: ")
    assert printed(tty=True).startswith("o/s QUESTION ")


def test_s169_32_the_script_runs_the_command_and_holds_no_names(tmp_path: Path) -> None:
    missing = str(tmp_path / "absent.toml")
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "report", "--fleet", missing], capture_output=True, text=True, check=False
    )
    assert refusal(Ran(done.returncode, done.stdout, done.stderr))[0] == "BAD_ARGUMENTS"
    spec = importlib.util.spec_from_file_location("shipmill_test_fleet_by_path", SCRIPT)
    assert spec is not None and spec.loader is not None
    loaded = importlib.util.module_from_spec(spec)
    with pytest.raises(ImportError, match="holds no names"):
        spec.loader.exec_module(loaded)


def test_s169_32_measures_two_repos_dont_share_are_a_dash_in_the_table(tmp_path: Path) -> None:
    """Repos on different shipmill versions may measure different things: the table still prints"""

    def measured(*names: str) -> str:
        measures = [{"measure": name, "text": f"{name} text"} for name in names]
        return json.dumps({"end": NOW.isoformat(), "days": 30, "measures": measures})

    def execute(cmd: Sequence[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        step, args = child(cmd)
        if step == "metrics.py":
            out = measured("Lead time") if args[0] == "o/r" else measured("Lead time", "New one")
            return subprocess.CompletedProcess(list(cmd), 0, out, "")
        return fake(cmd, cwd)

    fake = FakeGh()
    done = command(
        script_fleet_report, "--fleet", fleet(tmp_path), "--metrics", "--text", execute=execute, clock=lambda: NOW
    )
    assert done.code == 0, done
    assert done.out.splitlines()[-3:] == [
        "Measure   o/r            o/s",
        "Lead time Lead time text Lead time text",
        "New one   -              New one text",
    ]
