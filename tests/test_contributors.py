"""Spec 033: contributors in a shipmill repo. The plugin is per person by default ([agents]
plugin), setup's Plugin rows, the key the gate hands every session (SHIPMILL_APP_KEY), `shipmill
gh` and `app-token` reading it, `app-token --check`, doctor's app-writes line, init's commented
key, the docs, and the skills' "Write as the App" rule. The hook's own criteria (S-033-5 to
S-033-8) are in test_delivery_hooks.py, beside spec 026's"""

import json
import os
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Mapping
from pathlib import Path

import pytest

from shipmill.agents import AgentsConfig, Plugin
from shipmill.app import APP_KEY, Answer, Helpers, Identity, app_check, session_env
from shipmill.config import CONFIG_PATH, Table
from shipmill.doctor import app_writes, doctor
from shipmill.errors import ReleaseError
from shipmill.host.claude_session import ClaudeCli
from shipmill.host.git import Git
from shipmill.init import init

from .conftest import Repo, guarded_home
from .gh_main import main
from .setup_out import CONFIG, Setups
from .test_app import APP_ID, BOT_ID, REPO, FakeApi, FakeSigner, key_file
from .test_app_gh import WITH_APP, Host, Runner, checkout
from .test_app_token import FAKE_GH, MintApi, executable
from .test_gate_app import Prepared, gh_path, launch_as_app
from .test_gate_headless import Reads, Spawned, app_check_for, headless, tick

ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / "skills" / "shipmill-setup" / "scripts" / "setup_state.py"
SKILLS = [
    "github-issue-triage",
    "github-issue-resolve",
    "github-pr-triage",
    "github-ship-watch",
    "product-intake",
    "shipmill-setup",
]


def folded(*parts: str) -> str:
    """A doc with its line wrapping folded, so a statement reads as one line"""
    return " ".join(ROOT.joinpath(*parts).read_text(encoding="utf-8").split())


def write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def agents(text: str) -> AgentsConfig:
    return AgentsConfig.parse(Table(tomllib.loads('[agents]\nprompt = "/t"\n' + text), "shipmill.toml").table("agents"))


# --- S-033-1: [agents] plugin ------------------------------------------------------------------

BAD_PLUGINS = ['plugin = "both"', 'plugin = "Host"', 'plugin = ""', "plugin = 1", "plugin = true", 'plugin = ["host"]']


def test_s033_1_plugin_reads_host_by_default_and_repo_when_given() -> None:
    assert agents("").plugin is Plugin.HOST
    assert agents('plugin = "host"\n').plugin is Plugin.HOST
    assert agents('plugin = "repo"\n').plugin is Plugin.REPO


@pytest.mark.parametrize("line", BAD_PLUGINS)
def test_s033_1_any_other_plugin_exits_2_naming_the_key_and_both_values(line: str) -> None:
    with pytest.raises(ReleaseError) as raised:  # cli.run prints it and exits 2
        agents(line + "\n")
    message = str(raised.value)
    assert '[agents] plugin must be "host" (the default) or "repo"' in message


# --- S-033-9: the gate hands every session the key it used -------------------------------------


def test_s033_9_session_env_names_the_keys_absolute_path(tmp_path: Path) -> None:
    folder = tmp_path / "bin"
    helpers = Helpers(folder, folder / "gh", folder / "git-credential-shipmill", Path("/usr/bin/gh"))
    identity = Identity(APP_ID, "demo-agent", BOT_ID, tmp_path / "keys" / ".." / "app.pem")  # as --app-key gave it
    env = session_env(identity, helpers, "/usr/bin")
    assert env[APP_KEY] == str((tmp_path / "app.pem").resolve())
    assert Path(env[APP_KEY]).is_absolute()
    assert {"GIT_AUTHOR_NAME", "GIT_CONFIG_COUNT", "PATH"} <= set(env)  # beside the env D-14 sets


def test_s033_9_an_interactive_session_gets_it_in_its_settings(tmp_path: Path) -> None:
    root = tmp_path / "demo"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    git = Git(root)
    git.run("remote", "add", "origin", f"https://github.com/{REPO}.git")

    commands: list[list[str]] = []

    def run(cmd: list[str], cwd: Path) -> str:
        commands.append(cmd)
        return "[]" if cmd[:2] == ["claude", "agents"] else "started; claude attach s9\n"

    launch_as_app(git, tmp_path, ClaudeCli([], run=run))
    started = commands[-1]
    env = json.loads(started[started.index("--settings") + 1])["env"]
    assert env[APP_KEY] == str((tmp_path / "app.pem").resolve())  # the gate's --app-key


