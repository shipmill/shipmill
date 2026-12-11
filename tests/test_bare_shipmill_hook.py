"""#2498, D-160: the delivery hook refuses a bare shipmill in every repo with the pinned command
to run instead, and the SessionStart hook says when the shipmill on PATH differs from the plugin"""

import io
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

import pytest

from .test_delivery_hooks import (
    APP,
    DELIVERY,
    HOOKS_JSON,
    PINNED,
    RELEASE_ONLY,
    ROOT,
    SCRIPT,
    SHIPMILL,
    Sandbox,
    allowed,
    bash,
    fixture,
    git_repo,
    refused,
)

VERSION = PINNED.removeprefix("shipmill==")
BARE = ("bare-shipmill", "D-160")


@pytest.fixture(scope="module")
def box(tmp_path_factory: pytest.TempPathFactory) -> Sandbox:
    base = tmp_path_factory.mktemp("bare-shipmill")
    outside = base / "outside"
    outside.mkdir()
    return Sandbox(
        app=git_repo(base / "app", APP),
        agents=git_repo(base / "agents", "[agents]\nprs = true\n"),
        release=git_repo(base / "release", RELEASE_ONLY),
        bare=git_repo(base / "bare", None),
        outside=outside,
    )


def test_2498_a_bare_shipmill_is_refused_with_the_pinned_command_in_a_repo_without_a_config(box: Sandbox) -> None:
    for where in (box.bare, box.release, box.outside, box.agents):
        instead = refused(bash("shipmill gh issue view 1", where), *BARE)
        assert instead == [*SHIPMILL, "gh", "issue", "view", "1"]
    result = bash("shipmill gh issue view 1", box.bare)
    assert result.stderr == (
        "shipmill hook bare-shipmill: shipmill gh issue view 1\n"
        "Rule: a session runs shipmill at the plugin's version, uvx shipmill==<version>, never a bare shipmill from"
        " PATH, in every repo (D-160)\n"
        f"Instead: uvx {PINNED} gh issue view 1\n"
    )


@pytest.mark.parametrize(
    ("command", "instead"),
    [
        ("/usr/local/bin/shipmill status --summary", f"uvx {PINNED} status --summary"),
        ("~/.local/bin/shipmill --version", f"uvx {PINNED} --version"),
        ("shipmill", f"uvx {PINNED}"),
        ("env FOO=1 shipmill gh pr view 2", f"FOO=1 uvx {PINNED} gh pr view 2"),
        ("FOO=1 shipmill doctor", f"FOO=1 uvx {PINNED} doctor"),
    ],
)
def test_2498_a_path_or_a_prefix_is_still_a_bare_shipmill(box: Sandbox, command: str, instead: str) -> None:
    assert refused(bash(command, box.bare), *BARE) == shlex.split(instead)


@pytest.mark.parametrize(
    "command",
    [
        "cd sub && shipmill gh issue view 1",
        "git status; shipmill gh issue view 1",
        "ls | shipmill gh issue view 1",
        "(shipmill gh issue view 1)",
    ],
)
def test_2498_a_chained_bare_shipmill_is_refused_as_the_hook_parses_commands(box: Sandbox, command: str) -> None:
    assert refused(bash(command, box.bare), *BARE) == [*SHIPMILL, "gh", "issue", "view", "1"]


@pytest.mark.parametrize(
    "command",
    [
        f"uvx {PINNED} gh issue view 1",
        "uvx --from ./shipmill shipmill gh issue view 1",
        "uvx --from git+https://github.com/shipmill/shipmill@v0 shipmill status",
        "uv run shipmill gh issue view 1",
        "uv run --no-project shipmill status",
        "uvx shipmill gh issue view 1",  # an unpinned uvx stays allowed (#2498's Out of scope)
        "which shipmill",
        "command -v shipmill",
        "uv tool install shipmill",
        "echo shipmill",
        "ls shipmill-notes",
    ],
)
def test_2498_a_command_that_names_its_release_passes(box: Sandbox, command: str) -> None:
    for where in (box.bare, box.outside, box.app):
        allowed(bash(command, where))


def test_2498_an_earlier_rule_keeps_its_name_and_its_instead_line_is_pinned(box: Sandbox) -> None:
    instead = refused(bash("shipmill gh pr merge 7 -r", box.app), "rebase-merge", "D-96")
    assert instead == [*SHIPMILL, "gh", "pr", "merge", "7", "--squash"]


def test_2498_a_broken_config_names_the_pinned_command(box: Sandbox, tmp_path: Path) -> None:
    root = git_repo(tmp_path / "broken", "[agents\n")
    result = bash("shipmill gh pr merge 7 --squash", root)  # a merge: a rule guards it, so the config is read
    assert result.returncode == 2
    assert result.stderr.splitlines()[0] == "shipmill hook config: shipmill gh pr merge 7 --squash"
    assert result.stderr.splitlines()[2].endswith(f"then run: uvx {PINNED} gh pr merge 7 --squash")


