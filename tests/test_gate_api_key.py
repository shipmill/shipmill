"""Spec 100: a gate's headless sessions billed to a Console API key from a file. Never the real
claude and never a real key: the files hold a sentinel, the runners and spawners are fakes, and
every output is scanned for any 8 characters of the key past its first 13"""

import json
import os
import plistlib
import subprocess
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest

from shipmill import cli
from shipmill.agents import AgentsConfig
from shipmill.autonomy import Hold
from shipmill.claude_auth import COMMAND, KEY_METHOD, preflight_auth
from shipmill.claude_pause import usage_probe
from shipmill.claude_token import (
    API_KEY,
    DEFAULT,
    KEY_DROPPED,
    KEY_ENV,
    KEY_FLAG,
    OAUTH,
    SCRUB,
    ApiKey,
    Credential,
    KeySource,
    Kind,
    TokenRefused,
    inspect,
    key_rejected_fix,
    read_key,
)
from shipmill.errors import ReleaseError
from shipmill.gate import (
    BG_WAIT_CEILING,
    HEADLESS_ONLY,
    RECORD,
    Action,
    ClaudeCli,
    Decision,
    gate,
    state_dir,
    tick_lines,
    tick_record,
)
from shipmill.gitrepo import Git
from shipmill.hooks import HookTest
from shipmill.launchd import SANDBOX_FLAG, build, cli_fix
from shipmill.walk import HANDED

from .test_app import REPO
from .test_gate import NO_PRUNE, NOW, FakeClaude, FakeNotifier
from .test_gate_auth import FakeAuth
from .test_gate_headless import GATE_ENV, LOGIN, SESSION, Reads, checkout, headless, interactive
from .test_gate_plugin import FakeRunner, markers_of, plugin_host
from .test_gate_token import SENTINEL as TOKEN
from .test_gate_token import Launcher, Unopened, stuck_session, tick, token_file
from .test_sandbox_launch import sandboxer

__all__ = ["checkout"]  # the fixture, imported for the tests below

KEY = API_KEY + "03-R4tY7uIo2Pa5Sd8Fg1Hj3Kl6Zx9Cv0Bn"  # built, so no line holds a key's shape (D-94)
# what a gate may inherit: each a credential the key must not sit beside, or a switch above it
INHERITED = {
    **GATE_ENV,
    OAUTH: TOKEN,
    "ANTHROPIC_AUTH_TOKEN": "bearer-y",
    "CLAUDE_CODE_USE_BEDROCK": "1",
    "CLAUDE_CODE_USE_VERTEX": "1",
    "CLAUDE_CODE_USE_FOUNDRY": "1",
}
SHOWN = 13  # the key's first characters a message may hold: its kind's prefix and a few more


def past(secret: str) -> set[str]:
    """Every 8-character substring of secret that reaches past its first 13 characters"""
    return {secret[i : i + 8] for i in range(SHOWN - 7, len(secret) - 7)}


def leaks(text: str, secret: str = KEY) -> set[str]:
    return {piece for piece in past(secret) if piece in text}


def key_file(folder: Path, text: str = KEY + "\n", mode: int = 0o600) -> Path:
    path = folder / "keys" / "console-key"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return path


def raw_key_file(folder: Path, data: bytes) -> Path:
    path = key_file(folder)
    path.write_bytes(data)
    return path


def key_of(path: Path) -> Credential:
    return inspect(KeySource.of(path))


@dataclass
class Recorded:
    """The host's file system, recording every path stat'd or opened"""

    looked: list[Path] = field(default_factory=list)
    opened: list[Path] = field(default_factory=list)

    def stat(self, path: Path) -> os.stat_result:
        self.looked.append(path)
        return os.stat(path)

    def read(self, path: Path) -> bytes:
        self.opened.append(path)
        return path.read_bytes()


class Untouched:
    """A file system whose every stat and read fails the test: the key file is never looked at"""

    def stat(self, path: Path) -> os.stat_result:
        raise AssertionError(f"{path} was looked at")

    def read(self, path: Path) -> bytes:
        raise AssertionError(f"{path} was opened for reading")


def logged_in(method: str | None = KEY_METHOD) -> str:
    return json.dumps({"loggedIn": True} if method is None else {"loggedIn": True, "authMethod": method})