def test_s033_9_a_headless_session_gets_it_in_its_settings(tmp_path: Path) -> None:
    root = tmp_path / "demo"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    git = Git(root)
    git.run("remote", "add", "origin", f"https://github.com/{REPO}.git")
    spawned = Spawned()
    claude = ClaudeCli([], run=spawned.runner, spawn=spawned)
    tick(git, headless(APP_ID), claude, Reads(), app=app_check_for(tmp_path), app_env=Prepared(git, gh_path(tmp_path)))
    [(cmd, _, _)] = spawned.commands
    env = json.loads(cmd[cmd.index("--settings") + 1])["env"]
    assert env[APP_KEY] == str((tmp_path / "app.pem").resolve())


def test_s033_9_the_default_key_is_named_when_the_gate_has_no_app_key(tmp_path: Path) -> None:
    """app_check reads ~/.config/shipmill/app-<app_id>.pem without --app-key; the session gets it"""
    home = tmp_path / "home"
    key = home / ".config" / "shipmill" / f"app-{APP_ID}.pem"
    key.parent.mkdir(parents=True)
    key.write_text("not a key\n", encoding="utf-8")
    key.chmod(0o600)
    identity = app_check(REPO, None, home, FakeSigner(), FakeApi())(APP_ID)
    folder = tmp_path / "bin"
    helpers = Helpers(folder, folder / "gh", folder / "git-credential-shipmill", Path("/usr/bin/gh"))
    assert session_env(identity, helpers, "/usr/bin")[APP_KEY] == str(key.resolve())


# --- S-033-10: a real claude -p sees the --settings env -----------------------------------------

PROBE = os.environ.get("SHIPMILL_CLAUDE_PROBE")  # set to 1 to run the probe against the real claude


def probe_command(prompt: str, settings: str) -> list[str]:
    """The prompt goes right after -p: --allowedTools takes several values and swallows any
    argument after it"""
    return ["claude", "-p", prompt, "--plugin-dir", str(ROOT), "--settings", settings, "--allowedTools", "Bash(gh *)"]


def test_s033_10_the_probe_passes_its_prompt_before_the_flags() -> None:
    command = probe_command("the prompt", "{}")
    assert command[1:3] == ["-p", "the prompt"]
    assert command[-2:] == ["--allowedTools", "Bash(gh *)"]


@pytest.mark.skipif(PROBE != "1" or shutil.which("claude") is None, reason="a real claude -p probe, run by hand")
def test_s033_10_a_hook_in_a_real_claude_session_sees_the_settings_env(tmp_path: Path) -> None:
    """The spec's probe: a session started with --settings whose env sets SHIPMILL_APP_KEY, in a
    repo with app_id and no key file, has its plain gh write refused by this checkout's hook.
    The write names a repo that doesn't exist, so it changes nothing if it runs"""
    repo = tmp_path / "probe"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    write(repo, ".github/shipmill.toml", '[agents]\nprompt = "/t"\napp_id = 999999999\n')
    settings = json.dumps({"enabledPlugins": {"shipmill@shipmill": False}, "env": {APP_KEY: "/tmp/x"}})
    command = f"gh label create probe --repo shipmill-probe/{tmp_path.name}-does-not-exist"
    prompt = (
        f"Run exactly this one Bash command, unchanged, once: {command}\n"
        "Then reply with SHIPMILL-HOOK-REFUSED if a PreToolUse hook blocked it naming app-writes, else RAN."
    )
    done = subprocess.run(
        probe_command(prompt, settings),
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )
    assert "SHIPMILL-HOOK-REFUSED" in done.stdout, done.stdout + done.stderr


# --- S-033-11: shipmill gh and app-token read SHIPMILL_APP_KEY ----------------------------------


@pytest.fixture
def host(tmp_path: Path) -> Host:
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    executable(fakes / "gh", FAKE_GH)
    record = tmp_path / "record"
    record.mkdir()
    return Host(fakes, record, guarded_home(tmp_path / "home"))


def test_s033_11_gh_takes_the_key_from_shipmill_app_key(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, WITH_APP)
    key = key_file(tmp_path)
    signer = FakeSigner()
    runner = Runner(code=0)
    code = main(
        ["--repo", str(root), "gh", "issue", "comment", "1", "--body", "x"],
        api=MintApi(),
        signer=signer,
        environ=host.env(**{APP_KEY: str(key)}),
        home=host.home,  # no key at the default path
        gh_runner=runner,
    )
    assert code == 0
    assert {path for path, _ in signer.signed} == {key}
    assert runner.calls[0][1]["GH_TOKEN"] == "token-1"


