"""#2219: the gate's prompt gives a session commands it can run as written.

Headless sessions shortened the state scripts' long versioned plugin path with `S=...; $S/...`,
which Claude Code denies; they removed tmp/ drafts, made folders, waited with Monitor or shell
loops, and read a product's other repos with plain gh. The prompt now names the scripts by their
absolute path in the install the session loads, the headless paragraph says how to do the rest,
and in a product it names `shipmill gh --product`. Spec 148 names each state read as its CLI
command at the plugin's pin instead of a script's path"""

import json
import shlex
import subprocess
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill.agents import AgentsConfig, Mode
from shipmill.autonomy import Hold
from shipmill.domain.gate.plugin_install import CACHE, GateCli, Installed, Scope
from shipmill.domain.gate.prompt import StateScripts, headless_paragraph
from shipmill.forge.plugin_release import READ_MARKETPLACE
from shipmill.host.git import Git, state_dir
from shipmill.host.plugin import PluginHost
from shipmill.policy.plugin import Loaded
from shipmill.requires import running
from shipmill.store.gate_snapshot import SNAPSHOT
from shipmill.version import Version

from .old_tick import state_scripts
from .prompt_text import bot_line, details_line, role_line
from .test_gate import ISSUES, NO_PRUNE, NOW, FakeClaude
from .test_gate_plugin import marketplace
from .tick_cases import gate

REPO = "romamo/demo"
LOGIN = "amy"
VERSION = "0.32.2"
WATCH = Path("github-ship-watch") / "scripts" / "watch_state.py"
TRIAGE = Path("github-issue-triage") / "scripts" / "triage_state.py"


def plugin_root(folder: Path) -> Path:
    """An install's files: skills/ holding the two state scripts, under folder, a path with a space"""
    for script in (WATCH, TRIAGE):
        path = folder / "skills" / script
        path.parent.mkdir(parents=True)
        path.write_text("", encoding="utf-8")
    return folder


@dataclass
class Listing:
    """`claude plugin list --json` naming one user install, with installPath when path is given,
    and the marketplace's latest release"""

    path: Path | None = None
    error: str | None = None
    calls: list[list[str]] = field(default_factory=list)

    def __call__(self, cmd: list[str], cwd: Path) -> str:
        self.calls.append(cmd)
        if cmd[:3] == ["claude", "plugin", "list"]:
            if self.error is not None:
                return self.error
            entry = {"id": "shipmill@shipmill", "scope": "user", "version": VERSION}
            if self.path is not None:
                entry["installPath"] = str(self.path)
            return json.dumps([entry])
        if cmd == READ_MARKETPLACE:
            return marketplace(f"v{VERSION}")
        raise AssertionError(f"unexpected command {cmd}")


def host(listing: Listing, home: Path) -> PluginHost:
    cli = GateCli(Version.parse(VERSION), "uv tool upgrade shipmill")
    return PluginHost(listing, cli, lambda: None, home=home)


@pytest.fixture
def checkout(tmp_path: Path) -> Git:
    root = tmp_path / "demo"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    git = Git(root)
    git.run("remote", "add", "origin", f"https://github.com/{REPO}.git")
    return git


def config(mode: Mode) -> AgentsConfig:
    return AgentsConfig(prompt="/t", prs=False, retry_hours=24, mode=mode)


def launch(git: Git, mode: Mode, plugin: PluginHost | None) -> str:
    """The prompt of the one session a tick starts"""
    claude = FakeClaude()
    gate(
        git,
        REPO,
        lambda: config(mode),
        claude,
        lambda _: [ISSUES],
        NOW,
        Hold,
        NO_PRUNE,
        login=lambda: LOGIN,
        started=lambda _: "Tue Oct  6 10:09:01 2026",
        new_session=lambda: uuid.UUID(int=1),
        plugin=plugin,
    )
    [text] = [text for _, text in claude.launched] + [text for _, text, _, _ in claude.started]
    return text


def pinned(name: str, version: object = VERSION) -> list[str]:
    """A state read's CLI command at the plugin's pin (spec 148)"""
    return ["uvx", f"shipmill=={version}", "state", name]


def details_argv(text: str) -> list[str]:
    """The details line's command, from its "Run " to " for the details", split as a shell would"""
    (line,) = [line for line in text.splitlines() if line.startswith("Run ")]
    found, sep, _ = line.removeprefix("Run ").partition(" for the details")
    assert sep, line
    return shlex.split(found)


@pytest.mark.parametrize("mode", [Mode.HEADLESS, Mode.INTERACTIVE])
def test_2219_the_prompt_names_watch_state_as_a_pinned_command(checkout: Git, tmp_path: Path, mode: Mode) -> None:
    # proves: S-148-3 (the command a session copies as it is); the install, VERSION, is older than
    # the gate, so the line names the gate's own release, which has the command
    assert Version.parse(VERSION) < running()
    root = plugin_root(tmp_path / "Claude Code" / "shipmill" / VERSION)
    text = launch(checkout, mode, host(Listing(root), tmp_path / "home"))
    snapshot = str(state_dir(checkout).absolute() / SNAPSHOT)
    flags = ["--trusted-only"] if mode is Mode.HEADLESS else []
    assert details_argv(text) == [*pinned("watch", running()), REPO, "--snapshot", snapshot, *flags]
    assert "watch_state.py" not in text and "python" not in text