def sandboxed(
    git: Git, home: Path, claude: ClaudeCli, found: Credential
) -> tuple[Decision, str | None, list[str], dict[str, object]]:
    """One headless tick of a gate run with --sandbox, as S-100-1 and S-100-21 run it"""
    decision, launched, waiting, pruned = gate(
        git,
        REPO,
        headless,
        claude,
        Reads(),
        NOW,
        Hold,
        FakeNotifier(),
        NO_PRUNE,
        login=lambda: LOGIN,
        started=lambda pid: None,
        new_session=lambda: SESSION,
        sandbox=sandboxer(git, home),
        credential=lambda: found,
    )
    lines_ = tick_lines(decision, launched, waiting, pruned, False)
    return decision, launched, lines_, tick_record(decision, launched, waiting, pruned, False)


# S-100-1


def test_s100_1_a_headless_session_gets_the_key_and_the_scrub_and_none_of_the_inherited_credentials(
    checkout: Git, tmp_path: Path
) -> None:
    runner = Launcher()
    found = key_of(key_file(tmp_path))
    decision, _, _, record = sandboxed(checkout, tmp_path / "home", runner.claude(INHERITED), found)
    assert decision.action is Action.LAUNCH and record["auth"] == "api-key"
    [(cmd, env)] = runner.spawned
    assert cmd[:2] == ["claude", "-p"]
    assert (env[KEY_ENV], env[SCRUB], env[BG_WAIT_CEILING]) == (KEY, "1", "0")
    assert not set(KEY_DROPPED) & set(env)
    assert set(KEY_DROPPED) == {
        OAUTH,
        "ANTHROPIC_AUTH_TOKEN",
        "CLAUDE_CODE_USE_BEDROCK",
        "CLAUDE_CODE_USE_VERTEX",
        "CLAUDE_CODE_USE_FOUNDRY",
    }
    assert GATE_ENV.items() <= env.items()  # the rest of the gate's env stays


# S-100-2


def test_s100_2_with_the_key_flag_the_default_token_file_is_never_opened(checkout: Git, tmp_path: Path) -> None:
    home = tmp_path / "home"
    token = token_file(home)  # a valid token at the default path
    key = key_file(tmp_path)
    args = cli._parser().parse_args(["--repo", str(checkout.root), "gate", REPO, KEY_FLAG, str(key)])
    fs = Recorded()
    found = cli._credential(args.claude_token, home, args.anthropic_api_key, fs)
    assert (found.kind, found.refused) == (Kind.API_KEY, None)
    assert isinstance(found.token, ApiKey) and found.token.value == KEY
    assert fs.looked == [key] and fs.opened == [key] and token not in fs.looked
    runner = Launcher()
    decision, _, _, record = tick(checkout, headless(), runner.claude(GATE_ENV), found)
    assert decision.action is Action.LAUNCH and record["auth"] == "api-key"
    [(_, env)] = runner.spawned
    assert OAUTH not in env and env[KEY_ENV] == KEY


# S-100-3


def test_s100_3_no_start_argument_nor_its_settings_holds_8_characters_of_the_key(checkout: Git, tmp_path: Path) -> None:
    key = read_key(KeySource(key_file(tmp_path)))
    runner = Launcher()
    settings = {"PATH": "/state/bin:/usr/bin", "GIT_AUTHOR_NAME": "shipmill[bot]"}  # spec 004's --settings env
    runner.claude().start(
        tmp_path, "n", "the prompt", uuid.UUID(int=1), tmp_path / "s.log", settings, key, maintainer="amy"
    )
    [(cmd, env)] = runner.spawned
    assert "--settings" in cmd and env[KEY_ENV] == KEY
    assert leaks(json.dumps(cmd)) == set()
    assert leaks(repr(key)) == set()  # nor its repr, which a traceback could show
    # nor a whole tick's, with a --claude-arg on the session
    ticked = Launcher()
    claude = ClaudeCli(["--model", "opus"], run=ticked.run, spawn=ticked.spawn, environ=GATE_ENV)
    decision, _, lines_, record = tick(checkout, headless(), claude, key_of(key.path))
    assert decision.action is Action.LAUNCH
    assert leaks(json.dumps([c for c, _ in ticked.spawned]) + "\n".join(lines_) + json.dumps(record)) == set()


# S-100-4