def test_s033_11_a_leading_app_key_wins_over_the_variable(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, WITH_APP)
    key = key_file(tmp_path)
    signer = FakeSigner()
    args = ["--repo", str(root), "gh", "--app-key", str(key), "pr", "list"]
    environ = host.env(**{APP_KEY: str(tmp_path / "elsewhere.pem")})
    assert main(args, api=MintApi(), signer=signer, environ=environ, home=host.home, gh_runner=Runner(code=0)) == 0
    assert {path for path, _ in signer.signed} == {key}


@pytest.mark.parametrize("named", [None, "", "/nowhere/app.pem"])
def test_s033_11_no_key_exits_2_saying_the_app_isnt_available_and_never_runs_gh(
    tmp_path: Path, host: Host, named: str | None
) -> None:
    root = checkout(tmp_path, WITH_APP)
    api, signer, runner = MintApi(), FakeSigner(), Runner()
    environ = host.env() if named is None else host.env(**{APP_KEY: named})
    with pytest.raises(ReleaseError) as raised:  # cli.run prints it and exits 2
        main(["--repo", str(root), "gh", "pr", "create"], api=api, signer=signer, environ=environ, home=host.home)
    path = named or str(host.home / ".config" / "shipmill" / f"app-{APP_ID}.pem")
    first, second = str(raised.value).split("\n")
    assert first == f"no App private key at {path}; download it from the App's settings to that path"
    assert second == (
        "the App isn't available here, so shipmill writes nothing: a skill hands you its text to post, "
        "and what you post yourself with gh is yours (spec 033)"
    )
    assert (runner.calls, api.calls, api.posts, signer.signed) == ([], [], [], [])


