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
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from shipmill.commands import Found, entry
from shipmill.commands.gate import STATE_FILES, Facts, Pauses, Preflights, Writes, version_of
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import Identity
from shipmill.domain.gate.credential import KEY_PREFIX, TOKEN_DEFAULT, TOKEN_PREFIX
from shipmill.domain.gate.proposed import WriteRun, WriteRuns
from shipmill.domain.gate.session_launch import HEADLESS_DENIED, HEADLESS_REFUSED, HEADLESS_TOOLS, SANDBOX_REFUSED
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.item_rules import RulesFailed
from shipmill.domain.items.kind import Kind
from shipmill.domain.reference import ItemRef
from shipmill.domain.release.version import Version
from shipmill.host.origin_head import state_folder
from shipmill.host.sandbox import DEFAULT_DOMAINS, DENIED
from shipmill.policy.requires import running
from shipmill.store.cache import Cache, NoReads
from shipmill.store.proposed import PROPOSED, load

from .conftest import OFF
from .gate_wiring import wiring
from .gate_world import CONFIG, HERE, NEW, REPO, World, answers, git
from .test_s166_store import LOCAL

PAUSES = Path(__file__).parent / "fixtures" / "host_pauses" / "files"
INTERACTIVE = CONFIG.replace('mode = "headless"', 'mode = "interactive"')
# what the host's own request budget keeps of a dry run's reads, and uv's cache; everything else is the tick's
OF_THE_HOST = ("state/shipmill/host/", "checkout/.git/shipmill/budget-bin/", "home/.cache/uv/")


def written(world: World) -> dict[str, bytes]:
    return {path: text for path, text in world.files().items() if not path.startswith(OF_THE_HOST)}


def acted(world: World) -> list[str]:
    """What the tick had claude do, other than say how it is"""
    return [words[0] for words in world.calls("claude") if words[0] in ("-p", "--bg", "stop")]


class OfWorktree(World):
    """The gate's own linked worktree of the checkout, whose state folder both share"""

    @property
    def checkout(self) -> Path:
        return self.root / "gate"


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


# -- a session from its start to its end


def freed(world: World) -> bool:
    """Whether #9's claim has lapsed, by the time its newest commit gives"""
    until = world.claim(NEW).split("until: ")[1].split()[0]
    return datetime.fromisoformat(until) <= datetime.now(UTC)


def record_of(world: World) -> dict[str, object]:
    kept: dict[str, object] = json.loads((world.state / "tick.json").read_text(encoding="utf-8"))
    return kept


# proves: S-173-17, S-005-22
def test_s173_25_a_session_is_started_then_found_running_then_ended(tmp_path: Path) -> None:
    world = World.made(tmp_path)
    # as a session leaves it: each launch clears it, a tick beside a session doesn't
    draft = world.checkout / "tmp" / "comment.md"
    draft.parent.mkdir(exist_ok=True)
    draft.write_text("draft", encoding="utf-8")
    first = launched(world)
    assert first["claims"]["numbers"] == [NEW] and not freed(world) and not draft.exists()
    draft.write_text("draft", encoding="utf-8")

    asked = world.calls("gh")
    assert asked  # the launch's own reads, so an unchanged list below says something
    running = world.gate()
    assert (running.returncode, running.stderr) == (0, "")
    assert world.calls("gh") == asked  # S-173-17: no claim is due for renewal, so GitHub isn't asked
    assert f"RUNNING: session {first['session']} on ISSUES UNREAD acme/web" in running.stdout
    assert record(world)["session"] == first["session"] and not freed(world) and draft.exists()

    [log] = (world.state / "sessions").glob("*.log")
    world.end()
    world.until(lambda: '"result"' in log.read_text(encoding="utf-8"))
    over = world.gate()
    assert (over.returncode, over.stderr) == (0, "") and "checked: session ended" in over.stdout
    assert freed(world) and record(world)["session"] != first["session"] and not draft.exists()
    assert [json.loads(line)["action"] for line in world.journal()] == ["LAUNCH", "RUNNING", "LAUNCH"]
    assert world.calls("unknown") == []  # every read had its recorded answer


