"""#2219: the gate's prompt gives a session commands it can run as written.

Headless sessions shortened the state scripts' long versioned plugin path with `S=...; $S/...`,
which Claude Code denies; they removed tmp/ drafts, made folders, waited with Monitor or shell
loops, and read a product's other repos with plain gh. The prompt now names the scripts by their
absolute path in the install the session loads, the headless paragraph says how to do the rest,
and in a product it names `shipmill gh --product`. Spec 148 names each state read as its CLI
command at the plugin's pin instead of a script's path"""

import shlex
from pathlib import Path

from shipmill.domain.gate.plugin_install import Installed, Scope
from shipmill.domain.gate.prompt import StateScripts, headless_paragraph
from shipmill.domain.release.version import Version
from shipmill.policy.plugin import Loaded
from shipmill.policy.requires import running

from .prompt_text import bot_line, details_line, role_line
from .tick_parts import state_scripts

REPO = "romamo/demo"
LOGIN = "amy"
VERSION = "0.32.2"


def pinned(name: str, version: object = VERSION) -> list[str]:
    """A state read's CLI command at the plugin's pin (spec 148)"""
    return ["uvx", f"shipmill=={version}", "state", name]


def details_argv(text: str) -> list[str]:
    """The details line's command, from its "Run " to " for the details", split as a shell would"""
    (line,) = [line for line in text.splitlines() if line.startswith("Run ")]
    found, sep, _ = line.removeprefix("Run ").partition(" for the details")
    assert sep, line
    return shlex.split(found)


def loaded(version: str) -> Loaded:
    return Loaded(Path("/w"), Installed(Scope.USER, None, Version.parse(version)), None)


def test_s148_3_the_pin_is_the_plugins_unless_it_is_older_than_the_gate() -> None:
    gate_version = Version.parse("0.310.0")
    assert state_scripts(loaded("0.311.0"), gate_version) == StateScripts("0.311.0")  # the skills' pin
    assert state_scripts(loaded("0.310.0"), gate_version) == StateScripts("0.310.0")
    # a plugin older than the gate may predate `state`: the gate's own release has it
    assert state_scripts(loaded("0.300.0"), gate_version) == StateScripts("0.310.0")
    assert state_scripts(None, gate_version) == StateScripts("0.310.0")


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