def test_2219_without_an_install_path_the_gates_version_is_named_over_an_older_install(
    checkout: Git, tmp_path: Path
) -> None:
    home = tmp_path / "home"
    plugin_root(home / CACHE / VERSION)
    text = launch(checkout, Mode.HEADLESS, host(Listing(), home))
    assert details_argv(text)[:4] == pinned("watch", running())


def loaded(version: str) -> Loaded:
    return Loaded(Path("/w"), Installed(Scope.USER, None, Version.parse(version)), None)


def test_s148_3_the_pin_is_the_plugins_unless_it_is_older_than_the_gate() -> None:
    gate_version = Version.parse("0.310.0")
    assert state_scripts(loaded("0.311.0"), gate_version) == StateScripts("0.311.0")  # the skills' pin
    assert state_scripts(loaded("0.310.0"), gate_version) == StateScripts("0.310.0")
    # a plugin older than the gate may predate `state`: the gate's own release has it
    assert state_scripts(loaded("0.300.0"), gate_version) == StateScripts("0.310.0")
    assert state_scripts(None, gate_version) == StateScripts("0.310.0")


@pytest.mark.parametrize("case", ["read failed", "no plugin read"])
def test_2219_an_install_that_cant_be_read_names_the_gates_own_version(
    checkout: Git, tmp_path: Path, case: str
) -> None:
    plugin = {"read failed": host(Listing(error="not json"), tmp_path / "home"), "no plugin read": None}[case]
    text = launch(checkout, Mode.HEADLESS, plugin)  # the tick still starts the session
    assert details_argv(text)[:6] == [*pinned("watch", running()), REPO, "--snapshot"]


def test_2219_the_bot_and_role_lines_name_both_commands(tmp_path: Path) -> None:
    scripts = StateScripts(VERSION)
    triage, watch = shlex.join(pinned("triage")), shlex.join(pinned("watch"))
    bot = bot_line("shipmill-amy[bot]", scripts)
    assert f"pass --bot-login 'shipmill-amy[bot]' to {triage} and {watch}, so" in bot
    assert f"to {triage} and {watch} when you read the state again" in role_line([], scripts)
    snapshot = Path("/w/snapshot.json")
    flags = ["--bot-login", "x[bot]"]
    line = details_line(REPO, snapshot, flags, scripts)
    assert details_argv(line) == [*pinned("watch"), REPO, "--snapshot", str(snapshot), *flags]
    # none read: the gate's own version
    assert state_scripts(None) == StateScripts(str(running()))


def test_2219_the_headless_paragraph_says_how_to_keep_files_and_wait() -> None:
    paragraph = headless_paragraph(LOGIN)
    assert "tmp/" in paragraph and "rm" in paragraph and "mkdir" in paragraph and "Write" in paragraph
    assert "gh run watch" in paragraph and "pr_gate.py --wait" in paragraph and "run_in_background" in paragraph
    assert "never Monitor or a shell loop" in paragraph
    assert "--product" not in paragraph
    # spec 062's sentence stays last
    assert paragraph.endswith(
        " Before you end, every request to @amy in your final message is an issue or a needs-decision question on"
        " GitHub."
    )


def test_2219_the_interactive_prompt_gets_no_headless_advice(checkout: Git, tmp_path: Path) -> None:
    text = launch(checkout, Mode.INTERACTIVE, None)
    assert "mkdir" not in text and "Monitor" not in text


PRODUCTS = {
    "component": '[agents]\nprompt = "/t"\napp_id = 1\n\n[product]\nhome = "romamo/home"\n',
    "home": '[agents]\nprompt = "/t"\napp_id = 1\n\n[product]\nrepos = ["romamo/web"]\n',
    # a component may leave app_id out, and its `shipmill gh --product` then exits 2 (D-84)
    "component without an App": '[product]\nhome = "romamo/home"\n',
}
WITH_APP = ("component", "home")


def in_product(git: Git, kind: str) -> Git:
    config_file = git.root / ".github" / "shipmill.toml"
    config_file.parent.mkdir()
    config_file.write_text(PRODUCTS[kind], encoding="utf-8")
    return git


@pytest.mark.parametrize("kind", WITH_APP)
def test_2219_in_a_product_the_headless_prompt_names_gh_product(checkout: Git, tmp_path: Path, kind: str) -> None:
    root = plugin_root(tmp_path / "install")
    text = launch(in_product(checkout, kind), Mode.HEADLESS, host(Listing(root), tmp_path / "home"))
    # the plugin's pin, as its skills run the CLI (D-50)
    assert f"`uvx shipmill=={VERSION} gh --product <owner/name> <gh command>`" in text
    assert text.endswith(headless_paragraph(LOGIN, f"uvx shipmill=={VERSION} gh --product"))


def test_2219_with_no_install_resolved_the_gates_own_version_pins_gh_product(checkout: Git) -> None:
    text = launch(in_product(checkout, "component"), Mode.HEADLESS, None)
    assert f"`uvx shipmill=={running()} gh --product <owner/name> <gh command>`" in text


def test_2219_an_interactive_prompt_in_a_product_names_no_gh_product(checkout: Git) -> None:
    assert "--product" not in launch(in_product(checkout, "component"), Mode.INTERACTIVE, None)


def test_2219_outside_a_product_the_prompt_names_no_gh_product(checkout: Git) -> None:
    assert "--product" not in launch(checkout, Mode.HEADLESS, None)


def test_2219_a_component_without_an_app_names_no_gh_product(checkout: Git) -> None:
    # its gh --product needs [agents] app_id, and plain gh reads as the host's login there
    assert "--product" not in launch(in_product(checkout, "component without an App"), Mode.HEADLESS, None)
