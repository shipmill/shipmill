"""S-173-25: `shipmill gate` as launchd and a person run it, a process of its own in a `World`: what each flag
exits with, prints and writes, what a dry run leaves alone, and what a session is given. `holds` names the old
whole-tick cases each test holds"""

import json
import os
import pty
import shlex
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands import Found, entry
from shipmill.commands.gate import Facts, version_of
from shipmill.domain.gate.credential import TOKEN_DEFAULT, TOKEN_PREFIX
from shipmill.domain.gate.session_launch import HEADLESS_REFUSED, SANDBOX_REFUSED
from shipmill.domain.items.item_rules import RulesFailed
from shipmill.policy.requires import running

from .gate_wiring import wiring
from .gate_world import CONFIG, HERE, NEW, REPO, World, answers, git
from .old_cases import holds

INTERACTIVE = CONFIG.replace('mode = "headless"', 'mode = "interactive"')
# what the host's own request budget keeps of a dry run's reads, and uv's cache; everything else is the tick's
OF_THE_HOST = ("state/shipmill/host/", "checkout/.git/shipmill/budget-bin/", "home/.cache/uv/")


def written(world: World) -> dict[str, bytes]:
    return {path: text for path, text in world.files().items() if not path.startswith(OF_THE_HOST)}


def acted(world: World) -> list[str]:
    """What the tick had claude do, other than say how it is"""
    return [words[0] for words in world.calls("claude") if words[0] in ("-p", "--bg", "stop")]


def held(world: World) -> World:
    world.answer(answers(git(world.checkout, "rev-parse", "HEAD"), held=True))
    return world


def on_a_terminal(world: World, *args: str) -> tuple[int, str]:
    """The exit code and the stdout of a tick whose stdout is a terminal"""
    ours, its = pty.openpty()
    cmd = [*HERE, "--repo", str(world.checkout), "gate", REPO, *args]
    with subprocess.Popen(cmd, stdout=its, stderr=subprocess.DEVNULL, env=world.env | {"TERM": "xterm"}) as ran:
        os.close(its)
        out = b""
        try:
            while read := os.read(ours, 65536):
                out += read
        except OSError:  # Linux's end of a terminal nobody writes to
            pass
    os.close(ours)
    return ran.returncode, out.decode().replace("\r\n", "\n")


# -- a dry run


@holds(
    "test_gate_config_once::test_2502_a_dry_run",
    "test_gate_plugin::test_s031_17_a_dry_run",
    "test_gate_precheck::test_s103_8_a_dry_run",
    "test_gate_snapshot::test_s103_12_a_dry_run",
)
@pytest.mark.parametrize(
    ("flags", "first"),
    [
        ((), "LAUNCH: ISSUES UNREAD acme/web"),
        (("--sweep",), "LAUNCH: ISSUES UNREAD acme/web"),
        (("--refresh", "--every", "15"), "LAUNCH: ISSUES UNREAD acme/web"),  # as an old launchd job passes them
        (("--walk",), "LAUNCH: ISSUES UNREAD acme/web"),
        (("--walk", "--view", "tier"), "LAUNCH: ISSUES UNREAD acme/web"),
    ],
)
def test_s173_25_a_dry_run_tells_the_launch_and_writes_and_starts_nothing(
    tmp_path: Path, flags: tuple[str, ...], first: str
) -> None:
    world = World.made(tmp_path)
    before = written(world)
    ran = world.gate("--dry-run", *flags)
    assert (ran.returncode, ran.stderr) == (0, "")
    assert ran.stdout.splitlines()[0].split(" ", 1)[1].startswith(first) and f"UNREAD #{NEW}" in ran.stdout
    assert written(world) == before and acted(world) == []
    assert world.calls("unknown") == []


@holds("test_gate_precheck::test_2200_a_dry_run")
def test_s173_25_a_dry_run_a_preflight_stopped_writes_nothing(tmp_path: Path) -> None:
    """`claude` lists no plugin, so a session would run without the hooks"""
    world = World.made(tmp_path)
    world.program("claude", 'case "$1" in auth) echo \'{"loggedIn": true}\';; *) echo "[]";; esac')
    before = written(world)
    ran = world.gate("--dry-run")
    assert "HOOKS_FAILED: " in ran.stdout and ran.returncode == 2
    assert written(world) == before