def test_s026_16_a_gate_launches_past_what_an_older_release_left_of_the_hooks_self_test(tmp_path: Path) -> None:
    """A `HOOKS_FAILED` tick and a `hooks_failed` pause that still holds, for the version a session here loads"""
    world = World.made(tmp_path)
    program = tmp_path / "bin" / "claude"
    signed_in = program.read_text(encoding="utf-8")
    world.program("claude", 'case "$1" in auth) echo \'{"loggedIn": false}\';; *) echo "[]";; esac')
    assert world.gate().returncode == 2
    program.write_text(signed_in, encoding="utf-8")
    for name in ("tick.json", "ticks.jsonl"):
        path = world.state / name
        path.write_text(path.read_text(encoding="utf-8").replace("CLAUDE_AUTH", "HOOKS_FAILED"), encoding="utf-8")
    kept = json.loads((PAUSES / "hooks_failed.json").read_text(encoding="utf-8")) | {"version": "0.0.1"}
    (tmp_path / "state" / "shipmill" / "host" / "hooks_failed.json").write_text(json.dumps(kept), encoding="utf-8")

    ran = world.gate()
    assert (ran.returncode, ran.stderr) == (0, "") and "LAUNCH: " in ran.stdout
    assert [json.loads(line)["action"] for line in world.journal()] == ["HOOKS_FAILED", "LAUNCH"]
    cmd = [*HERE, "--repo", str(world.checkout), "history"]
    told = subprocess.run(cmd, capture_output=True, text=True, env=world.env, check=False)
    assert (told.returncode, told.stderr) == (0, "") and "HOOKS_FAILED" in told.stdout


def test_s031_32_a_gate_without_the_plugin_starts_no_session_until_it_is_installed(tmp_path: Path) -> None:
    world = World.made(tmp_path)
    gone = tmp_path / "no-plugin"
    gone.touch()
    refused = world.gate()
    assert refused.returncode == 2 and "PLUGIN_MISSING: no shipmill@shipmill install applies to " in refused.stdout
    assert record_of(world)["fix"] == "claude plugin install shipmill@shipmill --scope user"
    assert not (tmp_path / "state" / "shipmill" / "host" / "pauses.jsonl").exists()

    gone.unlink()
    ran = world.gate()
    assert (ran.returncode, ran.stderr) == (0, "") and "LAUNCH: " in ran.stdout
    assert [json.loads(line)["action"] for line in world.journal()] == ["PLUGIN_MISSING", "LAUNCH"]


# -- a dry run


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


def test_s173_25_a_dry_run_a_preflight_stopped_writes_nothing(tmp_path: Path) -> None:
    world = World.made(tmp_path)
    world.program("claude", 'case "$1" in auth) echo \'{"loggedIn": false}\';; *) echo "[]";; esac')
    before = written(world)
    ran = world.gate("--dry-run")
    assert "CLAUDE_AUTH: " in ran.stdout and ran.returncode == 2
    assert written(world) == before


# proves: S-048-24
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


def test_s173_25_a_dry_run_leaves_the_gates_worktree_on_its_branch(tmp_path: Path) -> None:
    """Which a real tick with --refresh moves to the default branch"""
    world = World.made(tmp_path)
    git(world.checkout, "worktree", "add", "-q", "-b", "fix/1-thing", str(tmp_path / "gate"))
    linked = OfWorktree(tmp_path)
    ran = linked.gate("--dry-run", "--refresh", "--json")
    assert (ran.returncode, ran.stderr) == (0, "") and json.loads(ran.stdout)["detached"] is None
    assert git(linked.checkout, "branch", "--show-current") == "fix/1-thing"