def test_2498_the_script_as_a_process_answers_alike(box: Sandbox) -> None:
    data = fixture("bash-read.json", box.bare, "shipmill gh issue view 1")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "pre"], input=json.dumps(data), cwd=box.bare, capture_output=True, text=True
    )
    assert refused(result, *BARE) == [*SHIPMILL, "gh", "issue", "view", "1"]


# --- The SessionStart notice -----------------------------------------------------------------

STUB = "#!/bin/sh\n{body}\n"


def stub(folder: Path, body: str) -> Path:
    """A folder holding a shipmill that runs body"""
    folder.mkdir()
    program = folder / "shipmill"
    program.write_text(STUB.format(body=body), encoding="utf-8")
    program.chmod(0o755)
    return folder


def start(path: Path | str) -> subprocess.CompletedProcess[str]:
    """delivery.py start's main in process, with PATH alone in its environment"""
    stdout, stderr = io.StringIO(), io.StringIO()
    code = DELIVERY.main(["start"], io.StringIO("{}"), stderr, env={"PATH": str(path)}, stdout=stdout)
    return subprocess.CompletedProcess(["delivery.py", "start"], code, stdout.getvalue(), stderr.getvalue())


def test_2498_a_shipmill_on_path_of_another_version_prints_both_and_the_command(tmp_path: Path) -> None:
    folder = stub(tmp_path / "bin", "echo 'shipmill 0.1.0'")
    result = start(folder)
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout == (
        f"shipmill: the shipmill on PATH ({folder / 'shipmill'}) is 0.1.0, while this session's plugin pins"
        f" {VERSION}; in this session run the CLI as `uvx shipmill=={VERSION} <command>`, never a bare shipmill"
        " (the delivery hook refuses one)\n"
    )


@pytest.mark.parametrize(
    "body",
    [
        f"echo 'shipmill {VERSION}'",  # the same version
        "exit 1",  # a shipmill that fails
        "echo 'something else'",  # one that prints something else
        "sleep 5",  # one past the timeout
    ],
)
def test_2498_the_same_version_or_an_unreadable_one_says_nothing(tmp_path: Path, body: str) -> None:
    began = time.monotonic()
    result = start(stub(tmp_path / "bin", body))
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    assert time.monotonic() - began < 2


def test_2498_no_shipmill_on_path_says_nothing(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    assert start(empty).returncode == 0
    assert (start(empty).stdout, start("").stdout) == ("", "")


def test_2498_hooks_json_runs_the_start_mode_through_the_shell(tmp_path: Path) -> None:
    hooks = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))["hooks"]
    [entry] = hooks["SessionStart"]
    [declared] = entry["hooks"]
    assert entry["matcher"] == "startup|resume" and declared["timeout"] <= 5
    folder = stub(tmp_path / "bin", "echo 'shipmill 0.1.0'")
    env = {**os.environ, "CLAUDE_PLUGIN_ROOT": str(ROOT)}
    env["PATH"] = os.pathsep.join([str(folder), env.get("PATH", "")])
    shown = subprocess.run(
        ["/bin/sh", "-c", declared["command"]], input="{}", env=env, capture_output=True, text=True, timeout=10
    )
    assert shown.returncode == 0 and f"`uvx shipmill=={VERSION} <command>`" in shown.stdout
    env["PATH"] = str(tmp_path)  # no uv, no shipmill: still exit 0 and no output
    quiet = subprocess.run(
        ["/bin/sh", "-c", declared["command"]], input="{}", env=env, capture_output=True, text=True, timeout=10
    )
    assert (quiet.returncode, quiet.stdout, quiet.stderr) == (0, "", "")


# --- The docs name the pinned command form ---------------------------------------------------


def folded(*parts: str) -> str:
    return " ".join(ROOT.joinpath(*parts).read_text(encoding="utf-8").split())


def test_2498_the_readme_install_section_has_its_three_parts_in_order() -> None:
    text = folded("README.md")
    plugin = text.index("`uvx shipmill==<plugin version> <command>`")
    wrapper = text.index("installed_plugins.json")
    tool = text.index("uv tool install shipmill")
    assert plugin < wrapper < tool
    assert "not a contract" in text  # the wrapper's caveat


@pytest.mark.parametrize("doc", [("docs", "install.md"), ("docs", "gate-walk.md")])
def test_2498_the_docs_name_the_same_command_form_as_the_readme(doc: tuple[str, ...]) -> None:
    text = folded(*doc)
    assert "`uvx shipmill==<plugin version> <command>`" in text
    assert "`uvx shipmill <command>`" not in text  # no unpinned form