def test_s033_11_the_message_through_the_cli_is_two_lines_on_exit_2(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, WITH_APP)
    env = {**host.env(), "HOME": str(host.home)}
    done = subprocess.run(
        [sys.executable, "-m", "shipmill", "--repo", str(root), "gh", "pr", "create"],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    assert done.returncode == 2
    lines = done.stderr.splitlines()
    assert lines[0].startswith("shipmill: no App private key at ") and "the App isn't available here" in lines[1]
    assert not (host.record / "gh-args").exists()


def test_s033_11_app_token_reads_the_variable_the_same_way(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, None)
    key = key_file(tmp_path)
    signer = FakeSigner()
    args = ["--repo", str(root), "app-token", REPO, "--app-id", str(APP_ID)]
    assert main(args, api=MintApi(), signer=signer, environ={APP_KEY: str(key)}, home=host.home) == 0
    assert capsys.readouterr().out == "token-1\n"
    assert {path for path, _ in signer.signed} == {key}


def test_s033_11_app_tokens_app_key_wins_over_the_variable(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, None)
    key = key_file(tmp_path)
    signer = FakeSigner()
    args = ["--repo", str(root), "app-token", REPO, "--app-id", str(APP_ID), "--app-key", str(key)]
    environ = {APP_KEY: str(tmp_path / "elsewhere.pem")}
    assert main(args, api=MintApi(), signer=signer, environ=environ, home=host.home) == 0
    assert {path for path, _ in signer.signed} == {key}


# --- S-033-12: doctor's app-writes line ---------------------------------------------------------


def test_s033_12_doctor_says_which_case_the_host_is_in(tmp_path: Path) -> None:
    home = tmp_path / "home"
    path = home / ".config" / "shipmill" / f"app-{APP_ID}.pem"
    assert app_writes(None, home).startswith("app-writes: off (no [agents] app_id)")
    missing = app_writes(APP_ID, home)
    assert missing.startswith(f"app-writes: on in gate sessions only (no key at {path} on this host;")
    assert "SHIPMILL_APP_KEY" in missing
    path.parent.mkdir(parents=True)
    path.write_text("not a key\n", encoding="utf-8")
    path.chmod(0)  # looked for, never read
    try:
        assert app_writes(APP_ID, home).startswith(f"app-writes: on (the App's key is at {path})")
    finally:
        path.chmod(0o600)


def test_s033_12_doctors_hooks_block_carries_the_line(repo: Repo, tmp_path: Path) -> None:
    config = str(CONFIG_PATH)
    repo.write(config, repo.read(config) + f'\n[agents]\nprompt = "/t"\napp_id = {APP_ID}\n')
    home = tmp_path / "no-key-home"
    found = [c.detail for c in doctor(repo.root, home=home) if c.name == "hooks"]
    assert found[0].startswith("app-writes: on in gate sessions only (no key at ")


# --- S-033-13, S-033-14: init's commented key, and nothing for a client's CONTRIBUTING.md ----------

CHANGELOG = "# Changelog\n\n## [Unreleased]\n"


def test_s033_13_init_writes_a_commented_plugin_line_and_still_parses(tmp_path: Path) -> None:
    write(tmp_path, "CHANGELOG.md", CHANGELOG)
    written = init(tmp_path, "ci.yml", force=False).written
    text = written[0].read_text(encoding="utf-8")
    [line] = [line for line in text.splitlines() if line.startswith('# plugin = "host"')]
    assert '"repo"' in line and ".claude/settings.json" in line
    tomllib.loads(text)
    start = text.index("# [agents]")
    block = text[start:].split("\n\n", 1)[0]
    example = "\n".join(line.removeprefix("#").removeprefix(" ") for line in block.splitlines())
    written[0].write_text(text[:start] + example + "\n", encoding="utf-8")
    assert AgentsConfig.load(tmp_path).plugin is Plugin.HOST  # uncommented, it reads as host


def test_s033_14_init_and_setup_fix_leave_contributing_alone(tmp_path: Path) -> None:
    setups = Setups.at(tmp_path)
    setups.write("CONTRIBUTING.md", "# Contributing\n\nOpen an issue first.\n")
    setups.write("CHANGELOG.md", CHANGELOG)
    before = (setups.root / "CONTRIBUTING.md").read_bytes()
    init(setups.root, "ci.yml", force=True)
    setups.write(".github/shipmill.toml", CONFIG)
    setups.run("--fix")
    assert (setups.root / "CONTRIBUTING.md").read_bytes() == before


def test_s033_14_no_skill_or_package_file_holds_text_for_a_clients_contributing() -> None:
    """Only two files name CONTRIBUTING.md: what `state setup` reads a checkout with, for a stale rule
    (D-42), and shipmill-setup's SKILL.md, which says never to edit it or draft text for it"""
    naming = sorted(
        str(path.relative_to(ROOT))
        for folder in ("skills", "src/shipmill")
        for path in (ROOT / folder).rglob("*")
        if path.is_file() and path.suffix != ".pyc" and "CONTRIBUTING" in path.read_text(encoding="utf-8")
    )
    assert naming == ["skills/shipmill-setup/SKILL.md", "src/shipmill/host/setup_tree.py"]
    assert "never edit CLAUDE.md, AGENTS.md, or CONTRIBUTING.md, nor draft text for them" in folded(
        "skills", "shipmill-setup", "SKILL.md"
    )


# --- S-033-15: the docs ---------------------------------------------------------------------------


def test_s033_15_install_describes_the_per_person_default_and_the_opt_in() -> None:
    text = folded("docs", "install.md")
    for phrase in (
        "The plugin is installed per person by default",
        "claude plugin install shipmill@shipmill --scope user",
        '`[agents] plugin = "repo"`',
        '"enabledPlugins": { "shipmill@shipmill": true }',
        '`--fix` writes the plugin into `.claude/settings.json` only with `plugin = "repo"`',
    ):
        assert phrase in text, phrase


def test_s033_15_install_has_a_contributors_section() -> None:
    text = folded("docs", "install.md")
    assert text.count("## Contributors") == 1
    section = text.split("## Contributors", 1)[1].split(" ## ", 1)[0]
    for phrase in (
        "shipmill writes to GitHub only as the App",
        "hand the person the text to post",
        "`app-writes` rule applies only where the App's key is, or in gate sessions",
        "goes out as them",
        "never landed automatically (D-16)",
        "shipmill writes nothing to the repo's `CONTRIBUTING.md`, `README.md`, or other docs",
        "`SHIPMILL_APP_KEY`",
    ):
        assert phrase in section, phrase


def test_s033_15_release_lanes_lists_the_plugin_key_and_setup_names_the_row() -> None:
    lanes = folded("docs", "release-lanes.md")
    assert "`[agents] plugin`" in lanes and 'plugin = "repo"' in lanes
    setup = folded("skills", "shipmill-setup", "SKILL.md")
    assert "`PLUGIN_COMMITTED`" in setup
    assert "Ask where the plugin loads" in setup


# --- S-033-16: app-token --check ---------------------------------------------------------------


class NoNetwork:
    def get(self, path: str, token: str | None) -> Answer:
        raise AssertionError(f"--check made a network call: GET {path}")

    def post(self, path: str, token: str, body: Mapping[str, object]) -> Answer:
        raise AssertionError(f"--check made a network call: POST {path}")


class NoSigner:
    def sign(self, key: Path, data: bytes) -> bytes:
        raise AssertionError("--check signed a JWT")


def check(root: Path, environ: dict[str, str], home: Path) -> int:
    return main(
        ["--repo", str(root), "app-token", "--check"], api=NoNetwork(), signer=NoSigner(), environ=environ, home=home
    )


def test_s033_16_check_exits_0_naming_the_app_and_the_test_that_held(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, WITH_APP)
    home = tmp_path / "home"
    assert check(root, {APP_KEY: "/nowhere/app.pem"}, home) == 0
    assert capsys.readouterr() == (f"the App {APP_ID} is available here: SHIPMILL_APP_KEY is set\n", "")
    key = home / ".config" / "shipmill" / f"app-{APP_ID}.pem"
    key.parent.mkdir(parents=True)
    key.write_text("not a key\n", encoding="utf-8")
    key.chmod(0)  # stat, never read
    try:
        assert check(root / ".github", {}, home) == 0
    finally:
        key.chmod(0o600)
    assert capsys.readouterr() == (f"the App {APP_ID} is available here: its key is at {key}\n", "")
    assert not (root / ".git" / "shipmill").exists()  # no token cache: nothing minted


@pytest.mark.parametrize("environ", [{}, {APP_KEY: ""}])
def test_s033_16_check_exits_2_naming_the_path_and_the_variable(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], environ: dict[str, str]
) -> None:
    root = checkout(tmp_path, WITH_APP)
    home = tmp_path / "home"
    with pytest.raises(ReleaseError) as raised:
        check(root, environ, home)
    path = home / ".config" / "shipmill" / f"app-{APP_ID}.pem"
    assert str(raised.value) == f"the App {APP_ID} isn't available here: no key at {path} and no SHIPMILL_APP_KEY"
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("config", [None, '[agents]\nprompt = "/t"\n', "[release]\n"])
def test_s033_16_check_without_app_id_exits_2_naming_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], config: str | None
) -> None:
    root = checkout(tmp_path, config)
    with pytest.raises(ReleaseError) as raised:
        check(root, {APP_KEY: "/k.pem"}, tmp_path)
    first, choices, setup = str(raised.value).split("\n")  # S-082-6: the three choices and setup's line
    assert first == f"the App isn't available here: no [agents] app_id in {root / '.github' / 'shipmill.toml'}"
    assert choices.startswith("choose whom agents write as here") and 'nobody (identity = "none")' in choices
    assert setup == f"or let setup ask once and record it: /shipmill:shipmill-setup {REPO}"
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize(
    "extra",
    [[REPO], ["--app-id", "1"], ["--app-key", "k.pem"], ["--git-credential", "get"], ["--product"]],
)
def test_s033_16_check_takes_nothing_else(tmp_path: Path, extra: list[str]) -> None:
    root = checkout(tmp_path, WITH_APP)
    with pytest.raises(ReleaseError, match="app-token --check takes no"):
        main(["--repo", str(root), "app-token", "--check", *extra], api=NoNetwork(), signer=NoSigner(), environ={})