def test_3790_a_tick_saves_what_an_ended_session_left_changed_and_launches_the_next(tmp_path: Path) -> None:
    """D-251: beside the live session the change stays; the tick that finds it ended saves it and goes on"""
    made = World.made(tmp_path)
    git(made.checkout, "worktree", "add", "-q", "--detach", str(tmp_path / "gate"))
    world = OfWorktree(tmp_path)
    state = made.state
    assert world.gate("--refresh").returncode == 0
    left = world.checkout / "CHANGELOG.md"
    before = left.read_text(encoding="utf-8")
    left.write_text("the session's edit\n", encoding="utf-8")
    ran = world.gate("--refresh")
    assert "RUNNING: " in ran.stdout and left.read_text(encoding="utf-8") == "the session's edit\n"

    [log] = (state / "sessions").glob("*.log")
    world.end()
    world.until(lambda: '"result"' in log.read_text(encoding="utf-8"))
    ran = world.gate("--refresh")
    assert ran.returncode == 0 and "LAUNCH: " in ran.stdout, ran.stderr
    assert "saved the tracked changes left in the gate's checkout (CHANGELOG.md) to " in ran.stderr
    [copy] = made.checkout.glob(".git/worktrees/gate/shipmill-displaced/*-edits/files/CHANGELOG.md")
    assert copy.read_text(encoding="utf-8") == "the session's edit\n"
    assert left.read_text(encoding="utf-8") == before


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


# proves: S-035-1, S-035-2, S-035-3, S-035-11, S-035-18, S-093-3, S-100-1, S-100-10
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


# proves: S-035-14, S-089-5, S-100-3, S-100-15
@pytest.mark.parametrize(
    ("prefix", "flags"), [(TOKEN_PREFIX, ("--claude-token",)), (KEY_PREFIX, ("--sandbox", "--anthropic-api-key"))]
)
def test_s173_25_no_part_of_the_credential_is_written_or_printed(
    tmp_path: Path, prefix: str, flags: tuple[str, ...]
) -> None:
    """Nor of one a tick refuses"""
    world, secret = World.made(tmp_path / "world"), "".join(f"{n:02}xQ" for n in range(20))
    for name in ("bwrap", "socat"):
        world.program(name, "exit 0")
    kept = tmp_path / "credential"
    kept.write_text(f"{prefix}{secret}\n", encoding="utf-8")
    kept.chmod(0o600)
    ran = [world.gate("--json", *flags, str(kept))]
    world.until(lambda: "-p" in acted(world))
    world.end()
    kept.chmod(0o644)
    ran.append(world.gate("--json", *flags, str(kept)))
    assert [json.loads(one.stdout)["action"] for one in ran] == ["LAUNCH", "CLAUDE_AUTH"]
    said = b"".join(world.files().values()).decode(errors="replace")
    said += "".join(one.stdout + one.stderr for one in ran) + json.dumps(world.calls("claude"))
    assert not [secret[n : n + 8] for n in range(len(secret) - 7) if secret[n : n + 8] in said]


AS_THE_APP = """
import sys
from shipmill.commands.gate import Machine, Wiring, parser, tick
from shipmill.forge.tick_read import AS_APP, TickReads
words = sys.argv[1:]
args = parser().parse_args([*words[:2], *words[3:]])
print(tick(Wiring(args, Machine(), TickReads(lambda: (AS_APP, "the-reads-token"))).tick(None)).decision.action.value)
"""


# proves: S-093-3
def test_s173_25_the_token_a_tick_reads_with_is_given_to_its_reads_alone(tmp_path: Path) -> None:
    world = World.made(tmp_path)
    ran = world.gate(by=(sys.executable, "-c", AS_THE_APP))
    assert (ran.returncode, ran.stdout) == (0, "LAUNCH\n"), ran.stderr
    world.until(lambda: any(words[0].startswith("-p") for words in world.calls("given")))
    given = [(words[0].split()[0], "GH_TOKEN" in words) for words in world.calls("given")]
    assert ("gh", True) in given
    assert {name for name, token in given if token} == {"gh"}
    assert ("gh", False) in given  # `gh api user`, which asks who the host is
    assert not any(b"the-reads-token" in text for text in world.files().values())


# -- the check of [agents] verify


VERIFY = CONFIG + 'verify = ["uv --version"]\n'


def test_s173_25_a_malformed_verify_json_ends_the_tick_before_any_session(tmp_path: Path) -> None:
    world = World.made(tmp_path, VERIFY)
    world.state.mkdir(parents=True)
    (world.state / "verify.json").write_text('{"fingerprint": "x"}\n', encoding="utf-8")
    ran = world.gate()
    assert ran.returncode == 2 and "verify.json is malformed" in ran.stderr and acted(world) == []