@holds("test_gate_in_flight::test_s048_24_a_dry_run")
def test_s173_25_a_dry_run_after_a_session_ended_says_so_and_writes_nothing(tmp_path: Path) -> None:
    world = World.made(tmp_path)
    launched(world)
    [log] = (world.state / "sessions").glob("*.log")
    world.end()
    world.until(lambda: '"result"' in log.read_text(encoding="utf-8"))
    before = written(world)
    ran = world.gate("--dry-run")
    assert (ran.returncode, ran.stderr) == (0, "") and "session ended" in ran.stdout
    assert written(world) == before and not (world.state / "last-result.json").exists()


# -- a session whose log went silent


def launched(world: World) -> dict[str, Any]:
    ran = world.gate()
    assert (ran.returncode, ran.stderr) == (0, ""), ran.stderr
    return record(world)


def record(world: World) -> dict[str, Any]:
    found: dict[str, Any] = json.loads((world.state / "gate.json").read_text(encoding="utf-8"))
    return found


def alive(pid: int) -> bool:
    ran = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, check=False)
    return ran.returncode == 0 and not ran.stdout.startswith("Z")


@holds("test_gate_stalled::test_s048_20_a_dry_run", "test_gate_stalled::test_s048_20_a_real")
def test_s173_25_a_dry_run_leaves_a_silent_session_which_a_real_tick_stops(tmp_path: Path) -> None:
    """The command gives a real tick its way to stop one, so no tick says it lacks it"""
    world = World.made(tmp_path)
    kept = launched(world)
    pid, log = int(kept["pid"]), world.state / "sessions" / f"{kept['session']}.log"
    long_ago = log.stat().st_mtime - 3 * 3600
    kept["at"] = "2026-12-01T00:00:00+00:00"
    (world.state / "gate.json").write_text(json.dumps(kept), encoding="utf-8")
    os.utime(log, (long_ago, long_ago))
    before = written(world)

    dry = world.gate("--dry-run")
    assert "STALLED: " in dry.stdout and "would stop it" in dry.stdout and dry.returncode == 0
    assert alive(pid) and written(world) == before

    real = world.gate()
    assert "STALLED: " in real.stdout and (real.returncode, real.stderr) == (0, "")
    world.until(lambda: not alive(pid))
    assert record(world)["stopped"]


# -- arguments that are refused


LISTED = {"id": "old", "name": f"shipmill {REPO} x", "kind": "background"}


@holds("test_gate_headless::test_s005_5", "test_sandbox_launch::test_s087_12")
@pytest.mark.parametrize(
    ("flags", "says"),
    [
        *(((f"--claude-arg={arg}",), f"--claude-arg {arg} is refused with [agents] mode") for arg in HEADLESS_REFUSED),
        (("--claude-arg=--permission-mode=auto",), "--claude-arg --permission-mode is refused with [agents] mode"),
        *((("--sandbox", f"--claude-arg={a}"), f"--claude-arg {a} is refused with --sandbox") for a in SANDBOX_REFUSED),
        (("--view", "tier"), "--view orders the listing of `gate --dry-run --walk` alone"),
        (("--every", "4"), "--every must be 5..1440 minutes"),
        (("--anthropic-api-key", "a", "--claude-token", "b"), "not allowed with argument"),
        (("--nope",), "--nope"),
    ],
)  # fmt: skip
def test_s173_25_a_refused_argument_exits_2_and_stops_and_starts_nothing(
    tmp_path: Path, flags: tuple[str, ...], says: str
) -> None:
    world = World.made(tmp_path)
    world.live([LISTED | {"status": "idle", "state": "blocked", "cwd": str(world.checkout)}])
    ran = world.gate(*flags)
    assert (ran.returncode, ran.stdout) == (2, "") and says in ran.stderr
    assert acted(world) == [] and not (world.state / "gate.json").exists()


# -- exits and streams, on a terminal and off one