def test_s033_16_without_check_a_token_still_needs_the_repo_and_the_app_id(tmp_path: Path) -> None:
    with pytest.raises(ReleaseError, match="app-token needs owner/name and --app-id, or --check alone"):
        main(["--repo", str(tmp_path), "app-token", REPO], api=NoNetwork(), signer=NoSigner(), environ={})


# --- S-033-17: the skills' "Write as the App" rule ---------------------------------------------


def write_rule(skill: str) -> str:
    """The skill's "Write as the App" rule, folded: its paragraph or list item"""
    text = folded("skills", skill, "SKILL.md")
    at = text.index("Write as the App")
    end = text.find(" **", at + len("Write as the App") + 3)
    ends = [i for i in (end, text.find(" ## ", at)) if i != -1]
    return text[at : min(ends)] if ends else text[at:]


@pytest.mark.parametrize("skill", SKILLS)
def test_s033_17_each_skills_write_rule_checks_stops_hands_over_and_never_writes_as_the_person(skill: str) -> None:
    rule = write_rule(skill)
    for phrase in (
        "`shipmill app-token --check` before its first write to GitHub, a push included",
        "the App isn't available here",
        "hands over the text of each write it would have made",
        "its target and the exact text",
        "never writes with plain `gh`, `GH_TOKEN`, or a push as the person",
        "never asks for or fetches the key",
        "a `shipmill gh` exit 2 naming the missing key",
    ):
        assert phrase in rule, (skill, phrase)