def test_s173_25_a_dry_run_checks_no_verify_command(tmp_path: Path) -> None:
    world = World.made(tmp_path, VERIFY)
    before = written(world)
    ran = world.gate("--dry-run")
    assert (ran.returncode, ran.stderr) == (0, "") and "LAUNCH: " in ran.stdout
    assert written(world) == before and acted(world) == []


def prompt(world: World) -> str:
    [started] = [words for words in world.calls("claude") if words[0] in ("-p", "--bg")]
    return started[-1]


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


def test_s173_25_an_interactive_session_gets_no_headless_advice(tmp_path: Path) -> None:
    world = World.made(tmp_path, INTERACTIVE + '\n[product]\nhome = "acme/home"\n')
    ran = world.gate()
    assert (ran.returncode, ran.stderr) == (0, "") and acted(world) == ["--bg"]
    assert not any(word in prompt(world) for word in ("mkdir", "Monitor", "--product"))


APP = '[agents]\nprompt = "/t"\napp_id = 1\n'
PRODUCT = '\n[product]\nhome = "acme/home"\n'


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
    world = World.made(tmp_path, OFF + config)
    found = Facts(wiring(world.checkout, REPO).tick(None)).product_gh(None)
    assert version_of(None) is None  # no install read: the gate's own version
    assert found == (f"uvx shipmill=={running()} gh --product" if named else None)


# -- the session's sandbox


DOMAINS = '\n[agents.sandbox]\ndomains = ["registry.npmjs.org"]\n'


def started(world: World) -> tuple[list[str], dict[str, Any]]:
    """The one session's command, and its one --settings"""
    world.until(lambda: "-p" in acted(world))
    [cmd] = [words for words in world.calls("claude") if words[0] == "-p"]
    assert cmd.count("--settings") == cmd.count("--disallowedTools") == 1
    assert cmd[cmd.index("--disallowedTools") + 1] == HEADLESS_DENIED
    return cmd, json.loads(cmd[cmd.index("--settings") + 1])


def test_s173_25_a_sandboxed_session_gets_the_hosts_paths_and_origins_domains(tmp_path: Path) -> None:
    """What each key holds is `test_s173_sandbox.py`'s; here, that a launch is given it, for this host and checkout"""
    world = World.made(tmp_path, CONFIG + DOMAINS)
    for name in ("bwrap", "socat"):  # what a Linux host needs to confine; no probe of the real one
        world.program(name, "exit 0")
    widened = DOMAINS.replace('"]', '", "evil.example.com"]')
    (world.checkout / ".github" / "shipmill.toml").write_text(CONFIG + widened, encoding="utf-8")
    (world.state / "gh-config").mkdir(parents=True)
    (world.state / "gh-config" / "config.yml").write_text("aliases: {}\n", encoding="utf-8")
    ran = world.gate("--sandbox")
    assert ran.returncode == 0, ran.stderr
    cmd, settings = started(world)
    assert {"autoMemoryEnabled", "env", "sandbox", "permissions"} <= set(settings)
    box, home, root = settings["sandbox"], tmp_path / "home", world.checkout.resolve()
    assert (box["enabled"], box["allowUnsandboxedCommands"], box["failIfUnavailable"]) == (True, False, True)
    assert box["network"]["allowedDomains"] == [*DEFAULT_DOMAINS, "registry.npmjs.org"]
    files, uv = box["filesystem"], home / ".cache" / "shipmill" / "acme-web" / "uv"
    assert files["denyRead"][: len(DENIED)] == [str(home / path) for path in DENIED]
    assert {f"Read(/{home / '.ssh'}/**)", f"Edit(/{home / '.ssh'}/**)"} <= set(settings["permissions"]["deny"])
    state = world.state.resolve()
    assert {str(state / name) for name in STATE_FILES} <= set(files["denyWrite"])
    assert str(state / "gh-config") not in files["denyWrite"]
    assert {str(root), str(root / ".git"), str(uv)} <= set(files["allowWrite"])
    env = settings["env"]
    assert (env["UV_CACHE_DIR"], env["GH_CONFIG_DIR"]) == (str(uv), str(state / "gh-config"))
    assert list((state / "gh-config").iterdir()) == []
    allowed = cmd[cmd.index("--allowedTools") + 1].split(" ")
    assert f"Edit(/{root}/**)" in allowed and not {"Edit", "Write"} & set(allowed)
    assert record(world)["sandboxed"] is True
    named = {path.rpartition("/")[2] for path in world.files()}
    assert not named & {"settings.json", "settings.local.json", ".mcp.json"}