@pytest.mark.parametrize("mode", [0o640, 0o604, 0o660, 0o644, 0o620, 0o601])
def test_s100_4_a_key_file_with_a_group_or_other_bit_exits_2_unopened_starting_and_stopping_none(
    checkout: Git, tmp_path: Path, mode: int
) -> None:
    path = key_file(tmp_path, mode=mode)
    fs = Unopened()
    found = inspect(KeySource(path), fs)
    claude = stuck_session(checkout)
    decision, launched, lines_, record = tick(checkout, headless(), claude, found)
    assert (decision.action, launched, claude.started, claude.launched, claude.stopped) == (
        Action.CLAUDE_AUTH,
        None,
        [],
        [],
        [],
    )
    assert fs.opened == []
    assert f"{path} has mode {mode:03o}" in lines_[0] and lines_[0].endswith(f"; fix: chmod 600 {path}")
    assert cli._gate_exit(decision) == 2 and record["auth"] == "api-key"


def test_s100_4_mode_400_is_accepted(tmp_path: Path) -> None:
    assert read_key(KeySource(key_file(tmp_path, mode=0o400))).value == KEY


# S-100-5


@pytest.mark.parametrize(
    ("data", "rule"),
    [
        (b"", "is empty"),
        (b"\n \n", "is empty"),
        (f"{KEY}\n{API_KEY}03-Bb8Cc7Dd6Ee5Ff4Gg\n".encode(), "holds more than one non-empty line"),
        (b"sk-ant-api03-Xx1Yy2 Zz3Ww4Vv5Uu6Tt\n", "has whitespace in the key"),
        ("sk-ant-api03-Ää9Öö8Üü7Ss6Tt5Rr\n".encode(), "holds a non-ASCII or control byte"),
        (b"pk-test-1234567890-abcdefghijklmnop\n", "doesn't start with sk-ant-api"),
        (f"{KEY}\n\n".encode(), "has whitespace in the key"),  # one trailing newline stripped, no more
    ],
)
def test_s100_5_a_malformed_key_exits_2_naming_the_rule_and_nothing_past_its_first_13_characters(
    checkout: Git, tmp_path: Path, data: bytes, rule: str
) -> None:
    path = raw_key_file(tmp_path, data)
    found = key_of(path)
    claude = FakeClaude()
    decision, launched, lines_, record = tick(checkout, headless(), claude, found)
    assert (decision.action, launched, claude.started) == (Action.CLAUDE_AUTH, None, [])
    assert f"{path} {rule}" in lines_[0] and "create a Console API key" in lines_[0]
    secret = data.decode("utf-8", errors="replace").replace("\n", "")
    shown = "\n".join(lines_) + json.dumps(record) + repr(found)
    assert leaks(shown, secret) == set()
    assert cli._gate_exit(decision) == 2


def test_s100_5_a_subscription_token_in_the_key_file_names_claude_token(checkout: Git, tmp_path: Path) -> None:
    path = key_file(tmp_path, TOKEN + "\n")
    claude = FakeClaude()
    decision, launched, lines_, record = tick(checkout, headless(), claude, key_of(path))
    assert (decision.action, launched, claude.started) == (Action.CLAUDE_AUTH, None, [])
    assert f"{path} holds a subscription token" in lines_[0]
    assert lines_[0].endswith(
        f"fix: pass that file with --claude-token instead, or create a Console API key and save it to {path}"
    )
    assert leaks("\n".join(lines_) + json.dumps(record), TOKEN) == set()
    assert cli._gate_exit(decision) == 2


# S-100-6


def test_s100_6_a_missing_key_file_a_folder_or_another_users_never_falls_back(checkout: Git, tmp_path: Path) -> None:
    home = tmp_path / "home"
    token_file(home)  # a valid token at the default path, and a login that would pass
    folder = tmp_path / "keys-folder"
    folder.mkdir()
    missing = tmp_path / "nowhere" / "key"
    path = key_file(tmp_path)
    for found, said in (
        (cli._credential(None, home, missing), f"{missing}, named by {KEY_FLAG}, doesn't exist"),
        (key_of(folder), f"{folder} is not a regular file"),
        (inspect(KeySource(path), uid=os.getuid() + 1), f"{path} is owned by uid {os.getuid()}"),
    ):
        claude = FakeClaude()
        auth = FakeAuth([])
        decision, launched, lines_, record = tick(checkout, headless(), claude, found, auth=auth)
        assert (decision.action, launched, claude.started, auth.asked) == (Action.CLAUDE_AUTH, None, [], 0)
        assert said in lines_[0] and record["auth"] == "api-key"
        assert cli._gate_exit(decision) == 2
        if found.source.path == missing:
            assert lines_[0].endswith(f"fix: create {missing}, or drop {KEY_FLAG}")