@pytest.mark.parametrize("flags", [(), ("--json",)])
def test_s173_25_a_tick_prints_the_same_on_a_terminal_and_off_one(tmp_path: Path, flags: tuple[str, ...]) -> None:
    """A held repo: a tick that reads little and writes no time but its own"""
    world = held(World.made(tmp_path))
    piped = world.gate("--dry-run", *flags)
    code, shown = on_a_terminal(world, "--dry-run", *flags)
    assert (piped.returncode, piped.stderr) == (0, "") and code == 0
    if flags:
        assert json.loads(piped.stdout)["action"] == json.loads(shown)["action"] == "HELD"
        assert "\x1b" not in shown and list(json.loads(shown)) == list(json.loads(piped.stdout))
    else:
        assert [line.split(" ", 1)[1:] for line in shown.splitlines()] == [
            line.split(" ", 1)[1:] for line in piped.stdout.splitlines()
        ]
        assert " HELD: " in shown


@pytest.mark.parametrize("flags", [(), ("--json",)])
def test_s173_25_a_failed_read_exits_2_with_its_line_on_stderr_and_records_the_error(
    tmp_path: Path, flags: tuple[str, ...]
) -> None:
    world = World.made(tmp_path)
    world.answer({})
    ran = world.gate(*flags)
    assert (ran.returncode, ran.stdout) == (2, "") and ran.stderr.startswith("shipmill: ")
    tick = json.loads((world.state / "tick.json").read_text(encoding="utf-8"))
    assert tick["action"] == "ERROR" and tick["fix"] and tick["failing"]["count"] == 1


def test_s173_25_rules_that_cant_be_read_print_as_before(capsys: pytest.CaptureFixture[str]) -> None:
    class Command:
        HELP = "x"
        ERRORS_AS_LINES = True

        @staticmethod
        def run(rest: Sequence[str]) -> Any:
            raise RulesFailed("the rules of acme/web can't be read")

    found = Found(("gate",), "gate", ())
    assert entry.execute(found, sys.stdout, sys.stderr, lambda name: Command) == 2
    said = capsys.readouterr()
    assert (said.out, said.err) == ("", "error: the rules of acme/web can't be read\n")


# -- what a session is given


@holds("test_gate_token::test_s035_11", "test_gate_api_key::test_s100_10", "test_gate_app::test_s093")
def test_s173_25_only_the_session_is_given_the_credential(tmp_path: Path) -> None:
    """`claude agents` and `plugin` and every `gh` run in the gate's own environment, which never holds it; `claude auth
    status`, which asks whether a session could sign in with it, is given it as the session is (spec 048).
    A key takes the same way as the token (`test_s173_gate_given.py`)"""
    world = World.made(tmp_path)
    token = tmp_path / "home" / TOKEN_DEFAULT
    token.parent.mkdir(parents=True)
    token.write_text(f"{TOKEN_PREFIX}01-made-up", encoding="utf-8")
    token.chmod(0o600)
    launched(world)
    world.until(lambda: any(words[0].startswith("-p") for words in world.calls("given")))
    given = {words[0].split()[0]: words[1:] for words in world.calls("given")}
    held = {name for name, secrets in given.items() if secrets == ["CLAUDE_CODE_OAUTH_TOKEN"]}
    assert held == {"-p", "auth"} and all(given[name] == [] for name in given.keys() - held)
    assert {words[0].split()[0] for words in world.calls("given")} >= {"gh", "agents", "plugin", "-p"}


def prompt(world: World) -> str:
    [started] = [words for words in world.calls("claude") if words[0] in ("-p", "--bg")]
    return started[-1]


@holds(
    "test_gate_snapshot::test_s103_23",
    "test_gate_snapshot::test_s103_24",
    "test_gate_prompt_paths::test_2219_an_install",
)
def test_s173_25_the_line_of_the_prompt_run_as_written_reads_the_snapshot(tmp_path: Path) -> None:
    world = World.made(tmp_path)
    launched(world)
    line = next(line for line in prompt(world).splitlines() if line.startswith("Run uvx "))
    words = shlex.split(line.removeprefix("Run ").partition(" for the details")[0])
    assert words[:4] == ["uvx", f"shipmill=={running()}", "state", "watch"]
    cmd = [*HERE, *words[2:]]  # the release it pins is this checkout
    ran = subprocess.run(cmd, capture_output=True, text=True, env=world.env, cwd=world.checkout, check=False)
    assert ran.returncode != 2 and "read from the gate's snapshot of " in ran.stdout + ran.stderr, ran.stderr
    assert "snapshot not used" not in ran.stderr