def test_s173_25_without_the_flag_a_session_gets_no_sandbox(tmp_path: Path) -> None:
    world = World.made(tmp_path, CONFIG + DOMAINS)
    assert "sandboxed" not in launched(world)
    cmd, settings = started(world)
    assert not {"sandbox", "permissions"} & set(settings)
    assert not {"UV_CACHE_DIR", "GH_CONFIG_DIR"} & set(settings["env"])
    assert cmd[cmd.index("--allowedTools") + 1] == HEADLESS_TOOLS


def test_s173_25_an_interactive_session_gets_no_sandbox_whatever_the_flag(tmp_path: Path) -> None:
    world = World.made(tmp_path, INTERACTIVE + DOMAINS)
    ran = world.gate("--sandbox")
    [cmd] = [words for words in world.calls("claude") if words[0] == "--bg"]
    assert ran.returncode == 0 and "--allowedTools" not in cmd
    assert set(json.loads(cmd[cmd.index("--settings") + 1])) == {"env"}


# -- a port that is missing, and one a dry run leaves alone


def test_s173_25_with_an_app_and_no_way_to_its_env_no_session_is_prepared(tmp_path: Path) -> None:
    """Which the command always gives, so no tick of it ends so"""
    world = World.made(tmp_path, OFF + APP)
    given = wiring(world.checkout, REPO).tick(None)
    assert given.app_env is not None
    without = replace(given, app_env=None)
    app = Identity(1, "app", 2, tmp_path / "key.pem")
    with pytest.raises(ShipmillError, match="app_id 1 is set, but no session env was given; no session starts"):
        Preflights(without, Pauses(without)).prepare(app)


# proves: S-047-21
@pytest.mark.parametrize("dry_run", [True, False])
def test_s173_25_a_dry_run_keeps_no_record_of_what_was_proposed(tmp_path: Path, dry_run: bool) -> None:
    ran = WriteRuns(WriteRun(Version(1, 0, 0), None, False), None)
    path = tmp_path / PROPOSED
    Writes(SimpleNamespace(last=WriteRuns(), ran=ran), path, dry_run).keep()  # type: ignore[arg-type]
    assert load(path) == (WriteRuns() if dry_run else ran) and path.exists() is not dry_run


# proves: S-158-23
def test_s158_23_what_a_sweep_files_follows_in_the_item_cache(tmp_path: Path) -> None:
    """The issue an upgrade or a permission notice writes on loses the row that shows what it was before"""
    world = World.made(tmp_path, OFF + APP)
    through = wiring(world.checkout, REPO).followed(1)
    folder = state_folder(world.checkout)
    assert through is not None and through.repo == REPO and folder is not None
    written, other = ItemRef(REPO, NEW), ItemRef(REPO, 99)

    def cache() -> Cache:
        return Cache(folder, NoReads(), login=lambda: None, listed_mounts=LOCAL)

    before = cache()
    for ref in (written, other):
        assert before.write(ItemFacts(ref, Kind.ISSUE, title="before"), datetime.now(UTC))
    before.close()
    through.apply((), (written,))
    after = cache()
    assert after.known(written) is None and after.known(other) is not None
    after.close()


# -- a key the config no longer takes


REFUSED = CONFIG + "plugin_update = true\n"


def merged(world: World, config: str) -> str:
    """The config landed on origin's main, and its commit"""
    seed = world.root / "seed"
    (seed / ".github" / "shipmill.toml").write_text(config, encoding="utf-8")
    git(seed, "commit", "-qam", "config")
    git(seed, "push", "-q", str(world.root / "origin.git"), "main")
    head = git(seed, "rev-parse", "HEAD")
    world.answer(answers(head))
    return head


def on(world: World, commit: str) -> None:
    """The gate's checkout at a commit of origin's, as a refresh left it"""
    git(world.checkout, "fetch", "-q", str(world.root / "origin.git"), "main")
    git(world.checkout, "switch", "-q", "--detach", commit)