# S-100-7


@pytest.mark.parametrize("command", [["gate", REPO], ["launchd", REPO]])
def test_s100_7_the_key_and_the_token_flag_together_exit_2_writing_nothing(
    tmp_path: Path, command: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    key = key_file(tmp_path)
    token = token_file(tmp_path / "home")
    before = sorted(tmp_path.rglob("*"))
    argv = ["--repo", str(tmp_path), *command, "--claude-token", str(token), KEY_FLAG, str(key)]
    with pytest.raises(SystemExit) as exited:
        cli.main(argv)
    assert exited.value.code == 2
    assert "not allowed with argument" in capsys.readouterr().err
    assert sorted(tmp_path.rglob("*")) == before


def tools(folder: Path) -> str:
    """A PATH folder holding the tools a launchd job looks up"""
    folder.mkdir()
    for name in ("claude", "gh", "git", "uvx"):
        (folder / name).write_text("#!/bin/sh\n", encoding="utf-8")
        (folder / name).chmod(0o755)
    return str(folder)


# S-100-9


def test_s100_9_launchd_writes_the_flag_and_the_absolute_path_never_the_key(tmp_path: Path) -> None:
    path = key_file(tmp_path)
    given = path.parent / ".." / path.parent.name / path.name
    args = cli._parser().parse_args(["launchd", REPO, SANDBOX_FLAG, KEY_FLAG, str(given)])
    resolved = cli._job_key(args.anthropic_api_key)  # checked as the gate reads it, then made absolute
    # `..` kept as given: collapsed as text after a linked folder it would name another file
    assert resolved == given and resolved.is_absolute() and resolved.resolve() == path.resolve()
    assert KeySource.of(Path("~") / "key").path == Path.home() / "key"  # `~` expanded, a linked home kept
    folder = tools(tmp_path / "bin")
    plain = build(REPO, tmp_path / "gate", 15, "x", ["--model=x"], tmp_path, folder, lambda _: False, sandbox=True)
    made = build(
        REPO,
        tmp_path / "gate",
        15,
        "x",
        ["--model=x"],
        tmp_path,
        folder,
        lambda _: False,
        sandbox=True,
        anthropic_api_key=resolved,
    )
    plist = plistlib.loads(made.document)
    program = plist["ProgramArguments"]
    at = program.index(KEY_FLAG)
    assert program[at + 1] == str(resolved)
    # every other argument and key as the job without the flag writes it
    assert program[:at] + program[at + 2 :] == plistlib.loads(plain.document)["ProgramArguments"]
    assert {k: v for k, v in plist.items() if k != "ProgramArguments"} == {
        k: v for k, v in plistlib.loads(plain.document).items() if k != "ProgramArguments"
    }
    document = made.document.decode()
    assert KEY_ENV not in document and KEY not in document and leaks(document) == set()
    # a job rewritten by the latest shipmill keeps its key file's path (cli_fix)
    assert f"{KEY_FLAG} {resolved}" in cli_fix(plist, REPO)
    assert KEY_FLAG not in cli_fix(plistlib.loads(plain.document), REPO)


@pytest.mark.parametrize(
    ("make", "said"),
    [
        (lambda folder: folder / "nowhere" / "key", "doesn't exist"),
        (lambda folder: key_file(folder).parent, "is not a regular file"),
        (lambda folder: key_file(folder, mode=0o644), "has mode 644"),
        (lambda folder: key_file(folder, TOKEN + "\n"), "holds a subscription token"),
        (lambda folder: key_file(folder, "not-a-key\n"), f"doesn't start with {API_KEY}"),
    ],
)
def test_s100_9_launchd_exits_2_before_the_plist_is_written_for_a_file_the_gate_refuses(
    tmp_path: Path, make: Callable[[Path], Path], said: str
) -> None:
    path = make(tmp_path / "files")
    args = cli._parser().parse_args(["--repo", str(tmp_path), "launchd", REPO, SANDBOX_FLAG, KEY_FLAG, str(path)])
    before = sorted(tmp_path.rglob("*"))
    with pytest.raises(TokenRefused) as refused:  # a ReleaseError, exit 2; before the checkout is looked at
        cli._launchd(tmp_path, args)
    assert said in refused.value.reason and str(path.resolve()) in refused.value.reason
    assert leaks(str(refused.value)) == set() and leaks(str(refused.value), TOKEN) == set()
    assert sorted(tmp_path.rglob("*")) == before


# S-100-8


def test_s100_8_an_interactive_gate_with_a_key_exits_2_and_runs_no_claude_bg(checkout: Git, tmp_path: Path) -> None:
    runner = Launcher()
    found = key_of(key_file(tmp_path))
    decision, launched, lines_, record = tick(checkout, interactive(), runner.claude(INHERITED), found)
    assert (decision.action, launched) == (Action.CLAUDE_AUTH, None)
    assert runner.run_calls == [] and runner.run_in_calls == [] and runner.spawned == []
    assert "an API key file bills headless sessions only" in lines_[0]
    assert lines_[0].endswith(f'fix: set [agents] mode = "headless", or drop {KEY_FLAG}')
    assert record["auth"] == "api-key" and cli._gate_exit(decision) == 2
    # a config read interactive only after the checkout's refresh is refused the same
    reads: list[AgentsConfig] = [headless(), interactive()]

    def turning() -> AgentsConfig:
        return reads.pop(0) if len(reads) > 1 else reads[0]

    claude = FakeClaude()
    decision, launched, _, _ = gate(
        checkout,
        REPO,
        turning,
        claude,
        Reads(),
        NOW,
        Hold,
        FakeNotifier(),
        NO_PRUNE,
        login=lambda: LOGIN,
        started=lambda pid: None,
        credential=lambda: found,
    )
    assert (decision.action, launched, claude.launched, claude.started) == (Action.CLAUDE_AUTH, None, [], [])
    assert HEADLESS_ONLY in decision.reason
    # and ClaudeCli never hands a key to `claude --bg`
    assert isinstance(found.token, ApiKey)
    with pytest.raises(ReleaseError, match="headless sessions only"):
        runner.claude().launch(tmp_path, "n", "p", None, found.token)
    assert runner.run_calls == [] and runner.run_in_calls == []


# S-100-10


def test_s100_10_claude_agents_stop_plugin_and_the_hooks_self_test_run_without_the_key(
    checkout: Git, tmp_path: Path
) -> None:
    finished = json.dumps([{"id": "old", "name": f"shipmill {REPO} x", "kind": "background", "state": "done"}])
    runner = Launcher(listed=finished)
    plugin = FakeRunner(checkout.root)
    seen: list[str | None] = []

    def plugin_run(cmd: list[str], cwd: Path) -> str:
        seen.append(os.environ.get(KEY_ENV))
        return plugin(cmd, cwd)

    def hooks() -> HookTest:
        seen.append(os.environ.get(KEY_ENV))
        return HookTest(None, None, "self-test: refused")

    host = replace(plugin_host(plugin, markers_of(checkout)), run=plugin_run)
    decision, launched, _, _ = gate(
        checkout,
        REPO,
        headless,
        runner.claude(),
        Reads(),
        NOW,
        Hold,
        FakeNotifier(),
        NO_PRUNE,
        login=lambda: LOGIN,
        started=lambda pid: None,
        new_session=lambda: SESSION,
        plugin=host,
        hooks=hooks,
        credential=lambda: key_of(key_file(tmp_path)),
    )
    assert (decision.action, launched) == (Action.LAUNCH, str(SESSION))
    # claude agents and claude stop ran through the gate's own runner, which takes no env
    assert [cmd[:2] for cmd in runner.run_calls][:1] == [["claude", "agents"]]
    assert all(cmd[:2] in (["claude", "agents"], ["claude", "stop"]) for cmd in runner.run_calls)
    assert runner.run_in_calls == []
    [(cmd, env)] = runner.spawned  # the only one with the key
    assert cmd[:2] == ["claude", "-p"] and env[KEY_ENV] == KEY
    assert plugin.calls and len(seen) == len(plugin.calls) + 1  # every plugin call, then the self-test
    assert KEY not in seen and os.environ.get(KEY_ENV) != KEY  # the gate never changes its own env


# S-100-11


@pytest.mark.parametrize(
    ("reply", "problem"),
    [
        ('{"loggedIn": false, "authMethod": "none"}', "claude auth status says not logged in"),
        (logged_in("oauth_token"), "claude auth status names auth method 'oauth_token', not the API key"),
        (logged_in("claude.ai"), "claude auth status names auth method 'claude.ai', not the API key"),
    ],
)
def test_s100_11_the_preflight_runs_with_the_key_and_refuses_a_reply_not_on_it(
    checkout: Git, tmp_path: Path, reply: str, problem: str
) -> None:
    path = key_file(tmp_path)
    asked: list[tuple[list[str], dict[str, str]]] = []

    def run_in(cmd: list[str], env: Mapping[str, str]) -> subprocess.CompletedProcess[str]:
        asked.append((cmd, dict(env)))
        return subprocess.CompletedProcess(cmd, 0, reply, "")

    def unasked(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        raise AssertionError("with a key the preflight never runs in the gate's own env")

    claude = FakeClaude()
    decision, launched, waiting, pruned = gate(
        checkout,
        REPO,
        headless,
        claude,
        Reads(),
        NOW,
        Hold,
        FakeNotifier(),
        NO_PRUNE,
        login=lambda: LOGIN,
        started=lambda pid: None,
        auth=preflight_auth(INHERITED, "/bin/claude", unasked, run_in),
        credential=lambda: key_of(path),
    )
    [(cmd, env)] = asked
    assert cmd == ["/bin/claude", *COMMAND[1:]] and env[KEY_ENV] == KEY and not set(KEY_DROPPED) & set(env)
    assert (decision.action, launched, claude.started) == (Action.CLAUDE_AUTH, None, [])
    line = tick_lines(decision, launched, waiting, pruned, False)[0]
    assert problem in line and line.endswith(f"fix: {key_rejected_fix(path)}")
    assert str(path) in line and "claude setup-token" not in line and "claude auth login" not in line
    assert cli._gate_exit(decision) == 2 and leaks(line) == set()


def test_s100_11_the_preflight_passes_on_the_key_and_the_usage_probe_runs_in_its_env(
    checkout: Git, tmp_path: Path
) -> None:
    path = key_file(tmp_path)
    envs: list[dict[str, str]] = []
    for reply in (logged_in(), logged_in(None)):  # an answer that names no method passes on loggedIn

        def run_in(cmd: list[str], env: Mapping[str, str], out: str = reply) -> subprocess.CompletedProcess[str]:
            envs.append(dict(env))
            return subprocess.CompletedProcess(cmd, 0, out, "")

        runner = Launcher()
        decision, launched, _, _ = gate(
            checkout,
            REPO,
            headless,
            runner.claude(INHERITED),
            Reads(),
            NOW,
            Hold,
            FakeNotifier(),
            NO_PRUNE,
            login=lambda: LOGIN,
            started=lambda pid: None,
            new_session=lambda: SESSION,
            auth=preflight_auth(INHERITED, "/bin/claude", run_in=run_in),
            credential=lambda: key_of(path),
        )
        assert (decision.action, launched) == (Action.LAUNCH, str(SESSION))
        assert decision.auth is not None and decision.auth.ok and leaks(decision.auth.line()) == set()
        (state_dir(checkout) / RECORD).unlink()
        (state_dir(checkout) / HANDED).unlink()
    probed: list[dict[str, str]] = []

    def usage(cmd: list[str], env: Mapping[str, str]) -> subprocess.CompletedProcess[str]:
        probed.append(dict(env))
        return subprocess.CompletedProcess(cmd, 0, "Current session: 24% used\n", "")

    assert usage_probe(INHERITED, "/bin/claude", usage)(read_key(KeySource(path))) is True
    for env in envs + probed:
        assert env[KEY_ENV] == KEY and env[SCRUB] == "1" and not set(KEY_DROPPED) & set(env)


# S-100-21


def test_s100_21_an_unsandboxed_key_gate_exits_2_naming_the_sandbox_and_never_opens_the_key(
    checkout: Git, tmp_path: Path
) -> None:
    home = tmp_path / "home"
    path = key_file(tmp_path).resolve()
    args = cli._parser().parse_args(["--repo", str(checkout.root), "gate", REPO, KEY_FLAG, str(path)])
    found = cli._gate_credential(args, home, Untouched())  # neither stat'd nor opened
    assert (found.kind, found.token) == (Kind.API_KEY, None) and found.refused is not None
    claude = stuck_session(checkout)  # a session the waiting step would stop
    decision, launched, lines_, record = tick(checkout, headless(), claude, found)
    assert (decision.action, launched, claude.started, claude.launched, claude.stopped) == (
        Action.CLAUDE_AUTH,
        None,
        [],
        [],
        [],
    )
    fix = f"reinstall the job with shipmill launchd {REPO} {SANDBOX_FLAG} {KEY_FLAG} {path}"
    assert "an API key file needs the sandbox: an unsandboxed session's Bash can read it" in lines_[0]
    assert lines_[0].endswith(f"; fix: {fix}")
    assert record["auth"] == "api-key" and cli._gate_exit(decision) == 2
    assert leaks("\n".join(lines_) + json.dumps(record) + repr(found)) == set()
    # the same gate with --sandbox reads the key and starts `claude -p` on it, as S-100-1 says
    args = cli._parser().parse_args(["--repo", str(checkout.root), "gate", REPO, SANDBOX_FLAG, KEY_FLAG, str(path)])
    found = cli._gate_credential(args, home)
    assert isinstance(found.token, ApiKey) and found.token.value == KEY
    runner = Launcher()
    decision, launched, _, record = sandboxed(checkout, home, runner.claude(INHERITED), found)
    assert decision.action is Action.LAUNCH and record["auth"] == "api-key"
    [(cmd, env)] = runner.spawned
    assert cmd[:2] == ["claude", "-p"] and (env[KEY_ENV], env[SCRUB]) == (KEY, "1")
    assert not set(KEY_DROPPED) & set(env)


# S-100-22


@pytest.mark.parametrize("mode", [0o600, 0o000])  # mode 000: a read would fail, and none is tried
@pytest.mark.parametrize("printed", [False, True], ids=["install", "print"])
def test_s100_22_launchd_refuses_the_key_without_the_sandbox_writing_no_plist(
    tmp_path: Path, mode: int, printed: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    path = key_file(tmp_path / "files", mode=mode).resolve()
    argv = ["--repo", str(tmp_path), "launchd", REPO, KEY_FLAG, str(path), *(["--print"] if printed else [])]
    args = cli._parser().parse_args(argv)
    before = sorted(tmp_path.rglob("*"))
    with pytest.raises(ReleaseError) as refused:  # exit 2, before the key file or the checkout is read
        cli._launchd(tmp_path, args)
    said = str(refused.value)
    assert f"{KEY_FLAG} needs {SANDBOX_FLAG}" in said and "can't be read" not in said
    assert said.endswith(f"fix: run shipmill launchd {REPO} {SANDBOX_FLAG} {KEY_FLAG} {path}")
    assert capsys.readouterr().out == "" and sorted(tmp_path.rglob("*")) == before


def test_s100_22_launchd_with_the_sandbox_writes_both_flags_and_cli_fix_keeps_both(tmp_path: Path) -> None:
    path = key_file(tmp_path)
    args = cli._parser().parse_args(["launchd", REPO, SANDBOX_FLAG, KEY_FLAG, str(path)])
    resolved = cli._job_key(args.anthropic_api_key)
    folder = tools(tmp_path / "bin")
    made = build(
        REPO,
        tmp_path / "gate",
        15,
        "x",
        [],
        tmp_path,
        folder,
        lambda _: False,
        sandbox=args.sandbox,
        anthropic_api_key=resolved,
    )
    plist = plistlib.loads(made.document)
    program = plist["ProgramArguments"]
    assert SANDBOX_FLAG in program and program[program.index(KEY_FLAG) + 1] == str(resolved)
    fixed = cli_fix(plist, REPO)
    assert SANDBOX_FLAG in fixed.split() and f"{KEY_FLAG} {resolved}" in fixed


def test_2104_the_token_readers_words_are_unchanged_beside_the_key(tmp_path: Path) -> None:
    """Spec 035's reader keeps its messages: the key's reader shares its checks, not its words"""
    home = tmp_path / "home"
    path = token_file(home, "sk-ant-oat01-Xx1Yy2 Zz3Ww4Vv5Uu6\n")
    refused = cli._credential(None, home).refused
    assert refused is not None and str(refused) == (
        f"{path} has whitespace in the token; fix: run claude setup-token and save the token to {path}"
    )
    assert home / DEFAULT == path