@holds("test_gate_prompt_paths::test_2219_the_interactive", "test_gate_prompt_paths::test_2219_an_interactive")
def test_s173_25_an_interactive_session_gets_no_headless_advice(tmp_path: Path) -> None:
    world = World.made(tmp_path, INTERACTIVE + '\n[product]\nhome = "acme/home"\n')
    ran = world.gate()
    assert (ran.returncode, ran.stderr) == (0, "") and acted(world) == ["--bg"]
    assert not any(word in prompt(world) for word in ("mkdir", "Monitor", "--product"))


APP = '[agents]\nprompt = "/t"\napp_id = 1\n'
PRODUCT = '\n[product]\nhome = "acme/home"\n'


@holds(
    "test_gate_prompt_paths::test_2219_in_a",
    "test_gate_prompt_paths::test_2219_with_no",
    "test_gate_prompt_paths::test_2219_outside",
    "test_gate_prompt_paths::test_2219_a_component",
)
@pytest.mark.parametrize(
    ("config", "named"),
    [
        (APP + PRODUCT, True),
        (APP + '\n[product]\nrepos = ["acme/api"]\n', True),
        ('[agents]\nprompt = "/t"\n' + PRODUCT, False),  # without an App `shipmill gh --product` exits 2 (D-84)
        (APP, False),
    ],
)
def test_s173_25_only_a_products_repo_with_an_app_names_gh_product(tmp_path: Path, config: str, named: bool) -> None:
    world = World.made(tmp_path, config)
    found = Facts(wiring(world.checkout, REPO).tick(None)).product_gh(None)
    assert version_of(None) is None  # no install read: the gate's own version
    assert found == (f"uvx shipmill=={running()} gh --product" if named else None)


# -- a key the config no longer takes


REFUSED = CONFIG + "plugin_update = true\n"


@holds("test_gate_refused::test_s052_10_a_")
def test_s173_25_a_refused_key_changes_the_ticks_words_and_not_what_it_does(tmp_path: Path) -> None:
    """In the checkout alone: from origin's default branch the walk's own scripts refuse to read it"""
    plain, refused = World.made(tmp_path / "a"), World.made(tmp_path / "b")
    (refused.checkout / ".github" / "shipmill.toml").write_text(REFUSED, encoding="utf-8")
    for world in (plain, refused):
        ran = world.gate()
        assert (ran.returncode, "plugin_update was removed" in ran.stderr) == (0, world is refused), ran.stderr
    ticks = [json.loads((w.state / "tick.json").read_text(encoding="utf-8")) for w in (plain, refused)]
    assert "refused" not in ticks[0] and [one["key"] for one in ticks[1]["refused"]] == ["[agents] plugin_update"]
    assert ticks[0]["action"] == ticks[1]["action"] == "LAUNCH" and ticks[0]["reason"] == ticks[1]["reason"]
    told = [prompt(w).replace(str(w.root), "ROOT") for w in (plain, refused)]
    assert told[0].split("(from code)")[1] == told[1].split("(from code)")[1]


def test_s173_25_a_tick_that_ends_on_a_busy_session_names_the_refused_key_too(tmp_path: Path) -> None:
    """The command reads the config before its first step, so every tick's line says it, and stderr once"""
    world = World.made(tmp_path, REFUSED)
    world.live([LISTED | {"status": "busy", "state": "working", "cwd": str(world.checkout)}])
    ran = world.gate()
    assert ran.returncode == 0 and ran.stderr.count("plugin_update") == 1
    [line] = [line for line in ran.stdout.splitlines() if " RUNNING: " in line]
    assert line.endswith("; refused: [agents] plugin_update (spec 031)")