@pytest.mark.parametrize(
    "broken",
    [
        REFUSED,
        f"{CONFIG}\n[environments.prod]\nzzz = 1\n",
        CONFIG.replace("[agents]", "[agents]\nwip = 'x'"),
        f"{CONFIG}x\n",
    ],
    ids=["a removed key", "an unknown key elsewhere", "a bad value of [agents]", "not TOML"],
)
def test_s175_27_a_refreshing_gate_heals_on_the_first_tick_after_the_fix_is_merged(tmp_path: Path, broken: str) -> None:
    world = World.made(tmp_path)
    on(world, merged(world, broken))
    bad = merged(world, f"{broken}\n# still broken\n")
    for _ in range(2):
        ran = world.gate("--refresh")
        assert ran.returncode == 2 and acted(world) == [], ran.stderr
        assert "shipmill: fix: " in ran.stderr
        # one that isn't TOML names no branch to refresh to, so the checkout waits for the fix where it is
        assert (git(world.checkout, "rev-parse", "HEAD") == bad) is not broken.endswith("x\n")

    fixed = merged(world, CONFIG)
    dry = world.gate("--refresh", "--dry-run")
    assert dry.returncode == 2 and git(world.checkout, "rev-parse", "HEAD") != fixed  # a dry run moves nothing
    ran = world.gate("--refresh")
    assert ran.returncode == 0 and "LAUNCH: " in ran.stdout, ran.stderr
    assert git(world.checkout, "rev-parse", "HEAD") == fixed


def test_s175_27_a_tick_on_a_broken_config_moves_no_checkout_a_session_works_in(tmp_path: Path) -> None:
    world = World.made(tmp_path)
    pid = int(launched(world)["pid"])
    bad = merged(world, REFUSED)
    on(world, bad)
    fixed = merged(world, CONFIG)
    ran = world.gate("--refresh")
    assert ran.returncode == 2 and alive(pid)
    assert "plugin_update" in ran.stderr and "is live in it" in ran.stderr
    assert git(world.checkout, "rev-parse", "HEAD") == bad

    world.end()
    world.until(lambda: not alive(pid))
    world.live([LISTED | {"status": "waiting", "state": "blocked", "cwd": str(world.checkout)}])
    assert world.gate("--refresh").returncode == 2  # one that waits on the user is in it too
    assert git(world.checkout, "rev-parse", "HEAD") == bad

    world.live([])
    ran = world.gate("--refresh")
    assert ran.returncode == 0, ran.stderr
    assert git(world.checkout, "rev-parse", "HEAD") == fixed


def test_s175_27_a_checkout_that_cant_be_refreshed_says_so_beside_the_configs_fault(tmp_path: Path) -> None:
    world = World.made(tmp_path)
    on(world, merged(world, REFUSED))
    merged(world, CONFIG)
    (world.checkout / "CHANGELOG.md").write_text("someone's edit\n", encoding="utf-8")
    ran = world.gate("--refresh")
    assert ran.returncode == 2 and "plugin_update" in ran.stderr
    assert (
        "shipmill: the checkout isn't refreshed past a config that can't be read: the gate needs a clean" in ran.stderr
    )


def test_s175_27_the_early_refresh_passes_the_checks_the_ticks_own_passes_first(tmp_path: Path) -> None:
    world = World.made(tmp_path)
    bad = merged(world, REFUSED)
    on(world, bad)
    merged(world, CONFIG)
    held = world.state / "held.json"
    held.parent.mkdir(parents=True, exist_ok=True)
    held.write_text("{", encoding="utf-8")
    ran = world.gate("--refresh")
    assert ran.returncode == 2 and "isn't refreshed past a config that can't be read" in ran.stderr
    assert "held.json" in ran.stderr and git(world.checkout, "rev-parse", "HEAD") == bad
    held.unlink()
    git(world.checkout, "remote", "set-url", "origin", "https://github.com/acme/other.git")
    ran = world.gate("--refresh")
    assert ran.returncode == 2 and "'s origin is " in ran.stderr
    assert git(world.checkout, "rev-parse", "HEAD") == bad


MALFORMED = f'{CONFIG}\n[agents.sandbox]\ndomains = ["https://registry.npmjs.org"]\n'


def test_s173_25_a_refused_key_changes_the_ticks_words_and_not_what_it_does(tmp_path: Path) -> None:
    """A malformed `[agents.sandbox]` key, which the settings refuse by themselves (S-087-9)"""
    plain, refused = World.made(tmp_path / "a"), World.made(tmp_path / "b")
    (refused.checkout / ".github" / "shipmill.toml").write_text(MALFORMED, encoding="utf-8")
    for world in (plain, refused):
        ran = world.gate()
        assert (ran.returncode, "[agents.sandbox] domains" in ran.stderr) == (0, world is refused), ran.stderr
    ticks = [json.loads((w.state / "tick.json").read_text(encoding="utf-8")) for w in (plain, refused)]
    assert "refused" not in ticks[0] and [one["key"] for one in ticks[1]["refused"]] == ["[agents.sandbox] domains"]
    assert ticks[0]["action"] == ticks[1]["action"] == "LAUNCH" and ticks[0]["reason"] == ticks[1]["reason"]
    told = [prompt(w).replace(str(w.root), "ROOT") for w in (plain, refused)]
    assert told[0].split("(from code)")[1] == told[1].split("(from code)")[1]


def test_s173_25_a_tick_that_ends_on_a_busy_session_names_the_refused_key_too(tmp_path: Path) -> None:
    """The command reads the config before its first step, so every tick's line says it, and stderr once"""
    world = World.made(tmp_path, MALFORMED)
    world.live([LISTED | {"status": "busy", "state": "working", "cwd": str(world.checkout)}])
    ran = world.gate()
    assert ran.returncode == 0 and ran.stderr.count("[agents.sandbox] domains") == 1
    [line] = [line for line in ran.stdout.splitlines() if " RUNNING: " in line]
    assert line.endswith("; refused: [agents.sandbox] domains (spec 087)")


def test_s175_27_a_removed_key_stops_the_gate_naming_it_and_the_upgrade(tmp_path: Path) -> None:
    """Spec 175 section 3: no session starts until the key is out of the config"""
    world = World.made(tmp_path, REFUSED)
    ran = world.gate()
    assert ran.returncode == 2 and acted(world) == []
    assert "plugin_update" in ran.stderr and " upgrade` lists the edit" in ran.stderr


def nearly_lapsed(world: World) -> str:
    """The running session's claim with 10 minutes left, as its commit and gate.json say, so a renewal is due"""
    kept, refs = record(world), world.root / "refs.json"
    was = world.claim(NEW).split("until: ")[1].split()[0]
    soon = f"{datetime.now(UTC) + timedelta(minutes=10):%Y-%m-%dT%H:%MZ}"
    refs.write_text(refs.read_text(encoding="utf-8").replace(was, soon), encoding="utf-8")
    kept["claims"]["until"] = soon
    (world.state / "gate.json").write_text(json.dumps(kept), encoding="utf-8")
    return world.claim(NEW)


@pytest.mark.parametrize(
    ("config", "says"),
    [(REFUSED, "plugin_update"), (f"{CONFIG}this is not toml\n", "at line ")],
    ids=["a removed key", "not TOML"],
)
def test_s052_10_a_config_that_cant_be_read_stops_the_tick_and_leaves_the_running_session(
    tmp_path: Path, config: str, says: str
) -> None:
    """S-052-10, S-175-27: the session goes on, its claim not renewed until the config is mended"""
    world = World.made(tmp_path)
    pid = int(launched(world)["pid"])
    claim, kept, before = nearly_lapsed(world), record(world), acted(world)
    path = world.checkout / ".github" / "shipmill.toml"
    path.write_text(config, encoding="utf-8")

    ran = world.gate()
    assert ran.returncode == 2 and says in ran.stderr and "shipmill: fix: " in ran.stderr
    assert json.loads((world.state / "tick.json").read_text(encoding="utf-8"))["action"] == "ERROR"
    assert alive(pid) and acted(world) == before
    assert record(world) == kept and world.claim(NEW) == claim

    path.write_text(CONFIG, encoding="utf-8")
    mended = world.gate()
    assert mended.returncode == 0 and f"RUNNING: session {kept['session']}" in mended.stdout
    assert alive(pid) and world.claim(NEW) != claim  # renewed
