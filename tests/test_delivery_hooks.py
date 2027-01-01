"""Spec 026: the plugin's delivery hooks, driven as Claude Code drives them: the hook input JSON
on stdin and a temporary git repo as the cwd. Most cases call hooks/delivery.py's main in
process, which is what its __main__ runs; a few run it as the subprocess Claude Code starts and
prove the two answer alike"""

import importlib.util
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.domain.gate.session_launch import HEADLESS_TOOLS
from shipmill.domain.items.origin import GATE_ENV as GATE_SESSION
from shipmill.forge import gh_landing
from shipmill.forge.gh_kind import HOST_READS

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "hooks" / "delivery.py"
HOOKS_JSON = ROOT / "hooks" / "hooks.json"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "hooks"
# the CLI as the hooks run it: pinned to the plugin's own plugin.json (spec 031)
PINNED = f"shipmill=={json.loads((ROOT / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))['version']}"
SHIPMILL = ["uvx", PINNED]

APP = '[agents]\nprs = true\napp_id = 5209412\n[hooks]\nprivate = ["owner/**"]\n'
AGENTS = "[agents]\nprs = true\n"
OFF = "[hooks]\ndefault_branch = false\n"
RELEASE_ONLY = 'name = "demo"\nmode = "release"\n'
MUTATION = 'mutation { addComment(input: {subjectId: "I_1", body: "hi"}) { clientMutationId } }\n'


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def git_repo(root: Path, config: str | None, origin: bool = False) -> Path:
    """A git repo holding config as its .github/shipmill.toml; with origin, a pushed main and
    origin/HEAD set"""
    if origin:
        remote = root.with_name(f"{root.name}-origin.git")
        _git("init", "-q", "--bare", "-b", "main", str(remote), cwd=root.parent)
        _git("clone", "-q", str(remote), str(root), cwd=root.parent)
    else:
        root.mkdir(parents=True)
        _git("init", "-q", "-b", "main", cwd=root)
    if config is not None:
        (root / ".github").mkdir()
        (root / ".github" / "shipmill.toml").write_text(config, encoding="utf-8")
    if origin:
        (root / "README.md").write_text("# demo\n", encoding="utf-8")
        _git("add", "-A", cwd=root)
        _git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "init", cwd=root)
        _git("checkout", "-q", "-B", "main", cwd=root)
        _git("push", "-q", "origin", "main", cwd=root)
        _git("remote", "set-head", "origin", "main", cwd=root)
    return root


@dataclass(frozen=True)
class Sandbox:
    app: Path  # [agents] with app_id and [hooks] private, an origin remote, origin/HEAD set
    agents: Path  # [agents] without app_id
    release: Path  # a config with no [agents]
    bare: Path  # a repo with no config
    outside: Path  # a folder outside any repo


@pytest.fixture(scope="module")
def box(tmp_path_factory: pytest.TempPathFactory) -> Sandbox:
    base = tmp_path_factory.mktemp("hooks")
    outside = base / "outside"
    outside.mkdir()
    sandbox = Sandbox(
        app=git_repo(base / "app", APP, origin=True),
        agents=git_repo(base / "agents", AGENTS),
        release=git_repo(base / "release", RELEASE_ONLY),
        bare=git_repo(base / "bare", None),
        outside=outside,
    )
    # the query file S-026-3's `-F query=@mutation.graphql` names: one the hook can read finds
    # no merge mutation in it (#1373), so app-writes alone judges the call
    for root in (sandbox.app, sandbox.agents):
        (root / "mutation.graphql").write_text(MUTATION, encoding="utf-8")
    return sandbox


def fixture(name: str, cwd: Path, command: str | None = None) -> dict[str, Any]:
    """A fixture's hook input, run in cwd, with its command replaced when given"""
    data: dict[str, Any] = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    data["cwd"] = str(cwd)
    if command is not None:
        data["tool_input"]["command"] = command
    return data


def load_delivery() -> ModuleType:
    spec = importlib.util.spec_from_file_location("delivery", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


DELIVERY = load_delivery()


APP_KEY = "SHIPMILL_APP_KEY"
# The hook's environment where the App is available (spec 033): a HOME holding the App's key
# file, which spec 026's app-writes cases run with, so S-026-3 keeps its meaning under D-54
AVAILABLE: dict[str, str] = {}


def key_home(home: Path, app_id: int = 5209412) -> Path:
    """home with the App's key file at its default path; the hook only stats it"""
    key = home / ".config" / "shipmill" / f"app-{app_id}.pem"
    key.parent.mkdir(parents=True)
    key.write_text("not a key: the hook never reads it\n", encoding="utf-8")
    return home


@pytest.fixture(scope="module", autouse=True)
def app_available(tmp_path_factory: pytest.TempPathFactory) -> None:
    AVAILABLE.clear()
    AVAILABLE["HOME"] = str(key_home(tmp_path_factory.mktemp("home")))


def leaks_pass(cmd: Sequence[str], cwd: Path, timeout: float) -> subprocess.CompletedProcess[str]:
    """Stands in for `uvx shipmill==<pinned> leaks push` finding nothing (spec 081), so the
    cases of the other rules judge a push those rules allow as allowed"""
    return subprocess.CompletedProcess(list(cmd), 0, "", "")


# A uvx on PATH before the real one, for the script run as a process: `leaks push` finds nothing
# and anything else runs the real uvx
FAKE_UVX = """#!/bin/sh
if [ "$2" = leaks ] && [ "$3" = push ]; then exit 0; fi
exec {uvx} "$@"
"""


def leaks_path(folder: Path) -> str:
    """PATH with a uvx whose `leaks push` finds nothing first"""
    uvx = shutil.which("uvx")
    if uvx is None:
        pytest.fail("uvx runs the hooks' CLI")
    folder.mkdir(exist_ok=True)
    fake = folder / "uvx"
    fake.write_text(FAKE_UVX.format(uvx=shlex.quote(uvx)), encoding="utf-8")
    fake.chmod(0o700)
    return os.pathsep.join([str(folder), os.environ.get("PATH", "")])


def process(data: object, mode: str = "pre") -> subprocess.CompletedProcess[str]:
    """delivery.py as Claude Code runs it: a subprocess, with the App available, and a `leaks
    push` that finds nothing"""
    where = Path(data["cwd"]) if isinstance(data, dict) else ROOT
    text = data if isinstance(data, str) else json.dumps(data)
    env = {**{k: v for k, v in os.environ.items() if k != APP_KEY}, **AVAILABLE}
    env["PATH"] = leaks_path(Path(AVAILABLE["HOME"]) / "fake-uvx")
    return subprocess.run(
        [sys.executable, str(SCRIPT), mode], input=text, cwd=where, env=env, capture_output=True, text=True, check=False
    )


def hook(data: object, mode: str = "pre", env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """delivery.py's main in process, as its __main__ calls it, with the App available unless
    env says otherwise, and a `leaks push` that finds nothing; the script writes nothing to
    stdout, which the cases that run it as a process prove"""
    text = data if isinstance(data, str) else json.dumps(data)
    stderr = io.StringIO()
    code = DELIVERY.main([mode], io.StringIO(text), stderr, env=AVAILABLE if env is None else env, timed=leaks_pass)
    assert isinstance(code, int)
    return subprocess.CompletedProcess([str(SCRIPT), mode], code, "", stderr.getvalue())


def bash(command: str, cwd: Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return hook(fixture("bash-read.json", cwd, command), env=env)


def allowed(result: subprocess.CompletedProcess[str]) -> None:
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


def refused(result: subprocess.CompletedProcess[str], rule: str, source: str) -> list[str]:
    """S-026-9: exit 2 and exactly three stderr lines; the Instead line's words"""
    assert result.returncode == 2, result.stderr
    assert result.stdout == ""
    lines = result.stderr.splitlines()
    assert len(lines) == 3, lines
    assert result.stderr.endswith("\n")
    assert lines[0].startswith(f"shipmill hook {rule}: ")
    assert lines[1].startswith("Rule: ") and lines[1].endswith(f" ({source})")
    assert lines[2].startswith("Instead: ")
    return shlex.split(lines[2].removeprefix("Instead: "))


# --- S-026-19: the hooks file, and a hook that can't start its script ------------------------

MODES = {"PreToolUse": "pre", "PostToolUse": "post"}
CANT_START = re.compile(
    r"shipmill hook: can't start hooks/delivery\.py \(.+\); this command runs unchecked, see shipmill doctor\n"
)


def hook_command(event: str) -> str:
    """The one command hooks/hooks.json runs for event"""
    hooks = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))["hooks"]
    (command,) = [h["command"] for entry in hooks[event] for h in entry["hooks"]]
    assert isinstance(command, str)
    return command


def through_shell(
    event: str, data: dict[str, Any], env: dict[str, str], plugin_root: Path = ROOT, shell: str = "/bin/sh"
) -> subprocess.CompletedProcess[str]:
    """hooks.json's command for event as Claude Code runs it: through a shell, with
    CLAUDE_PLUGIN_ROOT set and the hook input on stdin"""
    return subprocess.run(
        [shell, "-c", hook_command(event)],
        input=json.dumps(data),
        cwd=data["cwd"],
        env={**env, "CLAUDE_PLUGIN_ROOT": str(plugin_root)},
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def clean_env(path: Path) -> dict[str, str]:
    """The test's environment with PATH set to path alone and no uv settings or virtualenv
    that would let uv find a Python the case means it not to"""
    env = {k: v for k, v in os.environ.items() if not k.startswith("UV_") and k != "VIRTUAL_ENV"}
    return {**env, "PATH": str(path), "UV_NO_CONFIG": "1"}


def only_uv(folder: Path) -> Path:
    """A PATH folder holding uv and nothing else"""
    uv = shutil.which("uv")
    if uv is None:
        pytest.fail("uv runs the hooks")
    folder.mkdir()
    (folder / "uv").symlink_to(Path(uv).resolve())
    return folder


def event_input(event: str, cwd: Path) -> dict[str, Any]:
    """A refused Bash command for the pre hook, an edit for the post hook"""
    return fixture("bash-rebase-merge-refused.json" if event == "PreToolUse" else "post-edit.json", cwd)


def cant_start(result: subprocess.CompletedProcess[str]) -> None:
    """Exit 1, never 2, and one stderr line naming shipmill doctor"""
    assert (result.returncode, result.stdout) == (1, ""), result.stderr
    assert CANT_START.fullmatch(result.stderr), result.stderr


def test_s026_19_hooks_json_declares_both_hooks() -> None:
    hooks = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))["hooks"]
    assert set(hooks) == {*MODES, "Stop", "SessionStart"}  # spec 062 added the Stop hook, #2498 SessionStart
    assert [entry["matcher"] for entry in hooks["PreToolUse"]] == ["Bash"]
    assert [entry["matcher"] for entry in hooks["PostToolUse"]] == ["Edit|Write|MultiEdit"]
    for event, mode in MODES.items():
        command = hook_command(event)
        named = re.match(r'd="\$\{CLAUDE_PLUGIN_ROOT\}/([^"]+)"; ', command)
        assert named is not None, command
        assert named.group(1) == "hooks/delivery.py"
        assert (ROOT / named.group(1)).is_file()
        assert "uv python find --no-project '>=3.11'" in command
        assert "uv python install '>=3.11'" in command
        assert command.count(f'exec "$p" "$d" {mode};') == 1


SHELLS = [s for s in ("/bin/sh", "/bin/bash", "/bin/dash", "/bin/zsh") if Path(s).is_file()]


@pytest.mark.parametrize("shell", SHELLS)
def test_s026_19_hook_command_runs_under_each_shell(box: Sandbox, tmp_path: Path, shell: str) -> None:
    """A refused fixture still exits 2, and a missing uv exits 1, under every shell present"""
    data = fixture("bash-rebase-merge-refused.json", box.agents)
    refused(through_shell("PreToolUse", data, dict(os.environ), shell=shell), "rebase-merge", "D-96")
    empty = tmp_path / "empty"
    empty.mkdir()
    cant_start(through_shell("PreToolUse", data, clean_env(empty), shell=shell))


def test_s026_19_hook_command_quotes_a_plugin_root_with_spaces(box: Sandbox, tmp_path: Path) -> None:
    if shutil.which("uv") is None:
        pytest.fail("uv runs the hooks")
    plugin = tmp_path / "plugin root"
    shutil.copytree(ROOT / "hooks", plugin / "hooks")
    data = fixture("bash-rebase-merge-refused.json", box.agents)
    refused(through_shell("PreToolUse", data, dict(os.environ), plugin), "rebase-merge", "D-96")


def test_s026_19_allowed_command_through_the_hook_exits_0(box: Sandbox) -> None:
    if shutil.which("uv") is None:
        pytest.fail("uv runs the hooks")
    allowed(through_shell("PreToolUse", fixture("bash-read.json", box.app), dict(os.environ)))


@pytest.mark.parametrize("event", sorted(MODES))
def test_s026_19_no_uv_on_path_exits_1(box: Sandbox, tmp_path: Path, event: str) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    result = through_shell(event, event_input(event, box.agents), clean_env(empty))
    cant_start(result)
    assert "(uv is not on PATH)" in result.stderr


@pytest.mark.parametrize("event", sorted(MODES))
def test_s026_19_failing_uv_exits_1(box: Sandbox, tmp_path: Path, event: str) -> None:
    """A uv that exits 2 for every call, as uv does when it can't get a Python"""
    fake = tmp_path / "fake"
    fake.mkdir()
    (fake / "uv").write_text("#!/bin/sh\necho 'error: no Python' >&2\nexit 2\n", encoding="utf-8")
    (fake / "uv").chmod(0o755)
    result = through_shell(event, event_input(event, box.agents), clean_env(fake))
    cant_start(result)
    assert "(uv can find or install no Python 3.11 or newer)" in result.stderr


@pytest.mark.parametrize("event", sorted(MODES))
def test_s026_19_uv_printing_no_path_exits_1(box: Sandbox, tmp_path: Path, event: str) -> None:
    """A uv whose python find exits 0 but prints no path: the hook still exits 1, not 127"""
    fake = tmp_path / "fake"
    fake.mkdir()
    (fake / "uv").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    (fake / "uv").chmod(0o755)
    result = through_shell(event, event_input(event, box.agents), clean_env(fake))
    cant_start(result)
    assert "(uv can find or install no Python 3.11 or newer)" in result.stderr


@pytest.mark.parametrize("setting", [{"UV_OFFLINE": "1"}, {"UV_PYTHON_DOWNLOADS": "never"}], ids=["offline", "never"])
@pytest.mark.parametrize("event", sorted(MODES))
def test_s026_19_no_python_uv_can_get_exits_1(
    box: Sandbox, tmp_path: Path, event: str, setting: dict[str, str]
) -> None:
    """The real uv, limited to its own Pythons in an empty folder, offline or with downloads
    off: it can neither find nor install a Python 3.11"""
    installs = tmp_path / "pythons"
    installs.mkdir()
    env = {
        **clean_env(only_uv(tmp_path / "bin")),
        "UV_MANAGED_PYTHON": "1",
        "UV_PYTHON_INSTALL_DIR": str(installs),
        **setting,
    }
    result = through_shell(event, event_input(event, box.agents), env)
    cant_start(result)
    assert "(uv can find or install no Python 3.11 or newer)" in result.stderr
    assert [p.name for p in installs.iterdir() if not p.name.startswith(".")] == []  # nothing downloaded


@pytest.mark.parametrize("event", sorted(MODES))
def test_s026_19_missing_script_exits_1(box: Sandbox, tmp_path: Path, event: str) -> None:
    result = through_shell(
        event, event_input(event, box.agents), clean_env(only_uv(tmp_path / "bin")), tmp_path / "no-plugin"
    )
    cant_start(result)
    assert f"(no file {tmp_path / 'no-plugin' / 'hooks' / 'delivery.py'})" in result.stderr


def test_s026_19_script_runs_under_python_311(box: Sandbox) -> None:
    """The hook needs only Python 3.11 (tomllib), whatever the package needs"""
    uv = shutil.which("uv")
    assert uv is not None, "uv runs the hooks"
    # uv reports a download on stderr; install 3.11 first so the measured run's stderr is the hook's
    subprocess.run([uv, "python", "install", "3.11"], capture_output=True, check=True)
    data = json.dumps(fixture("bash-force-push-refused.json", box.agents))
    command = [uv, "run", "--no-project", "--python", "3.11", "python", str(SCRIPT), "pre"]
    result = subprocess.run(command, input=data, cwd=box.agents, capture_output=True, text=True, check=False)
    refused(result, "force-push", "D-36")


# --- S-026-2: where the rules apply ----------------------------------------------------------

REFUSED_FIXTURES = sorted(p.name for p in FIXTURES.glob("bash-*-refused.json"))


SOURCES = {
    "app-writes": "D-14",
    "default-branch-push": "D-36",
    "rebase-merge": "D-96",
    "force-push": "D-36",
    "private-paths": "D-36",
    "merge-method": '[agents] merge = "merge", D-96',  # spec 072's Rule line: merge-method (<source>)
}
# spec 072 (S-072-12): the [agents] merge configs the hook tests read, one per value and none
METHOD_CONFIGS = {
    "squash": "config-merge-squash.toml",
    "merge": "config-merge-merge.toml",
    None: "config-merge-none.toml",
}


@pytest.fixture(scope="module")
def methods(tmp_path_factory: pytest.TempPathFactory) -> dict[str | None, Path]:
    """A repo for each [agents] merge config fixture, by the value it sets (None: no key)"""
    base = tmp_path_factory.mktemp("methods")
    return {
        value: git_repo(base / str(value), (FIXTURES / name).read_text(encoding="utf-8"))
        for value, name in METHOD_CONFIGS.items()
    }


def rule_home(box: Sandbox, methods: dict[str | None, Path], rule: str) -> Path:
    """Where a rule's refused fixture refuses: merge-method only under [agents] merge = "merge" """
    return methods["merge"] if rule == "merge-method" else box.app


def test_s026_17_fixtures_hold_a_refused_and_an_allowed_case_per_rule() -> None:
    names = {p.name for p in FIXTURES.glob("bash-*.json")}
    assert {f"bash-{rule}-{case}.json" for rule in SOURCES for case in ("refused", "allowed")} <= names
    for name in names:
        data = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
        assert set(data) >= {"session_id", "transcript_path", "cwd", "permission_mode", "hook_event_name"}
        assert (data["hook_event_name"], data["tool_name"], list(data["tool_input"])[0]) == (
            "PreToolUse",
            "Bash",
            "command",
        )


@pytest.mark.parametrize("rule", sorted(SOURCES))
def test_s026_17_each_rules_fixtures_refuse_and_allow(box: Sandbox, methods: dict[str | None, Path], rule: str) -> None:
    refused(hook(fixture(f"bash-{rule}-refused.json", rule_home(box, methods, rule))), rule, SOURCES[rule])
    where = {"rebase-merge": box.agents, "merge-method": methods["merge"]}.get(rule, box.app)
    allowed(hook(fixture(f"bash-{rule}-allowed.json", where)))


@pytest.mark.parametrize("name", REFUSED_FIXTURES)
def test_s026_2_refused_fixtures_pass_where_no_agents(box: Sandbox, methods: dict[str | None, Path], name: str) -> None:
    rule = name.removeprefix("bash-").removesuffix("-refused.json")
    refused(hook(fixture(name, rule_home(box, methods, rule))), rule, SOURCES[rule])
    for folder in (box.outside, box.bare, box.release, box.release / ".github"):
        allowed(hook(fixture(name, folder)))


# --- S-026-3: app-writes ---------------------------------------------------------------------

GH_WRITES = (
    [f"gh issue {sub} 7" for sub in ("create", "comment", "edit", "close", "reopen", "delete", "lock", "unlock")]
    + [f"gh issue {sub} 7" for sub in ("pin", "unpin", "transfer", "develop")]
    + [f"gh pr {sub} 7" for sub in ("create", "comment", "edit", "close", "reopen", "merge", "review", "ready")]
    + [f"gh pr {sub} 7" for sub in ("lock", "unlock", "update-branch")]
    + [f"gh label {sub} bug" for sub in ("create", "edit", "delete", "clone")]
    + [f"gh release {sub} v1.0.0" for sub in ("create", "new", "edit", "delete", "delete-asset", "upload")]
    + [f"gh workflow {sub} ci.yml" for sub in ("run", "enable", "disable")]
    + [f"gh run {sub} 123" for sub in ("rerun", "cancel", "delete")]
    + [f"gh repo {sub} o/r" for sub in ("create", "edit", "delete", "rename", "archive", "unarchive", "fork")]
    + [f"gh {group} {sub} NAME" for group in ("secret", "variable") for sub in ("set", "delete")]
    # #3593: every write of gh's own commands, and of gh api however its flags are written
    + ["gh pr revert 7", "gh repo new o/r", "gh cache delete 7", "gh skill publish", "gh skills publish"]
    + ["gh repo sync o/r", "gh repo sync o/r -b x --force", "gh repo sync --source a/b --branch x o/r"]
    + [f"gh discussion {sub} 7" for sub in ("create", "comment", "edit")]
    + [f"gh project {sub} 7" for sub in ("close", "copy", "create", "delete", "edit", "link", "unlink")]
    + [f"gh project {sub} 7" for sub in ("field-create", "field-delete", "mark-template")]
    + [f"gh project item-{sub} 7" for sub in ("add", "archive", "create", "delete", "edit")]
    + [f"gh gist {sub} 7" for sub in ("create", "new", "delete", "edit", "rename")]
    + [f"gh {group} create x" for group in ("agent-task", "agent-tasks", "agent", "agents")]
    + [f"gh codespace {sub}" for sub in ("create", "delete", "edit", "rebuild", "stop", "ports visibility 80:org")]
    + ["gh cs delete", "gh ssh-key add k.pub", "gh ssh-key delete 7", "gh gpg-key add k.asc", "gh gpg-key delete 7"]
    + [f"gh issue artifact {sub} 7" for sub in ("create", "delete", "edit")]
    + ["gh issue -R o/r artifact create 7", "gh repo autolink create K- u", "gh repo autolink delete 7"]
    + ["gh issue artifact new 7", "gh repo autolink new K- u"]
    + ["gh event subscription create", "gh event subscription delete 7"]
    + [f"gh codespace ports {flag} x visibility 80:org" for flag in ("-c", "--codespace", "-q", "--json", "-t")]
    + ["gh codespace ports --codespace=x visibility 80:org", "gh codespace -c x delete"]
    + ["gh issue -b hi comment 7", "gh issue --body hi -R o/r comment 7", "gh -R o/r pr merge 7"]
    + ["gh repo sync -- o/r", "gh repo -s a/b sync o/r"]
    + ["gh repo deploy-key add k.pub", "gh repo deploy-key delete 7"]
    + [
        "gh api -iXPUT repos/o/r/pulls/7/merge",
        "gh api -iX PATCH repos/o/r/issues/7",
        "gh api --include -XPATCH repos/o/r/issues/7",
        "gh -X PATCH api repos/o/r/issues/7",
        "gh -f name=bug api repos/o/r/labels",
        "gh api -iX=DELETE repos/o/r/issues/7/labels/bug",
        "gh api repos/o/r/labels -if name=bug",
        "gh api repos/o/r/labels -iFname=bug",
        "gh api repos/o/r/labels -f=name=bug",
        "gh api -X GET -X POST repos/o/r/labels",
        "gh api -q .x -iXPOST -- repos/o/r/labels",
        "gh api -if query='mutation { addComment(input: $input) { clientMutationId } }' graphql",
        "gh api graphql -iFquery=@mutation.graphql",
        "gh api repos/o/r/issues/7 -H 'X-HTTP-Method-Override: PATCH'",
    ]
    + [
        "gh issue comment 7 --body 'Fixed in #8'",
        "gh pr merge 7 --squash --delete-branch",
        "gh pr -R o/r merge 7 --squash",
        "gh api -X POST repos/o/r/issues/7/comments -f body=hi",
        "gh api --method PATCH repos/o/r/issues/7",
        "gh api --method=DELETE repos/o/r/issues/7/labels/bug",
        "gh api -XPUT repos/o/r/pulls/7/merge",
        "gh api repos/o/r/issues/7/comments -f body=hi",
        "gh api repos/o/r/labels -F name=bug",
        "gh api repos/o/r/labels --field name=bug",
        "gh api repos/o/r/labels --raw-field=name=bug",
        "gh api repos/o/r/labels --input label.json",
        "gh api graphql -f query='mutation { addComment(input: $input) { clientMutationId } }'",
        "gh api graphql -F query=@mutation.graphql",
    ]
)
GH_READS = (
    "gh pr view 7",
    "gh pr list --state open",
    "gh pr checks 7",
    "gh pr diff 7",
    "gh issue view 7 --comments",
    "gh issue list --label bug",
    "gh run view 123 --log-failed",
    "gh run list",
    "gh release view v1.0.0",
    "gh label list",
    "gh repo view o/r",
    "gh auth status",
    "gh api repos/o/r/pulls/7",
    "gh api -X GET repos/o/r/issues -f state=open",
    "gh api --method GET search/issues -F q=repo:o/r",
    "gh api graphql -f query='query { viewer { login } }'",
    # #3593: reads whose flags are bundled or whose values look like a write's
    "gh api -i repos/o/r/pulls/7",
    "gh api repos/o/r/issues -- -XPUT",
    "gh api -iX GET repos/o/r/issues -f state=open",
    "gh api -X=GET repos/o/r/issues -f state=open",
    "gh api -X POST -X GET repos/o/r/issues",
    "gh api -iq .f repos/o/r/issues",
    "gh api -q -XPUT repos/o/r/issues",
    "gh api --jq --input repos/o/r/issues",
    "gh api repos/o/r/issues -H 'Accept: application/vnd.github+json'",
    "gh api graphql -if query='query { viewer { login } }' -F n=7 --paginate",
    "gh api -iX POST graphql -f query='{ viewer { login } }'",
    "gh repo sync",
    "gh repo sync --branch main --source o/r",
    "gh repo autolink list",
    "gh repo deploy-key list",
    "gh issue artifact list 7",
    "gh codespace ports",
    "gh codespace ports -c visibility",
    "gh codespace ports -c x forward 80:80",
    "gh event subscription list",
    "gh event listen",
    "gh issue artifact download 7",
    "gh issue -s create list",
    "gh -X GET api repos/o/r/issues -f state=open",
    "gh repo sync --",
    "gh project item-list 7",
    "gh pr checkout 7",
    "gh cache list",
)


def gh_args(command: str) -> list[str]:
    words = shlex.split(command)
    return words[words.index("gh") + 1 :]


@pytest.mark.parametrize("command", GH_WRITES)
def test_s026_3_gh_write_refused_with_app_id(box: Sandbox, command: str) -> None:
    for prefix in ("", "GH_TOKEN=$T ", 'GH_TOKEN="$(cat token)" '):
        instead = refused(bash(prefix + command, box.app), "app-writes", "D-14")
        assert instead == [*SHIPMILL, "gh", *gh_args(command)]


# gh's subcommands with their own (2.108, `gh help reference`), and which of those write
DEEPER = {
    ("codespace", "ports"): {"visibility"},
    ("event", "subscription"): {"create", "delete"},
    ("issue", "artifact"): {"create", "new", "delete", "edit"},
    ("repo", "autolink"): {"create", "new", "delete"},
    ("repo", "deploy-key"): {"add", "delete"},
    ("repo", "gitignore"): set(),
    ("repo", "license"): set(),
}


def test_3593_a_subcommands_own_writes_are_listed() -> None:
    assert {key: subs for key, subs in DEEPER.items() if subs} == DELIVERY.GH_NESTED_WRITES


def test_3593_a_merge_past_a_flags_value_keeps_the_merge_rules(box: Sandbox) -> None:
    for command in ("gh pr -t x merge 7 --rebase", "uvx --from x shipmill gh --as-host pr merge 7 --rebase"):
        assert "--squash" in refused(bash(command, box.app), "rebase-merge", "D-96")


def test_3593_every_command_gh_has_is_a_write_or_no_write_of_github() -> None:
    """A command shipmill knows (`gh_landing`, from gh's own reference) is a read (`HOST_READS`), listed as a
    write, or here: it writes this machine alone, or its own subcommands tell"""
    others = {
        "agent-task": "list view",
        "alias": "delete import ls set",
        "attestation": "download trusted-root verify",
        "auth": "login logout refresh setup-git switch",
        "cache": "ls",
        "codespace": "code cp jupyter list ls logs ports ssh view",
        "config": "clear-cache ls set",
        "discussion": "list ls view",
        "event": "subscription",
        "extension": "browse create install ls remove search upgrade",
        "gist": "clone ls",
        "gpg-key": "list ls",
        "issue": "artifact ls",
        "label": "ls",
        "org": "ls",
        "pr": "checkout co ls",
        "project": "ls",
        "release": "ls verify verify-asset",
        "repo": "autolink deploy-key gitignore license ls read-dir read-file set-default sync",
        "ruleset": "ls",
        "run": "ls",
        "secret": "ls",
        "skill": "install list ls preview search update",
        "ssh-key": "list ls",
        "variable": "ls",
        "workflow": "ls",
    }
    for group, named in gh_landing._SUBCOMMANDS.items():
        reads = HOST_READS.get(group, frozenset())
        if reads is None:
            continue
        nested = {sub for of, sub in DELIVERY.GH_NESTED_WRITES if of == group}
        assert nested == {sub for sub in named.split() if DEEPER.get((group, sub))}, group
        left = set(named.split()) - reads - DELIVERY.GH_WRITES.get(group, frozenset())
        assert left == set(others.get(group, "").split()), group


@pytest.mark.parametrize("command", GH_WRITES)
def test_s026_3_gh_write_passes_as_shipmill_gh_or_without_app_id(box: Sandbox, command: str) -> None:
    args = shlex.join(gh_args(command))
    allowed(bash(f"uvx {PINNED} gh {args}", box.app))  # the form the skills run (spec 031)
    allowed(bash(f"uvx --from git+https://github.com/shipmill/shipmill@v0 shipmill gh {args}", box.app))
    allowed(bash(f"uvx --from ./shipmill shipmill gh {args}", box.app))
    allowed(bash(command, box.agents))
    allowed(bash(f"GH_TOKEN=$T {command}", box.agents))


@pytest.mark.parametrize("command", GH_READS)
def test_s026_3_gh_read_passes_with_app_id(box: Sandbox, command: str) -> None:
    allowed(bash(command, box.app))
    allowed(bash(f"GH_TOKEN=$T {command}", box.app))


def test_s026_3_refusal_fixture_names_the_rule_and_shipmill_gh(box: Sandbox) -> None:
    result = hook(fixture("bash-app-writes-refused.json", box.app))
    instead = refused(result, "app-writes", "D-14")
    assert instead == [*SHIPMILL, "gh", "pr", "comment", "412", "--body", "Reviewed: green, merging"]
    allowed(hook(fixture("bash-app-writes-allowed.json", box.app)))


# --- S-033: app-writes only where the App is available --------------------------------------


def no_app(tmp_path: Path) -> list[dict[str, str]]:
    """Hook environments where the App isn't available: no HOME, a HOME without the key, and an
    empty SHIPMILL_APP_KEY beside it"""
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    return [{}, {"HOME": str(home)}, {"HOME": str(home), APP_KEY: ""}, {"HOME": "relative", APP_KEY: ""}]


def with_app(tmp_path: Path) -> list[dict[str, str]]:
    """Where it is: the key file and no variable, and the variable and no key file"""
    keyed = key_home(tmp_path / "keyed")
    bare = tmp_path / "bare-home"
    bare.mkdir()
    return [{"HOME": str(keyed)}, {"HOME": str(bare), APP_KEY: "/nowhere/app.pem"}, {APP_KEY: "x"}]


@pytest.mark.parametrize("command", GH_WRITES)
def test_s033_5_without_the_app_every_gh_write_passes(box: Sandbox, tmp_path: Path, command: str) -> None:
    for env in no_app(tmp_path):
        for prefix in ("", "GH_TOKEN=$T ", 'GH_TOKEN="$(cat token)" '):
            allowed(bash(prefix + command, box.app, env))


@pytest.mark.parametrize("command", GH_WRITES)
def test_s033_6_with_the_key_file_or_the_variable_every_gh_write_is_refused(
    box: Sandbox, tmp_path: Path, command: str
) -> None:
    for env in with_app(tmp_path):
        for prefix in ("", "GH_TOKEN=$T "):
            instead = refused(bash(prefix + command, box.app, env), "app-writes", "D-14")
            assert instead == [*SHIPMILL, "gh", *gh_args(command)]


def test_s033_6_the_fixtures_refuse_with_the_app_and_pass_without(box: Sandbox, tmp_path: Path) -> None:
    for env in with_app(tmp_path):
        refused(hook(fixture("bash-app-writes-refused.json", box.app), env=env), "app-writes", "D-14")
    for env in no_app(tmp_path):
        allowed(hook(fixture("bash-app-writes-refused.json", box.app), env=env))


@pytest.mark.parametrize(
    "command",
    [
        "SHIPMILL_APP_KEY= gh pr create",
        "HOME=/tmp gh pr create",
        "HOME= SHIPMILL_APP_KEY= gh pr create",
        "env SHIPMILL_APP_KEY= HOME=/tmp gh pr create",
        "export SHIPMILL_APP_KEY= HOME=/tmp; gh pr create",
    ],
)
def test_s033_7_a_commands_own_assignments_never_turn_the_rule_off(box: Sandbox, tmp_path: Path, command: str) -> None:
    refused(bash(command, box.app, {"HOME": str(key_home(tmp_path / "keyed"))}), "app-writes", "D-14")


@pytest.mark.parametrize(
    "command",
    ["SHIPMILL_APP_KEY=/x gh pr create", "env SHIPMILL_APP_KEY=/x gh pr create", "HOME={keyed} gh pr create"],
)
def test_s033_7_a_commands_own_assignments_never_turn_the_rule_on(box: Sandbox, tmp_path: Path, command: str) -> None:
    keyed = key_home(tmp_path / "keyed")  # a home holding the key, named only by the command
    for env in no_app(tmp_path):
        allowed(bash(command.format(keyed=keyed), box.app, env))


def test_s033_7_the_availability_check_starts_no_process_and_reads_no_file(
    delivery: ModuleType, box: Sandbox, tmp_path: Path
) -> None:
    """A key file nobody may read still counts: the check only stats it; the counting runner
    and config reader see no process and the one config read"""
    home = key_home(tmp_path / "keyed")
    key = home / ".config" / "shipmill" / "app-5209412.pem"
    key.chmod(0)
    try:
        for env, code in (({"HOME": str(home)}, 2), ({"HOME": str(tmp_path)}, 0), ({APP_KEY: str(key)}, 2)):
            counted, stderr = Counted(), io.StringIO()
            data = fixture("bash-read.json", box.app, "gh pr create --title t && gh issue comment 1 -b x")
            assert (
                delivery.main(["pre"], io.StringIO(json.dumps(data)), stderr, counted.runner, counted.read, env=env)
                == code
            )
            assert (counted.runs, counted.reads) == (0, 1)
    finally:
        key.chmod(0o600)
    source = SCRIPT.read_text(encoding="utf-8")
    body = source.split("def app_available(", 1)[1].split("\ndef ", 1)[0]
    assert all(call not in body for call in ("open(", ".read", "subprocess", "runner"))


@pytest.mark.parametrize("prefix", ["", "uvx shipmill==0.1.0 "])
def test_s033_8_without_the_app_rebase_merge_keeps_plain_gh(box: Sandbox, tmp_path: Path, prefix: str) -> None:
    for env in no_app(tmp_path):
        command = f"{prefix}gh pr merge 1 --rebase"
        instead = refused(bash(command, box.app, env), "rebase-merge", "D-96")
        assert instead == shlex.split(f"{prefix}gh pr merge 1 --squash")


@pytest.mark.parametrize("rule", ["default-branch-push", "force-push", "private-paths"])
def test_s033_8_the_other_rules_answer_alike_with_and_without_the_app(box: Sandbox, tmp_path: Path, rule: str) -> None:
    for case in ("refused", "allowed"):
        data = fixture(f"bash-{rule}-{case}.json", box.app)
        expected = answer(hook(data))
        assert expected[0] == (2 if case == "refused" else 0)
        for env in no_app(tmp_path):
            assert answer(hook(data, env=env)) == expected


# --- S-026-5: rebase-merge -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("command", "squashed"),
    [
        ("gh pr merge 7 --rebase", "gh pr merge 7 --squash"),
        ("gh pr merge 7 -r", "gh pr merge 7 --squash"),
        ("gh pr merge 7 --rebase --delete-branch", "gh pr merge 7 --delete-branch --squash"),
        ("gh pr merge 7 -dr", "gh pr merge 7 -d --squash"),
        ("gh pr merge 7 --rebase=true --subject x", "gh pr merge 7 --subject x --squash"),
        ("gh api -X PUT repos/o/r/pulls/7/merge -f merge_method=rebase", None),
        ("gh api repos/o/r/pulls/7/merge -X PUT -fmerge_method=rebase", None),
    ],
)
def test_s026_5_rebase_merge_refused(box: Sandbox, command: str, squashed: str | None) -> None:
    instead = refused(bash(command, box.agents), "rebase-merge", "D-96")
    if squashed is not None:
        assert instead == shlex.split(squashed)
    else:
        assert instead == shlex.split(command.replace("merge_method=rebase", "merge_method=squash"))


def test_s026_5_rebase_merge_takes_the_app_fix_too(box: Sandbox) -> None:
    """With app_id both rules refuse; the first names its rule, and Instead holds both fixes"""
    result = hook(fixture("bash-rebase-merge-refused.json", box.app))
    assert refused(result, "rebase-merge", "D-96") == [*SHIPMILL, "gh", "pr", "merge", "412", "--squash"]
    refused(bash("shipmill gh pr merge 412 -r", box.app), "rebase-merge", "D-96")
    # the pinned form is shipmill gh too (spec 031): its rebase merge is refused, kept pinned
    pinned = refused(bash(f"uvx {PINNED} gh pr merge 412 -r", box.app), "rebase-merge", "D-96")
    assert pinned == [*SHIPMILL, "gh", "pr", "merge", "412", "--squash"]


@pytest.mark.parametrize("spec", ["shipmill>=0.57", "shipmill[x]==0.57.0", "shipmill~=0.57.0", "shipmill@latest"])
def test_s031_4_any_shipmill_spec_uvx_runs_is_shipmill_gh_and_its_rebase_merge_is_refused(
    box: Sandbox, spec: str
) -> None:
    """uvx runs shipmill's gh from any requirement on the package, so none skips the rebase-merge rule"""
    refused(bash(f"uvx '{spec}' gh pr merge 412 -r", box.app), "rebase-merge", "D-96")
    allowed(bash(f"uvx '{spec}' gh pr comment 7 --body hi", box.app))


def test_s026_9_rebase_merge_refusal_reads_as_the_spec_shows(box: Sandbox) -> None:
    result = hook(fixture("bash-rebase-merge-refused.json", box.agents))
    assert result.returncode == 2
    assert result.stderr == (
        "shipmill hook rebase-merge: gh pr merge 412 --rebase\n"
        "Rule: land with a squash, or a merge commit for a stack's base; never rebase-merge (D-96)\n"
        "Instead: gh pr merge 412 --squash\n"
    )


@pytest.mark.parametrize("command", ["gh pr merge 7 --squash", "gh pr merge 7 --merge", "gh pr merge 7 -s --auto"])
def test_s026_5_squash_and_merge_commit_pass(box: Sandbox, command: str) -> None:
    allowed(bash(command, box.agents))
    allowed(bash(f"uvx {PINNED} gh {command.removeprefix('gh ')}", box.app))
    allowed(hook(fixture("bash-rebase-merge-allowed.json", box.agents)))


# --- Spec 072: [agents] merge, the merge-method rule ------------------------------------------

MERGE_RULE = '[agents] merge = "merge", D-96'
API_MERGE = "gh api -X PUT repos/o/r/pulls/7/merge -f merge_method="


def test_s072_12_the_fixtures_hold_the_rules_cases_and_a_config_for_each_value() -> None:
    assert {"bash-merge-method-refused.json", "bash-merge-method-allowed.json"} <= {p.name for p in FIXTURES.iterdir()}
    for value, name in METHOD_CONFIGS.items():
        agents = DELIVERY.tomllib.loads((FIXTURES / name).read_text(encoding="utf-8"))["agents"]
        assert agents.get("merge") == value


@pytest.mark.parametrize(
    ("command", "merged"),
    [
        ("gh pr merge 7 --squash", "gh pr merge 7 --merge"),
        ("gh pr merge 7 -s", "gh pr merge 7 --merge"),
        ("gh pr merge 7 -ds", "gh pr merge 7 -d --merge"),
        ("gh pr merge 7 -sd --subject x", "gh pr merge 7 -d --subject x --merge"),
        ("gh pr merge 7 --squash=true --auto", "gh pr merge 7 --auto --merge"),
        # gh's flag parser reads 1, t, T, True, and TRUE as true, and -s=<value> as -s's value
        ("gh pr merge 7 --squash=1", "gh pr merge 7 --merge"),
        ("gh pr merge 7 --squash=True", "gh pr merge 7 --merge"),
        ("gh pr merge 7 -s=t", "gh pr merge 7 --merge"),
        ("gh pr merge 7 -ds=1", "gh pr merge 7 -d --merge"),
        ("gh pr merge 7 -sd=true", "gh pr merge 7 -d=true --merge"),
        ("gh pr merge 7 -s -b=x", "gh pr merge 7 -b=x --merge"),
        ("shipmill gh pr merge 7 --squash", f"uvx {PINNED} gh pr merge 7 --merge"),  # D-160 pins it too
        (f"uvx {PINNED} gh pr merge 7 -s", f"uvx {PINNED} gh pr merge 7 --merge"),
        (f"{API_MERGE}squash", f"{API_MERGE}merge"),
    ],
)
def test_s072_2_under_merge_a_squash_is_refused_with_the_merge_command(
    methods: dict[str | None, Path], command: str, merged: str
) -> None:
    result = bash(command, methods["merge"])
    assert refused(result, "merge-method", MERGE_RULE) == shlex.split(merged)
    assert result.stderr.splitlines()[1] == f"Rule: merge-method ({MERGE_RULE})"
    assert result.stderr.startswith(f"shipmill hook merge-method: {command}\n")


def test_s072_2_the_fixtures_refuse_and_allow_under_merge(methods: dict[str | None, Path]) -> None:
    instead = refused(hook(fixture("bash-merge-method-refused.json", methods["merge"])), "merge-method", MERGE_RULE)
    assert instead == ["gh", "pr", "merge", "412", "--merge"]
    allowed(hook(fixture("bash-merge-method-allowed.json", methods["merge"])))
    allowed(bash(f"{API_MERGE}merge", methods["merge"]))


@pytest.mark.parametrize("value", ["squash", None])
@pytest.mark.parametrize(
    "command",
    [
        "gh pr merge 7 --squash",
        "gh pr merge 7 --merge",
        "gh pr merge 7 -ds",
        "gh pr merge 7 -ds=true",
        "gh pr merge 7 --squash -b=x",
        f"{API_MERGE}squash",
    ],
)
def test_s072_3_under_squash_or_no_key_both_methods_pass(
    methods: dict[str | None, Path], value: str | None, command: str
) -> None:
    allowed(bash(command, methods[value]))
    allowed(hook(fixture("bash-merge-method-refused.json", methods[value])))
    allowed(hook(fixture("bash-merge-method-allowed.json", methods[value])))  # a stack's base takes --merge


@pytest.mark.parametrize(("value", "method"), [("squash", "squash"), (None, "squash"), ("merge", "merge")])
@pytest.mark.parametrize(
    ("command", "fixed"),
    [
        ("gh pr merge 7 --rebase", "gh pr merge 7 --{method}"),
        ("gh pr merge 7 -r", "gh pr merge 7 --{method}"),
        ("gh pr merge 7 -dr", "gh pr merge 7 -d --{method}"),
        ("gh pr merge 7 --rebase=1", "gh pr merge 7 --{method}"),
        ("gh pr merge 7 -r=T", "gh pr merge 7 --{method}"),
        ("gh pr merge 7 -dr=true", "gh pr merge 7 -d --{method}"),
        (f"{API_MERGE}rebase", API_MERGE + "{method}"),
    ],
)
def test_s072_4_a_rebase_is_refused_naming_d96_with_the_settings_method(
    methods: dict[str | None, Path], value: str | None, method: str, command: str, fixed: str
) -> None:
    instead = refused(bash(command, methods[value]), "rebase-merge", "D-96")
    assert instead == shlex.split(fixed.format(method=method))


# --- #1373: a GraphQL merge mutation names its method too -----------------------------------

VAR_QUERY = (
    'mutation($m: PullRequestMergeMethod) { mergePullRequest(input: {pullRequestId: "PR_1", mergeMethod: $m})'
    " { clientMutationId } }"
)
INPUT_QUERY = "mutation($input: MergePullRequestInput!) { mergePullRequest(input: $input) { clientMutationId } }"


def merge_query(arguments: str, name: str = "mergePullRequest") -> str:
    return f'mutation {{ {name}(input: {{pullRequestId: "PR_1"{arguments}}}) {{ clientMutationId }} }}'


def graphql(query: str, *fields: str, prefix: Sequence[str] = ("gh",), flag: str = "-f") -> str:
    return shlex.join([*prefix, "api", "graphql", flag, f"query={query}", *fields])


def instead_of(command: str) -> list[str]:
    """A command's words as the Instead line shows them: a newline written as \\n"""
    return shlex.split(command.replace("\n", "\\n"))


# (command with {method}, the same command with the method the hook asks for): every form gh
# sends a merge mutation's method in
GRAPHQL_FORMS = [
    graphql(merge_query(", mergeMethod: {method}")),
    graphql(merge_query(",\n  mergeMethod :\n    {method}\n")),  # whitespace and newlines
    graphql(merge_query(", mergeMethod: {method}", "enablePullRequestAutoMerge")),
    graphql(merge_query(", mergeMethod: {method}"), flag="--raw-field"),
    shlex.join(["gh", "api", "graphql", "--field=query=" + merge_query(", mergeMethod: {method}")]),
    graphql(merge_query(", mergeMethod: {method}"), prefix=("uvx", "--from", "./shipmill", "shipmill", "gh")),
    graphql(merge_query(", mergeMethod: {method}"), prefix=("uvx", PINNED, "gh")),
    graphql(VAR_QUERY, "-f", "m={method}"),
    graphql(VAR_QUERY, "-F", "m={method}"),
    graphql(VAR_QUERY, "--raw-field=m={method}"),
    graphql(VAR_QUERY, "-fm={method}"),
    graphql(INPUT_QUERY, "-F", "input[pullRequestId]=PR_1", "-F", "input[mergeMethod]={method}"),
]


@pytest.mark.parametrize("form", GRAPHQL_FORMS)
def test_s072_2_under_merge_a_graphql_squash_is_refused_with_the_merge_mutation(
    methods: dict[str | None, Path], form: str
) -> None:
    command = form.replace("{method}", "SQUASH")
    instead = refused(bash(command, methods["merge"]), "merge-method", MERGE_RULE)
    assert instead == instead_of(form.replace("{method}", "MERGE"))
    allowed(bash(form.replace("{method}", "MERGE"), methods["merge"]))


@pytest.mark.parametrize("value", ["squash", None])
@pytest.mark.parametrize("form", GRAPHQL_FORMS)
def test_s072_3_under_squash_or_no_key_a_graphql_squash_or_merge_passes(
    methods: dict[str | None, Path], value: str | None, form: str
) -> None:
    for method in ("SQUASH", "MERGE"):
        allowed(bash(form.replace("{method}", method), methods[value]))


@pytest.mark.parametrize(("value", "method"), [("squash", "SQUASH"), (None, "SQUASH"), ("merge", "MERGE")])
@pytest.mark.parametrize("form", GRAPHQL_FORMS)
def test_s072_4_a_graphql_rebase_is_refused_naming_d96_with_the_settings_method(
    methods: dict[str | None, Path], value: str | None, method: str, form: str
) -> None:
    for rebase in ("REBASE", "rebase"):
        instead = refused(bash(form.replace("{method}", rebase), methods[value]), "rebase-merge", "D-96")
        assert instead == instead_of(form.replace("{method}", method))


@pytest.mark.parametrize(
    "command",
    [
        graphql(merge_query("")),  # no mergeMethod: GitHub's default, MERGE
        graphql(merge_query(""), "-f", "m=SQUASH"),  # a field no mutation reads
        graphql(INPUT_QUERY, "-F", "input[pullRequestId]=PR_1"),  # an input without mergeMethod
        graphql(merge_query(', commitHeadline: "mergeMethod: SQUASH"')),  # in a string
        graphql(merge_query("\n# mergeMethod: REBASE\n")),  # in a comment
        graphql("query { viewer { login } }"),
        graphql('query { repository(owner: "o", name: "r") { mergeCommitAllowed squashMergeAllowed } }'),
        graphql('mutation { addComment(input: {subjectId: "I_1", body: "SQUASH"}) { clientMutationId } }'),
        # a variable on stdin that no merge mutation reads
        graphql('mutation($b: String!) { addComment(input: {subjectId: "I_1", body: $b}) { clientMutationId } }')
        + " -F b=@-",
        graphql(merge_query(", mergeMethod: MERGE"), "-F", "body=@-"),
        "gh api repos/o/r/pulls/7",
    ],
)
def test_s072_2_under_merge_graphql_without_a_squash_or_rebase_passes(
    methods: dict[str | None, Path], command: str
) -> None:
    allowed(bash(command, methods["merge"]))


def file_repo(tmp_path: Path, value: str) -> Path:
    """A repo under [agents] merge = value, holding the mutation files gh reads"""
    root = git_repo(tmp_path / value, (FIXTURES / f"config-merge-{value}.toml").read_text(encoding="utf-8"))
    for name in ("graphql-merge.graphql", "graphql-merge-input.body"):
        shutil.copy(FIXTURES / name, root / name)
    (root / "method.txt").write_text("SQUASH\n", encoding="utf-8")
    return root


def test_s072_2_a_graphql_merge_read_from_a_file_is_judged(tmp_path: Path) -> None:
    root = file_repo(tmp_path, "merge")
    query = "gh api graphql -F query=@graphql-merge.graphql -f id=PR_1 -f method="
    # the file's comment and string name REBASE; its mergeMethod is $method, given here
    assert refused(bash(f"{query}SQUASH", root), "merge-method", MERGE_RULE) == shlex.split(f"{query}MERGE")
    allowed(bash(f"{query}MERGE", root))
    allowed(bash(f"cd {root.parent} && cd {root.name} && {query}MERGE", tmp_path))
    refused(hook(fixture("graphql-merge-input.json", root)), "merge-method", MERGE_RULE)
    for command, file in (
        ("gh api graphql --input graphql-merge-input.body", "graphql-merge-input.body"),
        ("gh api graphql --input=graphql-merge-input.body", "graphql-merge-input.body"),
        ("gh api graphql -F query=@graphql-merge.graphql -f id=PR_1 -F method=@method.txt", "method.txt"),
    ):
        assert refused(bash(command, root), "merge-method", MERGE_RULE) == shlex.split(
            f"set mergeMethod to MERGE in {file}, then run: {command}"
        )
    squash = file_repo(tmp_path, "squash")
    allowed(hook(fixture("graphql-merge-input.json", squash)))
    allowed(bash(f"{query}SQUASH", squash))
    instead = refused(bash(f"{query}REBASE", squash), "rebase-merge", "D-96")
    assert instead == shlex.split(f"{query}SQUASH")


@pytest.mark.parametrize("value", ["squash", None, "merge"])
@pytest.mark.parametrize(
    ("command", "why"),
    [
        ("gh api graphql --input -", "stdin cannot be read"),
        ("gh api graphql -F query=@-", "stdin cannot be read"),
        ("gh api graphql -F query=@missing.graphql", "missing.graphql cannot be read"),
        ("gh api graphql --input missing.json", "missing.json cannot be read"),
        (graphql(VAR_QUERY), "$m is not given"),
        (graphql(VAR_QUERY, "-F", "m=@-"), "stdin cannot be read"),
        (graphql(VAR_QUERY, "-f", "m=FAST"), "mergeMethod 'FAST' names no merge method"),
        (graphql(INPUT_QUERY), "$input is not given"),
        (graphql("mutation { mergePullRequest(input: {mergeMethod: SQUASH}"), "arguments do not close"),
    ],
)
def test_s072_4_a_graphql_merge_whose_method_the_hook_cannot_read_is_refused(
    methods: dict[str | None, Path], value: str | None, command: str, why: str
) -> None:
    """Fail closed: a mutation, or a query, the hook can't read could rebase-merge"""
    result = bash(command, methods[value])
    refused(result, "rebase-merge", "D-96")
    line = result.stderr.splitlines()[2]
    assert why in line and f"mergeMethod: {(value or 'squash').upper()}" in line


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs a FIFO")
def test_s072_4_a_graphql_file_that_is_no_regular_file_or_too_big_is_refused_without_hanging(
    tmp_path: Path,
) -> None:
    """#1373: a FIFO or a device (/dev/zero) never ends a read; the hook, as Claude Code starts
    it, refuses them as unread instead of hanging past its timeout, which lets the call run"""
    root = file_repo(tmp_path, "merge")
    os.mkfifo(root / "query.fifo")
    (root / "big.graphql").write_text("#" * (DELIVERY.GRAPHQL_FILE_MAX + 1), encoding="utf-8")
    for path in ("query.fifo", "/dev/zero", "big.graphql"):
        data = json.dumps(fixture("bash-read.json", root, f"gh api graphql -F query=@{path}"))
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "pre"], input=data, capture_output=True, text=True, timeout=10, check=False
        )
        refused(result, "rebase-merge", "D-96")
        assert f"{path} cannot be read" in result.stderr


def test_s072_2_the_graphql_fixtures_refuse_and_allow(box: Sandbox, methods: dict[str | None, Path]) -> None:
    squash, rebase = "graphql-merge-squash.json", "graphql-merge-rebase.json"
    refused(hook(fixture(squash, methods["merge"])), "merge-method", MERGE_RULE)
    for value in ("squash", None):
        allowed(hook(fixture(squash, methods[value])))
    for where in (methods["merge"], methods["squash"], methods[None], box.agents):
        refused(hook(fixture(rebase, where)), "rebase-merge", "D-96")
    for folder in (box.outside, box.bare, box.release):
        allowed(hook(fixture(squash, folder)))
        allowed(hook(fixture(rebase, folder)))


@pytest.mark.parametrize(
    ("config", "error"),
    [
        ('[agents]\nmerge = "rebase"\n', '[agents] merge must be "squash" or "merge", got \'rebase\''),
        ('[agents]\nmerge = "Merge"\n', "got 'Merge'"),
        ("[agents]\nmerge = 1\n", "got 1"),
        ("[agents]\nmerge = true\n", "got True"),
    ],
)
def test_s072_5_a_malformed_merge_refuses_guarded_commands_with_the_configs_error(
    tmp_path: Path, config: str, error: str
) -> None:
    root = git_repo(tmp_path / "broken", config)
    for command in ("gh pr merge 7 --merge", "git push --force origin feat:feat"):
        result = bash(command, root)
        assert result.returncode == 2, (command, result.stderr)
        lines = result.stderr.splitlines()
        assert len(lines) == 3 and lines[0] == f"shipmill hook config: {command}"
        assert lines[1].startswith("Rule: [agents] merge must be") and error in lines[1]
        assert lines[1].endswith(" (.github/shipmill.toml)")
        assert lines[2] == f"Instead: fix .github/shipmill.toml, then run: {command}"
    allowed(bash("git status", root))


# --- S-026-6: force-push ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("command", "lease"),
    [
        ("git push --force origin feat/x", "git push --force-with-lease=feat/x:<sha> origin feat/x"),
        ("git push -f origin feat/x", "git push --force-with-lease=feat/x:<sha> origin feat/x"),
        ("git push -uf origin feat/x", "git push --force-with-lease=feat/x:<sha> -u origin feat/x"),
        ("git push origin +feat/x", "git push --force-with-lease=feat/x:<sha> origin feat/x"),
        ("git push origin +HEAD:refs/heads/x", "git push --force-with-lease=x:<sha> origin HEAD:refs/heads/x"),
        ("git push --force-with-lease origin feat/x", "git push --force-with-lease=feat/x:<sha> origin feat/x"),
        ("git push --force-with-lease=feat/x origin feat/x", "git push --force-with-lease=feat/x:<sha> origin feat/x"),
        ("git push --force", "git push --force-with-lease=<branch>:<sha>"),
        ("git push --force --force-with-lease=x:abc123 origin x", "git push --force-with-lease=x:abc123 origin x"),
        ("git -C . push -f origin feat/x", "git -C . push --force-with-lease=feat/x:<sha> origin feat/x"),
        # a + refspec to the default branch is force-push's too, whatever default-branch-push says
        ("git push origin +main", "git push --force-with-lease=main:<sha> origin main"),
    ],
)
def test_s026_6_force_push_refused(box: Sandbox, command: str, lease: str) -> None:
    assert refused(bash(command, box.agents), "force-push", "D-36") == shlex.split(lease)
    # force-push runs first, so a force push to main names it where origin/HEAD is main too
    refused(bash(command, box.app), "force-push", "D-36")


@pytest.mark.parametrize(
    "command",
    [
        "git push --force-with-lease=feat/x:3f6b1c2d origin fix:feat/x",
        "git push --force-with-lease=feat/x:3f6b1c2d origin HEAD:feat/x",
        "git push -u origin feat/x",
        "git push origin feat/x",
        "git push",
        "git push -o ci.skip origin feat/x",
        "git push origin v1.2.0",
    ],
)
def test_s026_6_pinned_lease_and_plain_push_pass(box: Sandbox, command: str) -> None:
    allowed(bash(command, box.agents))
    if command != "git push":  # box.app is on main, whose push target is the default branch (S-026-4)
        allowed(bash(command, box.app))
    allowed(hook(fixture("bash-force-push-allowed.json", box.app)))


# --- S-026-4: default-branch-push ------------------------------------------------------------

TO_MAIN = [
    ("git push origin main", "git push origin main:<branch>"),
    ("git push origin HEAD:main", "git push origin HEAD:<branch>"),
    ("git push origin refs/heads/main", "git push origin refs/heads/main:<branch>"),
    ("git push origin :main", "git push origin :<branch>"),
    ("git push -u origin HEAD:refs/heads/main", "git push -u origin HEAD:<branch>"),
    ("git push origin HEAD", "git push origin HEAD:<branch>"),
    ("git push -o ci.skip origin feat/x main", "git push -o ci.skip origin feat/x main:<branch>"),
    ("git push", "git push origin HEAD:<branch>"),
    ("git push origin", "git push origin HEAD:<branch>"),
]
PLUS_MAIN = "git push origin +main"


def pushing_repo(root: Path, config: str = AGENTS) -> Path:
    """A clone on main whose upstream is origin/main, with origin/HEAD at main"""
    git_repo(root, config, origin=True)
    _git("branch", "-q", "--set-upstream-to=origin/main", cwd=root)
    return root


@dataclass(frozen=True)
class Pushing:
    """Clones the push cases only read, built once: the hook's git calls change nothing"""

    on: Path  # pushing_repo with [agents]
    off: Path  # the same with [hooks] default_branch = false
    unset: Path  # the same as on, without origin/HEAD


@pytest.fixture(scope="module")
def pushing(tmp_path_factory: pytest.TempPathFactory) -> Pushing:
    base = tmp_path_factory.mktemp("pushing")
    unset = pushing_repo(base / "unset")
    _git("remote", "set-head", "origin", "--delete", cwd=unset)
    return Pushing(pushing_repo(base / "on"), pushing_repo(base / "off", AGENTS + OFF), unset)


@pytest.mark.parametrize(("command", "instead"), TO_MAIN)
def test_s026_4_push_to_the_default_branch_refused(
    pushing: Pushing, tmp_path: Path, command: str, instead: str
) -> None:
    root = pushing.on
    assert refused(bash(command, root), "default-branch-push", "D-36") == shlex.split(instead)
    refused(bash(f"git -C {root} {command.removeprefix('git ')}", tmp_path), "default-branch-push", "D-36")
    refused(bash(f"cd {root} && {command}", tmp_path), "default-branch-push", "D-36")


def test_s026_6_force_push_to_main_names_force_push_with_a_lease_on_a_branch(pushing: Pushing) -> None:
    """force-push runs before default-branch-push (the maintainer's answer on #470); the
    Instead line takes both fixes, the lease moved to <branch> with the push"""
    root = pushing.on
    instead = refused(bash(PLUS_MAIN, root), "force-push", "D-36")
    assert instead == shlex.split("git push --force-with-lease=<branch>:<sha> origin main:<branch>")
    instead = refused(bash("git push --force", root), "force-push", "D-36")
    assert instead == shlex.split("git push --force-with-lease=<branch>:<sha> origin HEAD:<branch>")
    instead = refused(bash("git push -f origin main", root), "force-push", "D-36")
    assert instead == shlex.split("git push --force-with-lease=<branch>:<sha> origin main:<branch>")


@pytest.mark.parametrize(
    ("command", "instead"),
    [
        ("git push --all", "git push origin HEAD:<branch>"),
        ("git push --all origin", "git push origin HEAD:<branch>"),
        ("git push --branches origin", "git push origin HEAD:<branch>"),
        ("git push --mirror origin", "git push origin HEAD:<branch>"),
        ("git push origin 'refs/heads/*:refs/heads/*'", "git push origin 'refs/heads/*:<branch>'"),
    ],
)
def test_s026_4_every_branch_push_includes_the_default_branch(pushing: Pushing, command: str, instead: str) -> None:
    """--all, --branches, --mirror, and a glob refspec push the default branch too"""
    root = pushing.on
    assert refused(bash(command, root), "default-branch-push", "D-36") == shlex.split(instead)
    off = pushing.off
    allowed(bash(command, off))


@pytest.mark.parametrize(
    "command",
    [
        "git push origin feat/x",
        "git push origin HEAD:feat/x",
        "git push origin main:feat/x",
        "git push origin refs/heads/main:refs/heads/feat/x",
        "git push origin v1.2.0",
        "git push --tags",
        "git push upstream-less-remote feat/main",
    ],
)
def test_s026_4_push_of_another_branch_passes(pushing: Pushing, command: str) -> None:
    allowed(bash(command, pushing.on))


def test_s026_4_bare_push_on_another_branch_passes(tmp_path: Path) -> None:
    root = pushing_repo(tmp_path / "repo")
    _git("checkout", "-q", "-b", "feat/x", cwd=root)
    _git("push", "-q", "-u", "origin", "feat/x", cwd=root)
    allowed(bash("git push", root))
    allowed(bash("git push origin HEAD", root))
    refused(bash("git push origin main", root), "default-branch-push", "D-36")


def test_s026_4_bare_push_without_an_upstream_passes(tmp_path: Path) -> None:
    root = pushing_repo(tmp_path / "repo")
    _git("checkout", "-q", "-b", "feat/new", cwd=root)
    allowed(bash("git push", root))


@pytest.mark.parametrize("command", [command for command, _ in TO_MAIN])
def test_s026_4_every_push_passes_when_switched_off_or_origin_head_unset(pushing: Pushing, command: str) -> None:
    off = pushing.off
    allowed(bash(command, off))
    unset = pushing.unset
    allowed(bash(command, unset))


def test_s026_4_plus_main_is_still_a_force_push_when_switched_off(pushing: Pushing) -> None:
    """force-push has no switch (S-026-6): a + refspec needs a pinned lease wherever it points"""
    off = pushing.off
    refused(bash(PLUS_MAIN, off), "force-push", "D-36")
    unset = pushing.unset
    refused(bash(PLUS_MAIN, unset), "force-push", "D-36")


def test_s026_4_fixtures(box: Sandbox) -> None:
    instead = refused(hook(fixture("bash-default-branch-push-refused.json", box.app)), "default-branch-push", "D-36")
    assert instead == shlex.split("git push origin main:<branch>")
    allowed(hook(fixture("bash-default-branch-push-allowed.json", box.app)))


# --- S-026-7: private-paths ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("command", "instead"),
    [
        ("cp owner/notes.md {out}/notes.md", "leave owner/notes.md in the repo"),
        ("mv owner/notes.md {out}/", "leave owner/notes.md in the repo"),
        ("rsync -av owner/ {out}/", "leave owner/ in the repo"),
        ("rsync -a --exclude .git -e ssh owner/notes.md host:backup/", "leave owner/notes.md in the repo"),
        ("cp -r owner {out}", "leave owner in the repo"),
        ("cp -R ./owner/plans/q4.md ../elsewhere/", "leave ./owner/plans/q4.md in the repo"),
        ("cp -t {out} owner/notes.md", "leave owner/notes.md in the repo"),
        ("cp --target-directory={out} owner/notes.md", "leave owner/notes.md in the repo"),
        ("cp owner/* {out}", "leave 'owner/*' in the repo"),
        ("cp -r . {out}/copy", "leave . in the repo"),
        ("cp README.md owner/notes.md {out}", "cp README.md {out}"),
        ("rsync -a docs owner {out}", "rsync -a docs {out}"),
        ("cd owner && cp notes.md {out}", "leave notes.md in the repo"),
        ("cd docs && cp ../owner/notes.md /tmp/notes.md", "leave ../owner/notes.md in the repo"),
    ],
)
def test_s026_7_copy_of_a_private_path_out_of_the_repo_refused(box: Sandbox, command: str, instead: str) -> None:
    run = command.format(out=box.outside)
    words = refused(bash(run, box.app), "private-paths", "D-36")
    assert words == shlex.split(instead.format(out=box.outside))
    allowed(bash(run, box.agents))  # no private key: every copy passes


@pytest.mark.parametrize(
    "command",
    [
        "cp owner/notes.md tmp/notes.md",
        "cp -r owner docs/owner-copy",
        "mv owner/notes.md owner/old/notes.md",
        "rsync -a owner/ {app}/tmp/owner/",
        "cd owner && cp notes.md ../tmp/",
        "cp README.md {out}",
        "rsync -av docs/ host:site/",
        "cp ownership.md {out}",
        "cp -t docs owner/notes.md",
        "cp {out}/a.md {out}/b.md",
        "cat owner/notes.md",
    ],
)
def test_s026_7_copy_inside_the_repo_or_of_another_path_passes(box: Sandbox, command: str) -> None:
    allowed(bash(command.format(out=box.outside, app=box.app), box.app))


@pytest.mark.parametrize(
    ("command", "instead"),
    [
        ("cp -r * {out}", "leave '*' in the repo"),
        ("rsync -a ./* host:backup/", "leave './*' in the repo"),
        ("cp -r own* {out}", "leave 'own*' in the repo"),
        ("cp -r .. {out}/copy", "leave .. in the repo"),
        ("cd docs && cp -r ../.. {out}/copy", "leave ../.. in the repo"),
    ],
)
def test_s026_7_a_shell_glob_or_a_folder_holding_the_repo_is_refused(box: Sandbox, command: str, instead: str) -> None:
    """The shell expands a source's wildcard after the hook reads it, and a folder holding the
    repo holds its private paths"""
    words = refused(bash(command.format(out=box.outside), box.app), "private-paths", "D-36")
    assert words == shlex.split(instead.format(out=box.outside))


@pytest.mark.parametrize(
    ("command", "outcome"),
    [
        ("cp -r . {out}", "refused"),
        ("cp k.key {out}", "refused"),
        ("cp *.key {out}", "refused"),
        ("cp docs/a.md {out}", "allowed"),
        ("cp -r docs {out}", "allowed"),
        ("cp -r docs/* {out}", "allowed"),
    ],
)
def test_s026_7_a_root_level_wildcard_glob(tmp_path: Path, command: str, outcome: str) -> None:
    root = git_repo(tmp_path / "repo", AGENTS + '[hooks]\nprivate = ["*.key"]\n')
    (root / "docs").mkdir()
    (root / "docs" / "a.md").write_text("a\n", encoding="utf-8")
    (root / "k.key").write_text("k\n", encoding="utf-8")
    out = tmp_path / "out"
    result = bash(command.format(out=out), root)
    if outcome == "refused":
        refused(result, "private-paths", "D-36")
    else:
        allowed(result)


def test_s026_7_fixtures(box: Sandbox) -> None:
    refused(hook(fixture("bash-private-paths-refused.json", box.app)), "private-paths", "D-36")
    allowed(hook(fixture("bash-private-paths-allowed.json", box.app)))
    allowed(hook(fixture("bash-private-paths-refused.json", box.agents)))


# --- The gate's own commands -----------------------------------------------------------------

GATE_COMMANDS = (
    "uvx --from git+https://github.com/shipmill/shipmill@v0 shipmill gh pr merge 7 --squash",
    "uvx --from git+https://github.com/shipmill/shipmill@v0 shipmill gh issue comment 7 --body-file tmp/verdict.md",
    "uvx --from git+https://github.com/shipmill/shipmill@v0 shipmill gh pr create --title T --body-file tmp/pr.md",
    "uvx --from git+https://github.com/shipmill/shipmill@v0 shipmill gh label create shipmill-hold --color FF0000",
    f"uvx {PINNED} gh pr merge 7 --squash",
    "git push -u origin feat/441-delivery-hooks",
    "git push --force-with-lease=feat/441-delivery-hooks:3f6b1c2d origin fix:feat/441-delivery-hooks",
    "git -C /tmp/worktree push -u origin feat/x",
    "git fetch origin",
    "git rebase origin/main",
    # spec 118: with app-writes on, a commit names the hook input's session
    'git commit -m "Add the hooks" --trailer "Shipmill-Session: 00000000-0000-4000-8000-000000000000"'
    " -- hooks/delivery.py",
    "gh pr view 7 --json state,mergeable,statusCheckRollup",
    "gh pr checks 7",
    "gh issue view 7 --comments",
    "gh run view 123 --log-failed",
    "gh api repos/shipmill/shipmill/pulls/7",
    "gh api graphql -f query='query { repository(owner: $o, name: $r) { id } }' -f o=shipmill -f r=shipmill",
    "uv run pytest -q",
    "uv run --no-project python skills/github-issue-triage/scripts/specs.py check",
)


@pytest.mark.parametrize("command", GATE_COMMANDS)
def test_the_gates_own_commands_pass_with_app_id(box: Sandbox, command: str) -> None:
    allowed(bash(command, box.app))


def test_plain_gh_merge_is_refused_with_app_id(box: Sandbox) -> None:
    """D-14: a squash merge is a write too, so with app_id it goes through shipmill gh"""
    result = hook(fixture("bash-rebase-merge-allowed.json", box.app))
    assert refused(result, "app-writes", "D-14") == [*SHIPMILL, "gh", "pr", "merge", "412", "--squash"]


# --- S-026-8: reading the command ------------------------------------------------------------


@pytest.mark.parametrize(
    "command",
    [
        "git status && gh pr merge 7 --rebase",
        "false || gh pr merge 7 --rebase",
        "echo merging; gh pr merge 7 --rebase",
        "echo y | gh pr merge 7 --rebase",
        "git fetch origin\ngh pr merge 7 --rebase",
        "A=1 B='two words' gh pr merge 7 --rebase",
        "env A=1 gh pr merge 7 --rebase",
        "gh pr merge 7 --rebase 2>&1 | tail -5",
        "for n in 7 8; do gh pr merge $n --rebase; done",
        "(gh pr merge 7 --rebase)",
        "# merge it\ngh pr merge 7 --rebase",
        "gh pr merge 7 \\\n  --rebase",
        "cat <<'EOF'\nhello\nEOF\ngh pr merge 7 --rebase",
    ],
)
def test_s026_8_refused_command_found_in_a_compound_command(box: Sandbox, command: str) -> None:
    refused(bash(command, box.agents), "rebase-merge", "D-96")


def test_s026_8_cd_and_git_c_decide_the_repo(box: Sandbox) -> None:
    refused(bash(f"cd {box.agents} && gh pr merge 7 --rebase", box.outside), "rebase-merge", "D-96")
    refused(bash(f"cd {box.agents}/.github && git push -f origin x", box.outside), "force-push", "D-36")
    refused(bash(f"git -C {box.agents} push -f origin x", box.outside), "force-push", "D-36")
    refused(bash(f"git -C {box.outside} -C ../agents push -f origin x", box.outside), "force-push", "D-36")
    allowed(bash(f"cd {box.outside} && gh pr merge 7 --rebase", box.agents))
    allowed(bash(f"cd {box.release} && git push --force", box.agents))
    allowed(bash(f"git -C {box.outside} push -f origin x", box.agents))
    allowed(bash(f"(cd {box.agents}); gh pr merge 7 --rebase", box.outside))
    refused(bash(f"(cd {box.outside}); gh pr merge 7 --rebase", box.agents), "rebase-merge", "D-96")


def test_s026_8_app_writes_follows_cd_to_the_app_repo(box: Sandbox) -> None:
    refused(bash(f"cd {box.app} && gh pr comment 7 --body hi", box.agents), "app-writes", "D-14")
    allowed(bash(f"cd {box.agents} && gh pr comment 7 --body hi", box.app))


def test_s026_8_worktree_git_file_marks_the_repo(box: Sandbox, tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    _git("worktree", "add", "-q", "-b", "hooks-tree", str(tree), cwd=box.app)
    assert (tree / ".git").is_file()
    (tree / "sub").mkdir()
    refused(bash("gh pr comment 7 --body hi", tree / "sub"), "app-writes", "D-14")
    _git("worktree", "remove", "--force", str(tree), cwd=box.app)


@pytest.mark.parametrize(
    "command",
    [
        "gh pr merge 7 --rebase 'unclosed",
        "bash -c 'gh pr merge 7 --rebase'",
        'sh -c "git push --force origin x"',
        'eval "gh pr merge 7 --rebase"',
        "echo $(gh pr merge 7 --rebase)",
        'echo "$(git push -f origin x)"',
        "cat <<'EOF'\ngit push --force origin x\ngh pr merge 7 --rebase\nEOF",
        "git commit -m 'never run gh pr merge 7 --rebase && git push -f'",
        "git commit -m \"$(cat <<'EOF'\nNo git push --force here\nEOF\n)\" -- hooks/delivery.py",
        "ls # git push --force",
        "git push --force-with-lease=x:$(git rev-parse origin/x) origin x",
    ],
)
def test_s026_8_unparsed_constructs_pass(box: Sandbox, command: str) -> None:
    allowed(bash(command, box.agents))


def test_s026_8_here_document_body_is_not_a_command(box: Sandbox) -> None:
    command = "uvx --from x shipmill gh pr create --body-file - <<'EOF'\nWe never git push --force origin main\nEOF"
    allowed(bash(command, box.app))
    refused(bash(command.replace("uvx --from x shipmill gh", "gh"), box.app), "app-writes", "D-14")


QUOTED_BODY = (
    "uvx --from x shipmill gh pr create --title T --body \"$(cat <<'EOF'\n"
    'The hook refuses "a && gh pr merge 5 --rebase" and "x; git push -f origin x"\n'
    "Don't (ever) do it\n"
    'EOF\n)" && echo done'
)


def test_s026_8_double_quotes_in_a_quoted_substitution_are_its_own(box: Sandbox) -> None:
    """A body's quotes inside "$(cat <<'EOF' ... EOF)" don't end the quotes around it"""
    allowed(bash(QUOTED_BODY, box.app))
    commit = "git commit --trailer=Shipmill-Session=00000000-0000-4000-8000-000000000000"  # spec 118
    allowed(bash(QUOTED_BODY.replace("uvx --from x shipmill gh pr create", commit), box.app))
    instead = refused(bash(QUOTED_BODY.replace("uvx --from x shipmill gh", "gh"), box.app), "app-writes", "D-14")
    assert instead[:-1] == [*SHIPMILL, "gh", "pr", "create", "--title", "T", "--body"]
    assert instead[-1].startswith("$(cat <<'EOF'") and 'refuses "a && gh pr merge 5 --rebase"' in instead[-1]


# --- S-026-9: what a refusal says ------------------------------------------------------------


def test_s026_9_refusal_cuts_the_command_to_200_characters(box: Sandbox) -> None:
    body = "x" * 300
    result = bash(f"gh pr merge 7 --rebase --body {body}", box.agents)
    refused(result, "rebase-merge", "D-96")
    first = result.stderr.splitlines()[0]
    assert first == f"shipmill hook rebase-merge: {f'gh pr merge 7 --rebase --body {body}'[:200]}"


def test_s026_9_refusal_stays_three_lines_with_a_multiline_argument(box: Sandbox) -> None:
    result = bash("gh pr comment 7 --body 'line one\nline two'", box.app)
    refused(result, "app-writes", "D-14")


# --- the script as a process answers as main in process --------------------------------------

AS_PROCESS = [*((p.name, "pre") for p in sorted(FIXTURES.glob("bash-*.json"))), ("read-tool.json", "pre")]


def answer(result: subprocess.CompletedProcess[str]) -> tuple[int, str, str]:
    return result.returncode, result.stdout, result.stderr


@pytest.mark.parametrize(("name", "mode"), AS_PROCESS)
@pytest.mark.parametrize("where", ["app", "agents"])
def test_the_script_as_a_process_answers_as_main(box: Sandbox, name: str, mode: str, where: str) -> None:
    """hook() calls main in process; Claude Code starts the script, whose stdout stays empty"""
    data = fixture(name, getattr(box, where))
    assert answer(process(data, mode)) == answer(hook(data, mode))


@pytest.mark.parametrize(("text", "mode"), [("not json", "pre"), (json.dumps({"hook_event_name": "x"}), "post")])
def test_bad_input_as_a_process_answers_as_main(text: str, mode: str) -> None:
    assert answer(process(text, mode)) == answer(hook(text, mode))
    assert answer(process(text, "both")) == answer(hook(text, "both"))


# --- S-026-10: no subprocess, one config read ------------------------------------------------


@pytest.fixture(scope="module")
def delivery() -> ModuleType:
    return DELIVERY


@dataclass
class Counted:
    """The script's injected runner and config reader, counting their calls"""

    runs: int = 0
    reads: int = 0

    def runner(self, cmd: Sequence[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        self.runs += 1
        return subprocess.CompletedProcess(list(cmd), 0, "", "")

    def read(self, path: Path) -> str | None:
        self.reads += 1
        return path.read_text(encoding="utf-8") if path.is_file() else None


def in_process(delivery: ModuleType, data: dict[str, Any], mode: str = "pre") -> tuple[int, Counted]:
    counted = Counted()
    stderr = io.StringIO()
    code = delivery.main([mode], io.StringIO(json.dumps(data)), stderr, counted.runner, counted.read, env=AVAILABLE)
    assert isinstance(code, int)
    return code, counted


@pytest.mark.parametrize(
    "command",
    [
        "ls",
        "git status",
        "gh pr view 7",
        "gh pr comment 7 --body hi",
        "gh pr merge 7 --rebase",
        "gh pr merge 7 --squash && gh pr comment 7 -b merged && gh issue close 8",
        "shipmill gh pr merge 7 --squash; uvx --from x shipmill gh issue close 8",
        "cd .github && gh api -X POST repos/o/r/issues -f title=x",
        "cp owner/notes.md /tmp/notes.md",
        "mv README.md docs/ && rsync -a owner/ host:backup/ && cp -r . /tmp/copy",
    ],
)
def test_s026_10_no_subprocess_and_one_config_read(delivery: ModuleType, box: Sandbox, command: str) -> None:
    code, counted = in_process(delivery, fixture("bash-read.json", box.app, command))
    assert code in (0, 2)
    assert counted.runs == 0
    assert counted.reads <= 1


def test_s026_10_only_git_push_starts_git(delivery: ModuleType, box: Sandbox, tmp_path: Path) -> None:
    """A push asks git for origin/HEAD (the counting runner answers nothing, so no more), then
    runs the leak check (spec 081); switched off, it runs only the leak check, and in a repo
    without [agents] it runs nothing"""
    _, counted = in_process(delivery, fixture("bash-read.json", box.app, "git push origin feat/x"))
    assert (counted.runs, counted.reads) == (2, 1)
    _, counted = in_process(delivery, fixture("bash-read.json", box.app, "git push && git push origin HEAD"))
    assert (counted.runs, counted.reads) == (4, 1)
    off = git_repo(tmp_path / "off", AGENTS + "[hooks]\ndefault_branch = false\n")
    _, counted = in_process(delivery, fixture("bash-read.json", off, "git push origin main"))
    assert (counted.runs, counted.reads) == (1, 1)
    _, counted = in_process(delivery, fixture("bash-read.json", box.release, "git push origin main"))
    assert counted.runs == 0


def test_s026_10_unguarded_command_reads_no_config(delivery: ModuleType, box: Sandbox) -> None:
    _, counted = in_process(delivery, fixture("bash-read.json", box.app, "ls && git status && gh pr view 7"))
    assert (counted.runs, counted.reads) == (0, 0)


@pytest.mark.parametrize("name", ["post-edit.json", "post-write.json", "post-multiedit.json"])
def test_s026_10_edit_starts_no_subprocess(delivery: ModuleType, box: Sandbox, name: str) -> None:
    data = fixture(name, box.app)
    data["tool_input"]["file_path"] = str(box.app / "src" / "app.py")
    assert in_process(delivery, data, "post") == (0, Counted(0, 0))
    allowed(hook(data, "post"))


def test_s026_10_edit_of_a_checked_path_outside_agents_starts_no_subprocess(delivery: ModuleType, box: Sandbox) -> None:
    for root in (box.release, box.bare):
        data = edit("post-product-check.json", root, "docs/product.md")
        assert in_process(delivery, data, "post")[0] == 0
        assert in_process(delivery, data, "post")[1].runs == 0


# --- S-026-13: the checks after an edit ------------------------------------------------------

STUB = """#!{python}
import json, os, sys
with open(os.environ["STUB_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
sys.stdout.write(os.environ.get("STUB_OUT", ""))
sys.stderr.write(os.environ.get("STUB_ERR", ""))
sys.exit(int(os.environ["STUB_EXIT"]))
"""


def edit(name: str, root: Path, rel: str) -> dict[str, Any]:
    """A PostToolUse fixture's input for an edit of rel in root"""
    data = fixture(name, root)
    data["tool_input"]["file_path"] = str(root / rel)
    return data


@dataclass(frozen=True)
class Stub:
    """A shipmill first on PATH that records its arguments and exits as the test sets"""

    bin: Path
    log: Path

    def env(self, code: int, out: str, err: str) -> dict[str, str]:
        return {
            "PATH": str(self.bin),
            "STUB_LOG": str(self.log),
            "STUB_EXIT": str(code),
            "STUB_OUT": out,
            "STUB_ERR": err,
        }

    def run(
        self, data: dict[str, Any], code: int = 0, out: str = "", err: str = ""
    ) -> subprocess.CompletedProcess[str]:
        """The post hook in process, its checks started with only the stub on PATH"""
        env = self.env(code, out, err)

        def runner(cmd: Sequence[str], cwd: Path) -> subprocess.CompletedProcess[str]:
            return subprocess.run(list(cmd), cwd=cwd, env=env, capture_output=True, text=True, check=False)

        stderr = io.StringIO()
        result = DELIVERY.main(["post"], io.StringIO(json.dumps(data)), stderr, runner)
        assert isinstance(result, int)
        return subprocess.CompletedProcess([str(SCRIPT), "post"], result, "", stderr.getvalue())

    def process(
        self, data: dict[str, Any], code: int = 0, out: str = "", err: str = ""
    ) -> subprocess.CompletedProcess[str]:
        """The post hook as a subprocess with only the stub on PATH"""
        return subprocess.run(
            [sys.executable, str(SCRIPT), "post"],
            input=json.dumps(data),
            cwd=data["cwd"],
            env=self.env(code, out, err),
            capture_output=True,
            text=True,
            check=False,
        )

    def calls(self) -> list[list[str]]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]


def stub_on_path(tmp_path: Path, program: str) -> Stub:
    """A PATH holding only program, a stub"""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / program
    script.write_text(STUB.format(python=sys.executable), encoding="utf-8")
    script.chmod(0o755)
    return Stub(bin_dir, tmp_path / "calls.jsonl")


@pytest.fixture
def stub(tmp_path: Path) -> Stub:
    return stub_on_path(tmp_path, "uvx")  # the hooks run `uvx shipmill==<version>` (spec 031)


def checked(*problems: str) -> str:
    """What `product check` and `review check` print off a terminal"""
    return json.dumps({"ok": True, "command": "x check", "well_formed": not problems, "problems": problems}) + "\n"


CRASHED = json.dumps(
    {"ok": False, "command": "x check", "refusals": [{"code": "INTERNAL", "message": "KeyError", "problems": ["x"]}]}
)
EDIT_FIXTURES = ["post-edit.json", "post-write.json", "post-multiedit.json"]
CHECKED = [
    ("docs/product.md", "product"),
    ("docs/product/goals.md", "product"),
    ("docs/product/areas/release.md", "product"),
    ("REVIEW.md", "review"),
    ("src/shipmill/REVIEW.md", "review"),
]


def check_call(check: str, root: Path) -> list[str]:
    """The CLI call an edit's check makes; the direction's reads only the checkout (S-071-13)"""
    local = ["--local"] if check == "product" else []
    return [PINNED, check, "check", *local, "--repo", str(root)]


# proves: S-071-13
@pytest.mark.parametrize("name", EDIT_FIXTURES)
@pytest.mark.parametrize(("rel", "check"), CHECKED)
def test_s026_13_edit_runs_its_check_and_a_pass_is_silent(
    box: Sandbox, stub: Stub, name: str, rel: str, check: str
) -> None:
    allowed(stub.run(edit(name, box.agents, rel), 0, out="ok\n"))
    assert stub.calls() == [check_call(check, box.agents)]


@pytest.mark.parametrize(("rel", "check"), CHECKED)
def test_s026_13_a_failed_check_exits_2_with_its_output(box: Sandbox, stub: Stub, rel: str, check: str) -> None:
    """S-175-3: each problem of the check's answer on a line"""
    broken = (f"{rel}:5: a line the {check} check refuses", f"{rel}:7: another")
    result = stub.run(edit("post-edit.json", box.agents, rel), 1, out=checked(*broken), err="a note\n")
    assert (result.returncode, result.stdout, result.stderr) == (2, "", "".join(f"{p}\n" for p in broken))


@pytest.mark.parametrize(("rel", "check"), CHECKED)
def test_s026_13_a_check_exiting_2_exits_1(box: Sandbox, stub: Stub, rel: str, check: str) -> None:
    result = stub.run(edit("post-write.json", box.agents, rel), 2, err="error: bad input")
    assert result.returncode == 1
    assert result.stderr.startswith("error: bad input\n")
    assert shlex.join(check_call(check, box.agents)[1:]) in result.stderr and "exited 2" in result.stderr


def test_s026_13_a_check_that_cant_start_exits_1(box: Sandbox, tmp_path: Path) -> None:
    """No uvx on PATH: a visible error, not a crash"""
    empty = tmp_path / "empty"
    empty.mkdir()
    result = Stub(empty, tmp_path / "calls.jsonl").run(edit("post-product-check.json", box.agents, "docs/product.md"))
    assert result.returncode == 1
    lines = result.stderr.splitlines()
    assert len(lines) == 1 and lines[0].startswith(f"shipmill hook: uvx {PINNED} ") and "didn't start" in lines[0]


def test_s031_4_the_check_runs_the_pinned_cli_even_with_shipmill_on_path(box: Sandbox, tmp_path: Path) -> None:
    """D-43: never a bare shipmill from PATH; the version is the plugin.json one folder above hooks/"""
    uvx = stub_on_path(tmp_path, "uvx")
    shipped = uvx.bin / "shipmill"
    shipped.write_text((uvx.bin / "uvx").read_text(encoding="utf-8"), encoding="utf-8")
    shipped.chmod(0o755)
    result = uvx.run(edit("post-review-check.json", box.agents, "REVIEW.md"), 1, out=checked("REVIEW.md:3: no rule"))
    assert (result.returncode, result.stderr) == (2, "REVIEW.md:3: no rule\n")
    assert uvx.calls() == [[*SHIPMILL[1:], "review", "check", "--repo", str(box.agents)]]
    assert (
        PINNED.removeprefix("shipmill==")
        == json.loads((SCRIPT.parents[1] / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
    )


def test_s026_13_exit_1_with_no_report_is_a_check_that_didnt_run(box: Sandbox, tmp_path: Path) -> None:
    """uvx exits 1 when it can't fetch shipmill (offline), and a traceback exits 1; the checks
    name each problem in their JSON, so exit 1 with none is an error, not a finding"""
    failing = stub_on_path(tmp_path, "uvx")
    err = "error: Failed to resolve `--with` requirement\n"
    result = failing.run(edit("post-review-check.json", box.agents, "REVIEW.md"), 1, err=err)
    assert result.returncode == 1
    assert result.stderr.startswith(err) and "exited 1" in result.stderr


@pytest.mark.parametrize(
    "out",
    [CRASHED, "Traceback: x\n", checked(), "[]", '{"ok": true, "problems": "x"}'],
    ids=["crash", "no json", "no problem", "a list", "problems of another shape"],
)
@pytest.mark.parametrize(("rel", "check"), CHECKED)
def test_s175_3_an_exit_1_that_names_no_problem_is_no_finding(
    box: Sandbox, stub: Stub, rel: str, check: str, out: str
) -> None:
    """S-175-3: a check that crashed answers `ok` false on stdout and exits 1: the hook exits 1"""
    result = stub.run(edit("post-edit.json", box.agents, rel), 1, out=out)
    assert (result.returncode, result.stdout) == (1, "")
    assert out.strip() in result.stderr and "exited 1" in result.stderr


@pytest.mark.parametrize(
    "rel",
    [
        "src/app.py",
        "docs/productivity.md",
        "docs/product.md.bak",
        "docs/specs/024-intent.md",
        "REVIEW.md.orig",
        "README.md",
    ],
)
def test_s026_13_other_paths_run_no_check(box: Sandbox, stub: Stub, rel: str) -> None:
    for name in EDIT_FIXTURES:
        allowed(stub.run(edit(name, box.agents, rel), 1, out="must not run\n"))
    assert stub.calls() == []


def test_s026_13_no_check_outside_a_repo_with_agents(box: Sandbox, stub: Stub) -> None:
    for root in (box.release, box.bare):
        allowed(stub.run(edit("post-product-check.json", root, "docs/product.md"), 1, out="must not run\n"))
        allowed(stub.run(edit("post-review-check.json", root, "REVIEW.md"), 1, out="must not run\n"))
    outside = fixture("post-review-check.json", box.outside)
    outside["tool_input"]["file_path"] = str(box.outside / "REVIEW.md")
    allowed(stub.run(outside, 1, out="must not run\n"))
    assert stub.calls() == []


def test_s026_13_a_relative_file_path_is_read_against_the_cwd(box: Sandbox, stub: Stub) -> None:
    data = fixture("post-product-check.json", box.agents / ".github")
    data["tool_input"]["file_path"] = "../docs/product.md"
    allowed(stub.run(data))
    assert stub.calls() == [check_call("product", box.agents)]


def test_s026_13_a_broken_config_exits_1_naming_it(tmp_path: Path, stub: Stub) -> None:
    root = git_repo(tmp_path / "broken", "[agents\n")
    result = stub.run(edit("post-product-check.json", root, "docs/product.md"))
    assert result.returncode == 1 and "doesn't parse" in result.stderr
    assert stub.calls() == []


def test_s026_17_post_fixtures_hold_a_case_for_each_check(box: Sandbox, stub: Stub) -> None:
    for name, check in (("post-product-check.json", "product"), ("post-review-check.json", "review")):
        data = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
        assert data["hook_event_name"] == "PostToolUse" and data["tool_name"] in ("Edit", "Write", "MultiEdit")
        assert "tool_response" in data
        rel = Path(data["tool_input"]["file_path"]).relative_to(data["cwd"]).as_posix()
        stub.log.unlink(missing_ok=True)
        allowed(stub.run(edit(name, box.agents, rel)))
        assert stub.calls() == [check_call(check, box.agents)]


@pytest.mark.parametrize(
    ("code", "out", "err"), [(0, "ok\n", ""), (1, checked("REVIEW.md:3: no rule"), "1 problem\n"), (2, "", "bad")]
)
def test_the_post_hook_as_a_process_answers_as_main(
    box: Sandbox, tmp_path: Path, code: int, out: str, err: str
) -> None:
    """Stub.run calls main in process; as a process the script starts the same check"""
    data = edit("post-review-check.json", box.agents, "REVIEW.md")
    (tmp_path / "main").mkdir()
    (tmp_path / "process").mkdir()
    in_process, started = stub_on_path(tmp_path / "main", "uvx"), stub_on_path(tmp_path / "process", "uvx")
    assert answer(started.process(data, code, out, err)) == answer(in_process.run(data, code, out, err))
    assert started.calls() == in_process.calls() == [[PINNED, "review", "check", "--repo", str(box.agents)]]


# --- S-031-4: the CLI the hooks run is the plugin's own release -----------------------------

BROKEN_PLUGIN = [
    (None, "is missing"),
    ("{not json", "is not JSON"),
    ('{"name": "shipmill"}', "version is None, not X.Y.Z"),
    ('{"version": "0.57"}', "version is '0.57', not X.Y.Z"),
    ('{"version": "v0.57.0"}', "version is 'v0.57.0', not X.Y.Z"),
    ('["0.57.0"]', "version is None, not X.Y.Z"),
]


def plugin_json(folder: Path, text: str | None) -> Path:
    path = folder / ".claude-plugin" / "plugin.json"
    if text is not None:
        path.parent.mkdir(parents=True)
        path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize(("text", "said"), BROKEN_PLUGIN)
def test_s031_4_a_broken_plugin_json_exits_2_naming_it(
    delivery: ModuleType, box: Sandbox, tmp_path: Path, text: str | None, said: str
) -> None:
    path = plugin_json(tmp_path, text)
    for mode, data in (
        ("post", edit("post-review-check.json", box.agents, "REVIEW.md")),
        ("pre", fixture("bash-read.json", box.app, "gh pr comment 7 --body hi")),  # its Instead names the CLI
    ):
        counted, stderr = Counted(), io.StringIO()
        code = delivery.main(
            [mode], io.StringIO(json.dumps(data)), stderr, counted.runner, counted.read, path, AVAILABLE
        )
        assert (code, counted.runs) == (2, 0), stderr.getvalue()
        assert stderr.getvalue().startswith(f"shipmill hook: {path}") and said in stderr.getvalue()


def test_s031_4_the_hooks_read_the_version_of_their_own_plugin(
    delivery: ModuleType, box: Sandbox, tmp_path: Path
) -> None:
    path = plugin_json(tmp_path, '{"name": "shipmill", "version": "9.8.7"}')
    seen: list[list[str]] = []

    def runner(cmd: Sequence[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        seen.append(list(cmd))
        return subprocess.CompletedProcess(list(cmd), 0, "", "")

    data = edit("post-review-check.json", box.agents, "REVIEW.md")
    assert delivery.main(["post"], io.StringIO(json.dumps(data)), io.StringIO(), runner, Counted().read, path) == 0
    assert seen == [["uvx", "shipmill==9.8.7", "review", "check", "--repo", str(box.agents)]]
    stderr = io.StringIO()
    pre = fixture("bash-read.json", box.app, "gh pr comment 7 --body hi")
    assert delivery.main(["pre"], io.StringIO(json.dumps(pre)), stderr, runner, Counted().read, path, AVAILABLE) == 2
    assert stderr.getvalue().splitlines()[2] == "Instead: uvx shipmill==9.8.7 gh pr comment 7 --body hi"
    assert delivery.PLUGIN_JSON == ROOT / ".claude-plugin" / "plugin.json"  # one folder above hooks/


# --- S-026-11: the input ---------------------------------------------------------------------


def without(data: dict[str, Any], key: str) -> dict[str, Any]:
    return {k: v for k, v in data.items() if k != key}


@pytest.mark.parametrize("key", ["hook_event_name", "tool_name", "tool_input"])
def test_s026_11_missing_field_exits_1_naming_it(box: Sandbox, key: str) -> None:
    for name, mode in (("bash-rebase-merge-refused.json", "pre"), ("post-edit.json", "post")):
        result = hook(without(fixture(name, box.agents), key), mode)
        assert result.returncode == 1
        assert key in result.stderr


@pytest.mark.parametrize("text", ["", "not json", "[]", '"gh pr merge 7 --rebase"', "null"])
def test_s026_11_not_a_json_object_exits_1(text: str) -> None:
    result = hook(text, "pre")
    assert result.returncode == 1
    assert "JSON" in result.stderr


def test_s026_11_wrong_shapes_exit_1(box: Sandbox) -> None:
    data = fixture("bash-rebase-merge-refused.json", box.agents)
    for broken, named in (
        ({**data, "tool_input": "gh pr merge 7 --rebase"}, "tool_input"),
        ({**data, "tool_input": {"description": "x"}}, "tool_input.command"),
        ({**data, "tool_name": 3}, "tool_name"),
        ({**data, "cwd": "relative/dir"}, "cwd"),
        ({**data, "hook_event_name": "PostToolUse"}, "PreToolUse"),
    ):
        result = hook(broken, "pre")
        assert result.returncode == 1 and named in result.stderr, result.stderr
    edit = fixture("post-edit.json", box.agents)
    result = hook({**edit, "tool_input": {"content": "x"}}, "post")
    assert result.returncode == 1 and "tool_input.file_path" in result.stderr


def test_s026_11_unknown_mode_exits_1(box: Sandbox) -> None:
    result = hook(fixture("bash-rebase-merge-refused.json", box.agents), "both")
    assert result.returncode == 1 and "usage" in result.stderr


def test_s026_11_unchecked_tool_exits_0(box: Sandbox) -> None:
    allowed(hook(fixture("read-tool.json", box.app)))
    post = fixture("post-edit.json", box.app)
    allowed(hook({**post, "tool_name": "Bash", "tool_input": {"command": "gh pr merge 7 --rebase"}}, "post"))


# --- S-026-12: a broken config ---------------------------------------------------------------

BROKEN = [
    ("[agents\napp_id = 1\n", "doesn't parse"),
    ("[agents]\napp_id = 'x'\n", "app_id"),
    ("[agents]\napp_id = 0\n", "app_id"),
    ("[agents]\napp_id = true\n", "app_id"),
    ("[agents]\n[hooks]\ndefault_branch = 'no'\n", "default_branch"),
    ("[agents]\n[hooks]\nprivate = 'owner/**'\n", "private"),
    ("[agents]\n[hooks]\nprivate = [1]\n", "private"),
    ("[agents]\n[hooks]\nsecret = true\n", "secret"),
    ("agents = 1\n", "[agents]"),
]
GUARDED = ["gh pr comment 7 --body hi", "git push origin feat/x", "gh pr merge 7 --squash", "git push --force"]
UNGUARDED = ["ls", "git status", "gh pr view 7", f"uvx {PINNED} gh pr comment 7 --body hi"]


@pytest.mark.parametrize(("config", "error"), BROKEN)
def test_s026_12_broken_config_refuses_guarded_commands(tmp_path: Path, config: str, error: str) -> None:
    root = git_repo(tmp_path / "broken", config)
    for command in GUARDED:
        result = bash(command, root)
        assert result.returncode == 2, (command, result.stderr)
        lines = result.stderr.splitlines()
        assert len(lines) == 3 and lines[0].startswith("shipmill hook config: ")
        assert lines[1].startswith("Rule: ") and error in lines[1] and lines[1].endswith(" (.github/shipmill.toml)")
        assert lines[2].startswith("Instead: fix .github/shipmill.toml")
    for command in UNGUARDED:
        allowed(bash(command, root))


def test_s026_12_a_valid_hooks_section_is_read(tmp_path: Path) -> None:
    config = '[agents]\napp_id = 5209412\n[hooks]\ndefault_branch = false\nprivate = ["owner/**"]\n'
    root = git_repo(tmp_path / "hooks", config)
    refused(bash("gh pr comment 7 --body hi", root), "app-writes", "D-14")
    allowed(bash("git push origin feat/x", root))


# --- S-037-11: [agents] identity leaves the hooks as they were -----------------------------------


@pytest.fixture(scope="module")
def twin(tmp_path_factory: pytest.TempPathFactory) -> Sandbox:
    """box's repos with [agents] identity set: "app" beside app_id, "host" without it"""
    base = tmp_path_factory.mktemp("identity")
    outside = base / "outside"
    outside.mkdir()
    return Sandbox(
        app=git_repo(base / "app", APP.replace("[agents]\n", '[agents]\nidentity = "app"\n'), origin=True),
        agents=git_repo(base / "agents", AGENTS + 'identity = "host"\n'),
        release=git_repo(base / "release", RELEASE_ONLY),
        bare=git_repo(base / "bare", None),
        outside=outside,
    )


FIXTURE_ROOT = "/home/user/project/"


def anywhere(result: subprocess.CompletedProcess[str], root: Path) -> tuple[int, str, str]:
    """The hook's answer with the repo's own path taken out, so two repos compare"""
    return result.returncode, result.stdout.replace(str(root), "<root>"), result.stderr.replace(str(root), "<root>")


@pytest.mark.parametrize("name", sorted(p.name for p in FIXTURES.glob("*.json")))
@pytest.mark.parametrize("where", ["app", "agents"])
def test_s037_11_every_fixture_answers_alike_with_identity_set(
    box: Sandbox, twin: Sandbox, stub: Stub, name: str, where: str
) -> None:
    answers = []
    for sandbox in (box, twin):
        root: Path = getattr(sandbox, where)
        data = fixture(name, root)
        if data["hook_event_name"] == "PostToolUse":  # the edit lands in the repo, so its checks run
            data["tool_input"]["file_path"] = str(root / data["tool_input"]["file_path"].removeprefix(FIXTURE_ROOT))
            answers.append(anywhere(stub.run(data), root))
        else:
            answers.append(anywhere(hook(data, "stop" if data["hook_event_name"] == "Stop" else "pre"), root))
    assert answers[0] == answers[1]


# --- D-82: a gate session's uv run starts only Python and the project's tools (#1018) ------------


def test_d82_the_gate_and_the_hook_name_the_same_gate_session_variable() -> None:
    """The gate sets the variable the hook reads; the hook can't import the package (it runs
    under --no-project), so this test is what keeps the two names one (#1025)"""
    assert DELIVERY.GATE_SESSION == GATE_SESSION


def gate_env() -> dict[str, str]:
    """The hook's environment in a session shipmill gate started headless"""
    return {**AVAILABLE, GATE_SESSION: "1"}


UV_ALLOWED = [
    "uv run --no-project python skills/github-issue-triage/scripts/specs.py check",
    "uv run python -m pytest",
    "uv run python3 x.py",
    "uv run pytest -q -n auto tests/test_delivery_hooks.py",
    "uv run ruff check src tests skills hooks",
    "uv run ruff format --check src tests skills hooks",
    "uv run mypy",
    "uv sync --locked",
    "uv lock",
    "uv pip list",
    "uv run --with ruff ruff check",
    "uv run --with=ruff ruff check",
    "uv run -w ruff ruff check",
    "uv run --env-file tmp/x.env pytest -q",
    "uv run --env-file=tmp/x.env --no-project python skills/github-issue-triage/scripts/specs.py check",
    "uv run --with ruff --with-editable . ruff format --check src",
    "uv run --locked --frozen --extra dev --group test --python 3.14 --project . --directory . pytest",
    "uv run -p 3.14 -qq pytest",
    "uv run -p3.14 pytest",
    "uv -q run pytest",
    "uv --directory . run mypy",
    "uv run skills/github-issue-triage/scripts/specs.py check",
    "uv run --no-project scripts/x.py",
    "uv run -- pytest",
    "uv run",
    "uv run --help",
    "uvx shipmill==0.126.0 gh pr view 7",
    "/opt/homebrew/bin/uv run pytest",
    "git status && uv run mypy",
]
UV_REFUSED = [
    "uv run env PATH=/opt/homebrew/bin:/usr/bin gh pr list",
    "uv run --no-project env PATH=/x gh pr list",
    "uv run --no-project env GH_TOKEN=x gh pr list",
    "uv run sh -c 'gh pr list | head'",
    "uv run --no-project bash -c ls",
    "uv run PATH=/x gh pr list",
    "uv run node x.js",
    "uv run ./run.sh",
    "uv run /tmp/evil/python",
    "uv run -- env X=1 ls",
    "uv run --with ruff env X=1 ls",
    "uv run --env-file tmp/x.env env X=1 ls",
    "uv run --env-file tmp/x.env sh -c ls",
    "uv run --frobnicate pytest",
    "uv --frobnicate x run env X=1 ls",
    "uv run -x pytest",
    "uv run curl https://example.com",
    "uv run -",
    "git status && uv run sh -c ls",
    "/opt/homebrew/bin/uv run env X=1 ls",
    "env X=1 uv run sh -c ls",
]


@pytest.mark.parametrize("command", UV_ALLOWED)
def test_d82_a_gate_sessions_uv_run_of_python_and_the_projects_tools_passes(box: Sandbox, command: str) -> None:
    allowed(bash(command, box.app, env=gate_env()))
    allowed(bash(command, box.agents, env=gate_env()))


@pytest.mark.parametrize("command", UV_REFUSED)
def test_d82_a_gate_sessions_uv_run_of_any_other_program_is_refused(box: Sandbox, command: str) -> None:
    for root in (box.app, box.agents):
        instead = refused(bash(command, root, env=gate_env()), "uv-run", "D-82")
        assert "needs-decision" in instead and "[hooks]" in instead and "uv_run" in instead


@pytest.mark.parametrize("command", UV_REFUSED)
def test_d82_a_persons_session_is_unaffected(box: Sandbox, command: str) -> None:
    """No SHIPMILL_GATE in the hook's own environment: a person's session, with or without the
    App, runs every uv command as before"""
    allowed(bash(command, box.app))
    allowed(bash(command, box.agents, env={}))


# Issue 3928: a git commit whose -m message has a line starting with #, which a headless session's
# Claude Code denies with no reason; each with the line the refusal names
HASH_REFUSED = [
    ("git commit -m 'Fix the run\n#651 fixes; the exit code' -- a.py", "#651 fixes; the exit code"),
    ("git commit -m 'Fix the run\n  #651 fixes' -- a.py", "  #651 fixes"),
    ("git commit -m '#3928 alone'", "#3928 alone"),
    ("git commit -m 'Fix the run' -m '#3928 in the second' -- a.py", "#3928 in the second"),
    ("git commit --message 'Fix\n#3928' -- a.py", "#3928"),
    ("git commit --message='Fix\n#3928' -- a.py", "#3928"),
    ("git commit -m='Fix\n#3928' -- a.py", "#3928"),
    ("git commit -m'Fix\n#3928' -- a.py", "#3928"),
    ("git commit -am 'Fix\n#3928'", "#3928"),
    ("git -C . commit -m 'Fix\n#3928' --trailer 'Refs: x' -- a.py", "#3928"),
]
HASH_ALLOWED = [
    "git commit -m 'Fix issue #651, the exit code' -- a.py",
    "git commit -m 'Fix the run\nfor issue 651 (#651)' -- a.py",
    "git commit -F msg.txt -- a.py",
    "git commit --trailer '#Refs: 651' -m 'Fix' -- a.py",
    "git commit -m 'Fix' -- '#odd.py'",
    "git commit -C HEAD -m 'Fix' -- a.py",
    "git log --format='%s\n#x'",
]


@pytest.mark.parametrize(("command", "line"), HASH_REFUSED)
def test_3928_a_gate_sessions_commit_with_a_message_line_starting_with_hash_is_refused(
    box: Sandbox, command: str, line: str
) -> None:
    instead = refused(bash(command, box.agents, env=gate_env()), "commit-message", "D-82")
    assert line in instead and "issue" in instead
    words = shlex.split(command.replace("\n", "\\n"))  # the Instead line writes a newline as \n
    assert instead[-len(words) :] == words


@pytest.mark.parametrize("command", HASH_ALLOWED)
def test_3928_a_hash_inside_a_line_or_outside_the_message_passes(box: Sandbox, command: str) -> None:
    allowed(bash(command, box.agents, env=gate_env()))


@pytest.mark.parametrize(("command", "line"), HASH_REFUSED)
def test_3928_a_persons_session_commits_as_before(box: Sandbox, command: str, line: str) -> None:
    allowed(bash(command, box.agents))


def test_3928_the_refusal_keeps_the_session_trailers_fix(box: Sandbox) -> None:
    """Where session-trailer would refuse too, the Instead line names the trailer it adds"""
    command = "git commit -m 'Fix\n#3928' -- a.py"
    instead = refused(bash(command, box.app, env=gate_env()), "commit-message", "D-82")
    assert "#3928" in instead and "Shipmill-Session: 00000000-0000-4000-8000-000000000000" in instead


@pytest.mark.parametrize("value", ["", "0", "true", "yes"])
def test_d82_only_shipmill_gate_1_marks_a_gate_session(box: Sandbox, value: str) -> None:
    allowed(bash("uv run env X=1 ls", box.app, env={**AVAILABLE, GATE_SESSION: value}))


def test_d82_a_commands_own_assignment_never_turns_the_rule_on_or_off(box: Sandbox) -> None:
    allowed(bash(f"{GATE_SESSION}=1 uv run env X=1 ls", box.app))
    refused(bash(f"{GATE_SESSION}=0 uv run env X=1 ls", box.app, env=gate_env()), "uv-run", "D-82")
    refused(bash(f"env {GATE_SESSION}= uv run sh -c ls", box.app, env=gate_env()), "uv-run", "D-82")


@pytest.mark.parametrize("command", ["uv run python -c 'import os'", "uvx ruff check", "uv tool run sh -c ls"])
def test_d82_its_known_limit_passes(box: Sandbox, command: str) -> None:
    """D-82's stated known limit, not a goal: `uv run python -c`, `uvx`, and its long form
    `uv tool run` still start any program in a gate session (#1025). A change that closes it
    is a new D-n and updates this test and the docs that state the limit"""
    allowed(bash(command, box.app, env=gate_env()))


@pytest.mark.parametrize("command", ["uv run env X=1 ls", "uv run sh -c ls"])
def test_d82_the_rule_applies_only_in_a_repo_with_agents(box: Sandbox, command: str) -> None:
    for folder in (box.outside, box.bare, box.release):
        allowed(bash(command, folder, env=gate_env()))


def test_d82_the_refusal_reads_as_the_rule(box: Sandbox) -> None:
    result = bash("uv run --no-project env PATH=/x gh pr list", box.app, env=gate_env())
    lines = result.stderr.splitlines()
    assert lines[0] == "shipmill hook uv-run: uv run --no-project env PATH=/x gh pr list"
    assert lines[1].startswith(
        "Rule: in a headless session shipmill gate starts, uv run starts only python, pytest, ruff, mypy"
    )
    assert "never env, sh, another program, or a NAME=value word (D-82)" in lines[1]
    assert lines[2].startswith("Instead: run the program itself when the allowlist has it")


SCRIPTS = '[project]\nname = "demo"\n[project.scripts]\ndemo-cli = "demo:main"\nshipmill = "demo:other"\n'


def test_d82_the_checkouts_project_scripts_pass(tmp_path: Path) -> None:
    root = git_repo(tmp_path / "scripts", AGENTS)
    (root / "pyproject.toml").write_text(SCRIPTS, encoding="utf-8")
    (root / "src").mkdir()
    for command in ("uv run demo-cli check", "uv run shipmill gate --dry-run", "uv run --locked demo-cli"):
        allowed(bash(command, root, env=gate_env()))
        allowed(bash(command, root / "src", env=gate_env()))
    for command in ("uv run demo-watch", "uv run demo", "uv run src/demo-cli"):
        refused(bash(command, root, env=gate_env()), "uv-run", "D-82")


def test_d82_a_repo_widens_the_list_in_hooks_uv_run(tmp_path: Path) -> None:
    root = git_repo(tmp_path / "widened", AGENTS + '[hooks]\nuv_run = ["treaty", "demo-watch"]\n')
    for command in ("uv run treaty check", "uv run --no-project demo-watch", "uv run pytest"):
        allowed(bash(command, root, env=gate_env()))
    refused(bash("uv run cloudfall", root, env=gate_env()), "uv-run", "D-82")
    refused(bash("uv run env X=1 treaty", root, env=gate_env()), "uv-run", "D-82")


def test_d82_a_broken_pyproject_is_refused_naming_it_only_when_read(tmp_path: Path) -> None:
    root = git_repo(tmp_path / "broken-pyproject", AGENTS)
    (root / "pyproject.toml").write_text("[project\n", encoding="utf-8")
    allowed(bash("uv run pytest", root, env=gate_env()))
    result = bash("uv run demo-cli", root, env=gate_env())
    assert result.returncode == 2
    lines = result.stderr.splitlines()
    assert len(lines) == 3 and lines[0].startswith("shipmill hook uv-run: ")
    assert lines[2].startswith("Instead: fix pyproject.toml (pyproject.toml doesn't parse: ")
    assert lines[2].endswith("then run: uv run demo-cli")


@pytest.mark.parametrize(("config", "error"), [("uv_run = 'treaty'", "uv_run"), ("uv_run = ['']", "uv_run")])
def test_d82_a_malformed_uv_run_key_fails_the_config(tmp_path: Path, config: str, error: str) -> None:
    root = git_repo(tmp_path / "bad", f"{AGENTS}[hooks]\n{config}\n")
    result = bash("uv run pytest", root, env=gate_env())
    assert result.returncode == 2
    lines = result.stderr.splitlines()
    assert lines[0].startswith("shipmill hook config: ") and error in lines[1]
    allowed(bash("uv run pytest", root))  # a person's session judges no uv run, so reads no config


def test_d82_pyproject_is_read_once_and_only_when_needed(delivery: ModuleType, tmp_path: Path) -> None:
    root = git_repo(tmp_path / "counted", AGENTS)
    (root / "pyproject.toml").write_text(SCRIPTS, encoding="utf-8")

    def counted(command: str) -> Counted:
        tally = Counted()
        data = fixture("bash-read.json", root, command)
        delivery.main(["pre"], io.StringIO(json.dumps(data)), io.StringIO(), tally.runner, tally.read, env=gate_env())
        return tally

    assert counted("uv run pytest && uv run mypy") == Counted(0, 1)  # the config alone
    assert counted("uv run demo-cli && uv run shipmill && uv run demo-watch") == Counted(0, 2)
    assert counted("uv run PATH=/x gh && uv run ./x.sh") == Counted(0, 1)  # never a script name
    assert counted("uv run env X=1 ls") == Counted(0, 2)  # env could be one of the project's


PROOF = "skills/github-pr-triage/scripts/test_proof.py"
PROOF_CALLS = [
    f"uv run --no-project python {PROOF} fix --base origin/main --plan-file tmp/pr.md -- {{inner}}",
    f"uv run --no-project python3 -X utf8 {PROOF} refactor --base origin/main -- {{inner}}",
    f"python {PROOF} fix --base origin/main -- {{inner}}",
    f"python3 -I {PROOF} fix --base origin/main -- {{inner}}",
    f"uv run --no-project {PROOF} fix --base origin/main -- {{inner}}",
    f"./{PROOF} fix --base origin/main -- {{inner}}",
    f"git status && uv run -- python {PROOF} fix --base origin/main -- {{inner}}",
    # python's own option syntax: `--` before the script, a bundled -X/-W, a long value option
    f"uv run --no-project python -I -- {PROOF} fix --base origin/main -- {{inner}}",
    f"uv run --no-project python -IX dev {PROOF} fix --base origin/main -- {{inner}}",
    f"uv run --no-project python -Wignore {PROOF} fix --base origin/main -- {{inner}}",
    f"uv run --no-project python --check-hash-based-pycs default {PROOF} fix --base origin/main -- {{inner}}",
    # S-148-1: test_proof.py as its CLI command, which a session runs at the plugin's pin
    "uvx shipmill==0.309.0 script test-proof fix --base origin/main -- {inner}",
    "uvx shipmill@latest script test-proof fix --base origin/main -- {inner}",
    "uvx 'shipmill[x]==0.3' script test-proof fix --base origin/main -- {inner}",
    "uvx 'shipmill>=0.3' script test-proof fix --base origin/main -- {inner}",
    "uv tool run shipmill@0.3 script test-proof fix --base origin/main -- {inner}",
]
PROOF_REFUSED = ["uv run sh -c 'pytest {tests}'", "uv run env X=1 pytest {tests}", "env X=1 uv run sh -c ls"]
PROOF_ALLOWED = ["uv run pytest tests/test_a.py", "uv run pytest -q {tests}", "uv run --no-project python -m pytest"]


@pytest.mark.parametrize("call", PROOF_CALLS)
@pytest.mark.parametrize("inner", PROOF_REFUSED)
def test_s076_11_a_test_proof_call_whose_command_would_be_refused_is_refused(
    box: Sandbox, call: str, inner: str
) -> None:
    command = call.format(inner=inner)
    for root in (box.app, box.agents):
        instead = refused(bash(command, root, env=gate_env()), "uv-run", "D-82")
        assert "needs-decision" in instead and "uv_run" in instead
    allowed(bash(command, box.app))  # a person's session: unchanged
    allowed(bash(command, box.outside, env=gate_env()))  # no [agents]: unchanged


@pytest.mark.parametrize("call", PROOF_CALLS)
@pytest.mark.parametrize("inner", PROOF_ALLOWED)
def test_s076_11_a_test_proof_call_whose_command_would_pass_passes(box: Sandbox, call: str, inner: str) -> None:
    allowed(bash(call.format(inner=inner), box.app, env=gate_env()))


@pytest.mark.parametrize(
    "command",
    [
        f"uv run --no-project python {PROOF} fix --base origin/main",  # no --: test_proof.py runs nothing
        "uv run python -m test_proof -- uv run sh",  # no test_proof.py script
        f"uv run python -c 'print(1)' {PROOF} -- uv run sh",  # -c: the script word is an argument
        f"uv run pytest {PROOF} -- uv run sh",  # pytest, not test_proof.py, starts what follows
        f"uv run --no-project python {PROOF}.bak -- uv run sh",
        "echo shipmill script test-proof fix -- uv run sh",  # S-148-1: shipmill not the program, nothing runs
    ],
)
def test_s076_11_only_a_call_to_test_proof_py_has_its_command_judged(box: Sandbox, command: str) -> None:
    allowed(bash(command, box.app, env=gate_env()))


def test_s076_11_the_outer_uv_run_is_still_judged(box: Sandbox) -> None:
    command = f"uv run sh {PROOF} fix --base origin/main -- uv run pytest"
    refused(bash(command, box.app, env=gate_env()), "uv-run", "D-82")


# #1406: the command after `--` is judged as the headless allowlist would judge it as a call of
# its own: its program is one HEADLESS_TOOLS allows, named as the allowlist matches it
PROOF_OFF_ALLOWLIST = [
    "sh -c ls",
    "env X=1 uv run pytest",
    "X=1 uv run pytest",
    "npm test",
    "bash",
    "/bin/sh -c ls",
    "./sh -c ls",
    "/usr/bin/git status",
]
PROOF_ON_ALLOWLIST = ["git status", "uv sync --locked", "uvx ruff check src"]


@pytest.mark.parametrize("call", PROOF_CALLS)
@pytest.mark.parametrize("inner", PROOF_OFF_ALLOWLIST)
def test_s076_11_a_test_proof_command_off_the_headless_allowlist_is_refused(
    box: Sandbox, call: str, inner: str
) -> None:
    command = call.format(inner=inner)
    for root in (box.app, box.agents):
        instead = refused(bash(command, root, env=gate_env()), "uv-run", "D-82")
        assert "needs-decision" in instead and "uv_run" in instead
    allowed(bash(command, box.app))  # a person's session: unchanged
    allowed(bash(command, box.outside, env=gate_env()))  # no [agents]: unchanged


@pytest.mark.parametrize("call", PROOF_CALLS)
@pytest.mark.parametrize("inner", PROOF_ON_ALLOWLIST)
def test_s076_11_a_test_proof_command_on_the_headless_allowlist_passes(box: Sandbox, call: str, inner: str) -> None:
    allowed(bash(call.format(inner=inner), box.app, env=gate_env()))


def test_s076_11_the_hooks_programs_are_the_headless_allowlists(delivery: ModuleType) -> None:
    """The hook can't import shipmill, so this keeps its list equal to HEADLESS_TOOLS' Bash rules"""
    programs = re.findall(r"Bash\((\S+) \*\)", HEADLESS_TOOLS)
    assert programs and len(programs) == HEADLESS_TOOLS.count("Bash(")
    assert frozenset(programs) == delivery.HEADLESS_PROGRAMS


def test_d82_the_shipmill_gh_branch_still_reads_uv_and_uvx(box: Sandbox) -> None:
    """The app-writes rule's uvx/uv detection of shipmill gh is unchanged in a gate session"""
    for command in ("uvx shipmill==0.126.0 gh pr comment 7 --body hi", "uvx --from x shipmill gh issue close 8"):
        allowed(bash(command, box.app, env=gate_env()))
    squash = refused(
        bash("uvx shipmill==0.126.0 gh pr merge 7 --rebase", box.app, env=gate_env()), "rebase-merge", "D-96"
    )
    assert squash[-1] == "--squash"


# --- Spec 062: the Stop hook, a headless session's request to the maintainer on GitHub ---------

LOGIN = "octo-maint"  # the login the fixtures' final texts name
MAINTAINER = "SHIPMILL_MAINTAINER"
STOP_LINES = [
    f"shipmill hook request-on-github: your final message asks @{LOGIN} for something, and this session filed no"
    " issue and labelled nothing needs-decision",
    "Rule: a headless session's request to the maintainer is on GitHub before it ends (needs-decision.md, Gate"
    " sessions)",
    "Instead: post each request as a needs-decision question on its item, or file an issue for one with no item;"
    " if each is already on GitHub, end with a line naming it as owner/repo#N. You can end after this.",
]
TRANSCRIPTS = {
    "stop-refused.json": "stop-refused.jsonl",
    "stop-active.json": "stop-refused.jsonl",
    "stop-request.json": "stop-request.jsonl",
    "stop-no-address.json": "stop-no-address.jsonl",
}


def stop_env() -> dict[str, str]:
    """The hook's environment in a headless gate session: SHIPMILL_GATE=1 and the maintainer"""
    return {**AVAILABLE, GATE_SESSION: "1", MAINTAINER: LOGIN}


def stop_fixture(name: str, cwd: Path, **changes: object) -> dict[str, Any]:
    """A Stop fixture run in cwd, its transcript_path the fixture transcript it pairs with"""
    data = fixture(name, cwd)
    data["transcript_path"] = str(FIXTURES / TRANSCRIPTS[name])
    return {**data, **changes}


def stop_hook(data: object, temp: Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """delivery.py's main in process for `stop`, its refusal records kept in temp"""
    text = data if isinstance(data, str) else json.dumps(data)
    stderr = io.StringIO()
    code = DELIVERY.main(["stop"], io.StringIO(text), stderr, env=stop_env() if env is None else env, temp=temp)
    assert isinstance(code, int)
    return subprocess.CompletedProcess([str(SCRIPT), "stop"], code, "", stderr.getvalue())


def stop_refused(result: subprocess.CompletedProcess[str], login: str = LOGIN) -> None:
    assert (result.returncode, result.stdout) == (2, ""), result.stderr
    assert result.stderr == "".join(f"{line.replace(LOGIN, login)}\n" for line in STOP_LINES)


def unreadable(result: subprocess.CompletedProcess[str], what: str) -> None:
    """Exit 1, never 2, with one stderr line naming what couldn't be read"""
    assert (result.returncode, result.stdout) == (1, ""), result.stderr
    assert len(result.stderr.splitlines()) == 1 and result.stderr.endswith("\n"), result.stderr
    assert result.stderr.startswith("shipmill hook: ") and what in result.stderr, result.stderr


def assistant(text: str | None = None, use: tuple[str, str] | None = None, sidechain: bool = False) -> dict[str, Any]:
    """A transcript entry of the main session's assistant: a text block, or a Bash tool_use (id, command)"""
    block: dict[str, Any] = (
        {"type": "text", "text": text}
        if use is None
        else {"type": "tool_use", "id": use[0], "name": "Bash", "input": {"command": use[1], "description": "x"}}
    )
    message = {"id": f"msg_{use[0] if use else text}", "type": "message", "role": "assistant", "content": [block]}
    return {"isSidechain": sidechain, "type": "assistant", "message": message, "uuid": "u"}


def tool_result(use: str, error: bool) -> dict[str, Any]:
    content = [{"tool_use_id": use, "type": "tool_result", "content": "out", "is_error": error}]
    return {"isSidechain": False, "type": "user", "message": {"role": "user", "content": content}, "uuid": "u"}


def transcript(folder: Path, entries: Sequence[object], name: str = "transcript.jsonl") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text("".join(f"{json.dumps(entry)}\n" for entry in entries), encoding="utf-8")
    return path


def checked_stop(cwd: Path, path: Path, **changes: object) -> dict[str, Any]:
    return stop_fixture("stop-refused.json", cwd, transcript_path=str(path), **changes)


# --- S-062-1, S-062-13: the hooks file and the fixtures ---


def test_s062_1_hooks_json_declares_a_stop_hook_through_the_same_snippet() -> None:
    hooks = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))["hooks"]
    (entry,) = hooks["Stop"]
    assert "matcher" not in entry
    (declared,) = entry["hooks"]
    assert (declared["type"], declared["timeout"]) == ("command", 10)
    assert declared["command"] == hook_command("PreToolUse").replace(' "$d" pre;', ' "$d" stop;')
    assert declared["command"].count('exec "$p" "$d" stop;') == 1


def test_s062_1_the_stop_hook_refuses_through_the_shell(box: Sandbox, tmp_path: Path) -> None:
    if shutil.which("uv") is None:
        pytest.fail("uv runs the hooks")
    env = {**os.environ, GATE_SESSION: "1", MAINTAINER: LOGIN, "TMPDIR": str(tmp_path)}
    stop_refused(through_shell("Stop", stop_fixture("stop-refused.json", box.agents), env))
    assert (tmp_path / "shipmill-stop-00000000-0000-4000-8000-000000000062").is_file()
    assert through_shell("Stop", stop_fixture("stop-refused.json", box.agents), env).returncode == 0


def test_s062_1_a_stop_hook_that_cant_start_exits_1(box: Sandbox, tmp_path: Path) -> None:
    data = stop_fixture("stop-refused.json", box.agents)
    empty = tmp_path / "empty"
    empty.mkdir()
    result = through_shell("Stop", data, {**clean_env(empty), GATE_SESSION: "1", MAINTAINER: LOGIN})
    cant_start(result)
    assert "(uv is not on PATH)" in result.stderr
    fake = tmp_path / "fake"
    fake.mkdir()
    (fake / "uv").write_text("#!/bin/sh\nexit 2\n", encoding="utf-8")
    (fake / "uv").chmod(0o755)
    result = through_shell("Stop", data, clean_env(fake))
    cant_start(result)
    assert "(uv can find or install no Python 3.11 or newer)" in result.stderr
    result = through_shell("Stop", data, clean_env(only_uv(tmp_path / "bin")), tmp_path / "no-plugin")
    cant_start(result)
    assert f"(no file {tmp_path / 'no-plugin' / 'hooks' / 'delivery.py'})" in result.stderr


def test_s062_13_fixtures_hold_the_four_stops_in_claude_codes_shape() -> None:
    for name, jsonl in TRANSCRIPTS.items():
        data = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
        assert set(data) == {"session_id", "transcript_path", "cwd", "permission_mode", "hook_event_name"} | {
            "stop_hook_active"
        }
        assert data["hook_event_name"] == "Stop" and data["stop_hook_active"] is (name == "stop-active.json")
        lines = (FIXTURES / jsonl).read_text(encoding="utf-8").splitlines()
        entries = [json.loads(line) for line in lines]
        assert entries[-1]["type"] == "assistant" and entries[-1]["message"]["stop_reason"] == "end_turn"
        for entry in entries:
            if entry["type"] in ("user", "assistant"):
                assert {"parentUuid", "isSidechain", "sessionId", "uuid", "timestamp", "message"} <= set(entry)


def test_s062_13_each_fixture_answers_as_its_case(box: Sandbox, tmp_path: Path) -> None:
    for name in ("stop-request.json", "stop-active.json", "stop-no-address.json"):
        allowed(stop_hook(stop_fixture(name, box.agents), tmp_path))
    stop_refused(stop_hook(stop_fixture("stop-refused.json", box.agents), tmp_path))


def test_s062_13_the_script_as_a_process_answers_as_main(box: Sandbox, tmp_path: Path) -> None:
    for name in TRANSCRIPTS:
        data = stop_fixture(name, box.app)
        env = {**os.environ, **stop_env(), "TMPDIR": str(tmp_path / name / "process")}
        (tmp_path / name / "process").mkdir(parents=True)
        (tmp_path / name / "main").mkdir()
        command = [sys.executable, str(SCRIPT), "stop"]
        result = subprocess.run(command, input=json.dumps(data), env=env, capture_output=True, text=True, check=False)
        assert answer(result) == answer(stop_hook(data, tmp_path / name / "main"))


# --- S-062-2, S-062-3: where a stop is checked ---


def test_s062_2_an_unchecked_stop_exits_0_and_reads_no_transcript(box: Sandbox, tmp_path: Path) -> None:
    """The transcript path doesn't exist: a read would exit 1"""
    data = stop_fixture("stop-refused.json", box.agents, transcript_path=str(tmp_path / "none.jsonl"))
    for value in ("", "0", "true"):
        allowed(stop_hook(data, tmp_path, {**stop_env(), GATE_SESSION: value}))
    allowed(stop_hook(data, tmp_path, {k: v for k, v in stop_env().items() if k != GATE_SESSION}))
    for folder in (box.outside, box.bare, box.release, box.release / ".github"):
        allowed(stop_hook({**data, "cwd": str(folder)}, tmp_path))
    unreadable(stop_hook(data, tmp_path), "the transcript can't be read")  # where it is checked, it reads


def test_s062_2_only_a_stop_input_is_checked(box: Sandbox, tmp_path: Path) -> None:
    data = stop_fixture("stop-refused.json", box.agents, hook_event_name="SubagentStop")
    allowed(stop_hook(data, tmp_path))
    unreadable(stop_hook("not json", tmp_path), "stdin is not JSON")
    unreadable(stop_hook("[]", tmp_path), "stdin is not a JSON object")
    unreadable(stop_hook("{}", tmp_path), "hook_event_name")


def test_s062_3_stop_hook_active_exits_0_whatever_the_text(box: Sandbox, tmp_path: Path) -> None:
    allowed(stop_hook(stop_fixture("stop-active.json", box.agents), tmp_path))
    data = stop_fixture(
        "stop-active.json",
        box.agents,
        transcript_path=str(tmp_path / "none.jsonl"),
        last_assistant_message=f"@{LOGIN} For you: rotate the key",
        session_id="../x",
    )
    allowed(stop_hook(data, tmp_path))
    assert list(tmp_path.iterdir()) == []


# --- S-062-4, S-062-5, S-062-9: the final text addresses the maintainer ---


@pytest.mark.parametrize(
    "text",
    [
        f"Please rotate the key, @{LOGIN}.",
        f"Asked `@{LOGIN}` nothing yet",
        f"@{LOGIN.upper()} the log may hold a password",
        f"(cc @{LOGIN.title()})",
        f"@{LOGIN}",
    ],
)
def test_s062_4_naming_the_login_is_refused(box: Sandbox, tmp_path: Path, text: str) -> None:
    data = stop_fixture("stop-no-address.json", box.agents, last_assistant_message=text)
    stop_refused(stop_hook(data, tmp_path))


@pytest.mark.parametrize("text", [f"Thanks @{LOGIN}x", f"see @{LOGIN}-bot", f"{LOGIN} merged it", "@octo"])
def test_s062_4_another_login_doesnt_address_the_maintainer(box: Sandbox, tmp_path: Path, text: str) -> None:
    data = stop_fixture("stop-no-address.json", box.agents, last_assistant_message=text)
    allowed(stop_hook(data, tmp_path))


def test_s062_4_the_refusal_names_the_login_from_the_environment(box: Sandbox, tmp_path: Path) -> None:
    data = stop_fixture("stop-no-address.json", box.agents, last_assistant_message="ask @Someone-Else now")
    stop_refused(stop_hook(data, tmp_path, {**stop_env(), MAINTAINER: "someone-else"}), "someone-else")


PHRASES = list(DELIVERY.ADDRESSES)
MARKUP = ["", "   ", "## ", "> ", "- ", "* ", "**", "_", "1. ", "12. ", "- **", "> 2. *"]


def test_s062_5_addresses_lists_the_specs_phrases() -> None:
    assert PHRASES == [
        "For you",
        "For the maintainer",
        "For @",
        "Decision needed",
        "Needs your decision",
        "Action needed",
        "Your turn",
    ]


@pytest.mark.parametrize("markup", MARKUP)
@pytest.mark.parametrize("phrase", PHRASES)
def test_s062_5_a_line_starting_with_a_phrase_is_refused(
    box: Sandbox, tmp_path: Path, phrase: str, markup: str
) -> None:
    text = f"Landed owner/project#42.\n\n{markup}{phrase.upper() if markup == '_' else phrase} rotate the key"
    data = stop_fixture("stop-no-address.json", box.agents, last_assistant_message=text)
    stop_refused(stop_hook(data, tmp_path))


@pytest.mark.parametrize(
    "text",
    [
        "Landed owner/project#42; nothing is left for anyone.",
        "This is for you to read later, maybe.",  # a phrase inside a line, not starting it
        "Waiting on CI. Your turn comes later in the line",
        "",
        "For your information, the run is green.",  # a phrase is whole words, not a word's start
        "Your turnaround was quick.",
        "Mail went to dev@octo-maint.io",  # an address names no login
    ],
)
def test_s062_5_a_text_that_addresses_no_one_exits_0(box: Sandbox, tmp_path: Path, text: str) -> None:
    data = stop_fixture("stop-no-address.json", box.agents, last_assistant_message=text)
    allowed(stop_hook(data, tmp_path))


def test_s062_9_last_assistant_message_is_the_final_text(box: Sandbox, tmp_path: Path) -> None:
    """The input's string wins over the transcript both ways"""
    data = stop_fixture("stop-no-address.json", box.agents, last_assistant_message=f"For you: @{LOGIN}")
    stop_refused(stop_hook(data, tmp_path))
    data = stop_fixture("stop-refused.json", box.agents, last_assistant_message="Landed it.")
    allowed(stop_hook(data, tmp_path))


@pytest.mark.parametrize("value", [None, 7, ["For you"], {"text": "x"}])
def test_s062_9_otherwise_the_transcripts_last_assistant_entry(box: Sandbox, tmp_path: Path, value: object) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    stop_refused(stop_hook(stop_fixture("stop-refused.json", box.agents, last_assistant_message=value), tmp_path / "a"))
    allowed(stop_hook(stop_fixture("stop-no-address.json", box.agents, last_assistant_message=value), tmp_path / "b"))


def test_s062_9_only_the_last_assistant_message_counts(box: Sandbox, tmp_path: Path) -> None:
    """An earlier message's address, and a subagent's (sidechain) entry, aren't the final text"""
    path = transcript(
        tmp_path / "t",
        [assistant(f"For you: @{LOGIN}"), assistant("Landed it."), assistant("For you", sidechain=True)],
    )
    allowed(stop_hook(checked_stop(box.agents, path), tmp_path))


# --- S-062-6: the session put a request on GitHub ---

PREFIXES = ["", "uvx shipmill==0.128.4 ", "shipmill ", "uvx --from git+https://github.com/x/shipmill shipmill "]
REQUESTS = [
    "gh issue create --title 'Rotate the key' --body-file tmp/b.md",
    "gh issue new --title 'Rotate the key' --body-file tmp/b.md",  # gh's alias of issue create
    "gh issue edit 41 --add-label needs-decision",
    "gh pr edit 42 --add-label bug,needs-decision",
    "gh issue edit 41 --add-label=needs-decision",
    "gh -R owner/project issue edit 41 --add-label needs-decision",
]


def requesting(folder: Path, command: str, error: bool) -> Path:
    return transcript(
        folder,
        [assistant(use=("toolu_1", command)), tool_result("toolu_1", error), assistant(f"For you: @{LOGIN}")],
    )


@pytest.mark.parametrize("prefix", PREFIXES)
@pytest.mark.parametrize("write", REQUESTS)
def test_s062_6_a_successful_request_lets_the_session_end(
    box: Sandbox, tmp_path: Path, prefix: str, write: str
) -> None:
    allowed(stop_hook(checked_stop(box.agents, requesting(tmp_path / "ok", f"{prefix}{write}", False)), tmp_path))


@pytest.mark.parametrize("prefix", PREFIXES)
@pytest.mark.parametrize("write", REQUESTS)
def test_s062_6_a_failed_request_is_no_request(box: Sandbox, tmp_path: Path, prefix: str, write: str) -> None:
    stop_refused(stop_hook(checked_stop(box.agents, requesting(tmp_path / "t", f"{prefix}{write}", True)), tmp_path))


@pytest.mark.parametrize(
    "command",
    [
        "gh issue comment 41 --body-file tmp/q.md",
        "uvx shipmill==0.128.4 gh issue comment 41 --body 'needs-decision'",
        "gh issue edit 41 --add-label bug",
        "gh issue edit 41 --remove-label needs-decision",
        "gh issue view 41",
        "gh label create needs-decision",
        "echo gh issue create",
    ],
)
def test_s062_6_another_command_is_no_request(box: Sandbox, tmp_path: Path, command: str) -> None:
    stop_refused(stop_hook(checked_stop(box.agents, requesting(tmp_path / "t", command, False)), tmp_path))


def test_s062_6_a_request_with_no_result_or_a_subagents_is_no_request(box: Sandbox, tmp_path: Path) -> None:
    create = ("toolu_1", "gh issue create --title x --body y")
    no_result = transcript(tmp_path / "a", [assistant(use=create), assistant("For you")])
    stop_refused(stop_hook(checked_stop(box.agents, no_result), tmp_path / "a"))
    sidechain = transcript(
        tmp_path / "b", [assistant(use=create, sidechain=True), tool_result("toolu_1", False), assistant("For you")]
    )
    stop_refused(stop_hook(checked_stop(box.agents, sidechain), tmp_path / "b"))


def test_s062_6_a_request_in_a_compound_command_counts(box: Sandbox, tmp_path: Path) -> None:
    path = requesting(
        tmp_path / "t", "cd sub && gh issue view 41 && gh issue edit 41 --add-label needs-decision", False
    )
    allowed(stop_hook(checked_stop(box.agents, path), tmp_path))


# --- S-062-7: at most one refusal per session ---


def test_s062_7_a_session_is_refused_once(box: Sandbox, tmp_path: Path) -> None:
    data = stop_fixture("stop-refused.json", box.agents)
    stop_refused(stop_hook(data, tmp_path))
    assert [p.name for p in tmp_path.iterdir()] == ["shipmill-stop-00000000-0000-4000-8000-000000000062"]
    assert (tmp_path / "shipmill-stop-00000000-0000-4000-8000-000000000062").read_bytes() == b""
    allowed(stop_hook(data, tmp_path))  # stop_hook_active false, the same session_id
    stop_refused(stop_hook({**data, "session_id": "another-session"}, tmp_path))


def test_s062_7_a_record_that_cant_be_created_lets_the_session_end(box: Sandbox, tmp_path: Path) -> None:
    allowed(stop_hook(stop_fixture("stop-refused.json", box.agents), tmp_path / "no-such-folder"))


# --- S-062-8: what the hook can't read lets the session end ---


def test_s062_8_a_missing_transcript_exits_1(box: Sandbox, tmp_path: Path) -> None:
    unreadable(stop_hook(checked_stop(box.agents, tmp_path / "none.jsonl"), tmp_path), "the transcript can't be read")
    data = checked_stop(box.agents, tmp_path / "none.jsonl", last_assistant_message="For you")
    unreadable(stop_hook(data, tmp_path), "the transcript can't be read")
    no_path = stop_fixture("stop-refused.json", box.agents, transcript_path=None)
    unreadable(stop_hook(no_path, tmp_path), "transcript_path")


def test_s062_8_a_line_that_isnt_json_exits_1(box: Sandbox, tmp_path: Path) -> None:
    path = transcript(tmp_path / "t", [assistant("For you")])
    path.write_text(path.read_text(encoding="utf-8") + "{not json\n", encoding="utf-8")
    unreadable(stop_hook(checked_stop(box.agents, path), tmp_path), "line 2 is not JSON")
    path.write_text('"a string"\n', encoding="utf-8")
    unreadable(stop_hook(checked_stop(box.agents, path), tmp_path), "line 1 is not a JSON object")


def test_s062_8_no_assistant_text_exits_1(box: Sandbox, tmp_path: Path) -> None:
    only_user = transcript(tmp_path / "a", [tool_result("toolu_1", False)])
    unreadable(stop_hook(checked_stop(box.agents, only_user), tmp_path), "no assistant entry")
    ends_in_a_tool = transcript(tmp_path / "b", [assistant("For you"), assistant(use=("toolu_1", "ls"))])
    unreadable(stop_hook(checked_stop(box.agents, ends_in_a_tool), tmp_path), "holds no text")


def test_s062_8_no_maintainer_exits_1(box: Sandbox, tmp_path: Path) -> None:
    data = stop_fixture("stop-refused.json", box.agents)
    for env in ({GATE_SESSION: "1"}, {GATE_SESSION: "1", MAINTAINER: ""}, {GATE_SESSION: "1", MAINTAINER: "a b"}):
        unreadable(stop_hook(data, tmp_path, env), MAINTAINER)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("session", ["../../etc/x", "a/b", "", "a.b", 7, None])
def test_s062_8_a_session_id_outside_the_pattern_exits_1(box: Sandbox, tmp_path: Path, session: object) -> None:
    unreadable(stop_hook(stop_fixture("stop-refused.json", box.agents, session_id=session), tmp_path), "session_id")
    assert list(tmp_path.iterdir()) == []


def test_s062_8_a_broken_config_exits_1(tmp_path: Path) -> None:
    root = git_repo(tmp_path / "broken", "[agents\n")
    unreadable(stop_hook(stop_fixture("stop-refused.json", root), tmp_path), "the config doesn't parse")


def test_s062_the_pre_and_post_hooks_still_read_their_own_events(box: Sandbox) -> None:
    """Adding stop leaves the other modes' usage and event checks as they were"""
    result = hook(stop_fixture("stop-refused.json", box.agents), "pre")
    assert result.returncode == 1 and "tool_name" in result.stderr
    assert hook("{}", "nope").stderr.startswith("usage: delivery.py pre|post|stop")


# --- #2345, D-155: a subagent never writes with git in the gate session's own checkout -------

AGENT_ID = "a1f2784d50afe931a"
GATE_RULE = ("gate-checkout", "D-155")


@dataclass(frozen=True)
class GateCheckout:
    gate: Path  # the gate session's own checkout, its CLAUDE_PROJECT_DIR
    worktree: Path  # a subagent's own linked worktree, as Claude Code's isolation makes one


@pytest.fixture(scope="module")
def checkout(tmp_path_factory: pytest.TempPathFactory) -> GateCheckout:
    gate = git_repo(tmp_path_factory.mktemp("gate") / "gate", AGENTS)
    _git("add", "-A", cwd=gate)  # the config is committed, so the subagent's worktree holds it too
    _git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "init", cwd=gate)
    worktree = gate / ".claude" / "worktrees" / f"agent-{AGENT_ID}"
    _git("worktree", "add", "-q", "-b", "fix/x", str(worktree), cwd=gate)
    return GateCheckout(gate, worktree)


def subagent(command: str, cwd: Path, agent: object = AGENT_ID) -> dict[str, Any]:
    """A Bash input as Claude Code sends it for a subagent's call: with its agent_id"""
    data = fixture("bash-read.json", cwd, command)
    return {**data, "agent_id": agent, "agent_type": "general-purpose"}


def project_env(project: Path, gate: bool = True) -> dict[str, str]:
    """The hook's environment in a session whose project dir is project; a gate's with gate"""
    return {**(gate_env() if gate else AVAILABLE), "CLAUDE_PROJECT_DIR": str(project)}


GATE_WRITES = [
    "git commit -m x",
    "git -C {gate} commit -m x",
    "git -c user.name=x -C {gate} switch -c fix/2345",
    "git -C {gate} -c user.name=x switch --detach HEAD",
    "git checkout -b fix/2345",
    "git checkout -B fix/2345 origin/main",
    "git -C {gate} checkout main",
    "git -C {gate} cherry-pick abc123",
    "git -C {gate} push -u origin fix/2345",
    "git -C {gate} reset --hard origin/main",
    "git -C {gate} rebase origin/main",
    "git -C {gate}/src commit -m x",
    "git --work-tree={gate} commit -m x",
    "cd {gate} && git commit -m x",
    "git status && git -C {gate} switch -c fix/2345",
]


@pytest.mark.parametrize("command", GATE_WRITES)
def test_2345_a_subagents_git_write_in_the_gate_checkout_is_refused(checkout: GateCheckout, command: str) -> None:
    """The issue's case: a subagent, whatever its cwd, writes in the gate's own checkout"""
    text = command.format(gate=checkout.gate)
    # a command naming the gate's checkout writes there from anywhere; a bare one only from there
    for cwd in (checkout.gate, checkout.worktree) if "{gate}" in command else (checkout.gate,):
        instead = " ".join(refused(hook(subagent(text, cwd), env=project_env(checkout.gate)), *GATE_RULE))
        assert "fresh agent" in instead and "worktree" in instead


# The gate session's own writes in its checkout that #3955's rule leaves alone: none switches to
# a branch or commits
GATE_SESSION_PASSES = [
    "git -C {gate} -c user.name=x switch --detach HEAD",
    "git -C {gate} cherry-pick abc123",
    "git -C {gate} push -u origin fix/2345",
    "git -C {gate} reset --hard origin/main",
    "git -C {gate} rebase origin/main",
]


@pytest.mark.parametrize("command", GATE_SESSION_PASSES)
def test_2345_the_gate_session_itself_passes(checkout: GateCheckout, command: str) -> None:
    """No agent_id: the gate session's own call, which D-155 leaves alone (#3955 narrows it to
    these)"""
    data = fixture("bash-read.json", checkout.gate, command.format(gate=checkout.gate))
    assert "agent_id" not in data
    allowed(hook(data, env=project_env(checkout.gate)))


@pytest.mark.parametrize(
    "command",
    [
        "git commit -m x",
        "git -C {worktree} commit -m x",
        "git switch -c fix/2345",
        "git checkout -b fix/2345",
        "git cherry-pick abc123",
        "git reset --hard origin/main",
        "git rebase origin/main",
        "git push -u origin fix/2345",
    ],
)
def test_2345_a_subagents_write_in_its_own_worktree_passes(checkout: GateCheckout, command: str) -> None:
    text = command.format(worktree=checkout.worktree)
    allowed(hook(subagent(text, checkout.worktree), env=project_env(checkout.gate)))


@pytest.mark.parametrize(
    "command",
    [
        "git -C {gate} status",
        "git -C {gate} log --oneline -5",
        "git -C {gate} diff",
        "git -C {gate} rev-parse HEAD",
        "git -C {gate} branch --show-current",
        "git -C {gate} fetch origin",
        "git -C {gate} worktree list",
    ],
)
def test_2345_a_subagents_git_read_in_the_gate_checkout_passes(checkout: GateCheckout, command: str) -> None:
    text = command.format(gate=checkout.gate)
    for cwd in (checkout.gate, checkout.worktree):
        allowed(hook(subagent(text, cwd), env=project_env(checkout.gate)))


def test_2345_the_checkouts_are_compared_as_resolved_paths(checkout: GateCheckout, tmp_path: Path) -> None:
    """macOS's /var is /private/var: a project dir given through a symlink is the same checkout"""
    link = tmp_path / "link"
    link.symlink_to(checkout.gate)
    refused(hook(subagent(f"git -C {checkout.gate} commit -m x", checkout.worktree), env=project_env(link)), *GATE_RULE)
    refused(hook(subagent(f"git -C {link} commit -m x", checkout.worktree), env=project_env(checkout.gate)), *GATE_RULE)


def test_2345_only_a_session_shipmill_gate_started_is_judged(checkout: GateCheckout) -> None:
    """A session a person started (no SHIPMILL_GATE), or one whose environment names no project
    dir, is unchanged"""
    data = subagent(f"git -C {checkout.gate} commit -m x", checkout.worktree)
    allowed(hook(data, env=project_env(checkout.gate, gate=False)))
    allowed(hook(data, env=gate_env()))


def test_2345_the_rule_applies_only_in_a_repo_with_agents(tmp_path: Path) -> None:
    for config in (None, RELEASE_ONLY):
        root = git_repo(tmp_path / f"repo-{config is None}", config)
        allowed(hook(subagent("git commit -m x", root), env=project_env(root)))


def test_2345_the_refusal_reads_as_the_rule(checkout: GateCheckout) -> None:
    command = f"git -C {checkout.gate} switch -c fix/2345"
    result = hook(subagent(command, checkout.worktree), env=project_env(checkout.gate))
    lines = result.stderr.splitlines()
    assert lines[0] == f"shipmill hook gate-checkout: {command}"
    assert lines[1].startswith("Rule: a subagent writes with git only in its own worktree")
    assert lines[1].endswith("(D-155)")
    assert str(checkout.gate) in lines[2]


@pytest.mark.parametrize("agent", [7, "", ["a"]])
def test_2345_an_agent_id_that_isnt_a_non_empty_string_exits_1(checkout: GateCheckout, agent: object) -> None:
    result = hook(subagent("git status", checkout.gate, agent), env=project_env(checkout.gate))
    assert result.returncode == 1 and "agent_id" in result.stderr


# --- #3955, D-264: the gate session itself never branches or commits in its own checkout ------

OWN_RULE = ("gate-checkout", "D-264")


def session(command: str, cwd: Path) -> dict[str, Any]:
    """A Bash input as Claude Code sends it for the session's own call: no agent_id"""
    data = fixture("bash-read.json", cwd, command)
    assert "agent_id" not in data
    return data


@pytest.mark.parametrize(
    "command",
    [
        "git switch -c docs/3666-paused-tick-renews origin/main",  # the issue's case
        "git -C {gate} switch -c fix/3955",
        "git switch -C fix/3955 origin/main",
        "git switch main",
        "git switch -",
        "git switch -cd fix/3955",  # -c takes d as its branch name
        "git checkout -b fix/3955",
        "git checkout -B fix/3955 origin/main",
        "git checkout -qb fix/3955",
        "git checkout --orphan fix/3955",
        "git checkout --track origin/fix/3955",
        "git checkout main",
        "git checkout -",
        "git checkout main --",  # a -- with no paths after it still switches to main
        "git commit -m x",
        "git -C {gate} commit -m x",
        "git -C {gate}/src commit -m x",
        "git --work-tree={gate} commit -m x",
        "cd {gate} && git commit -m x",
        "git status && git switch -c fix/3955",
    ],
)
def test_3955_the_sessions_own_branch_or_commit_in_the_gate_checkout_is_refused(
    checkout: GateCheckout, command: str
) -> None:
    text = command.format(gate=checkout.gate)
    instead = " ".join(refused(hook(session(text, checkout.gate), env=project_env(checkout.gate)), *OWN_RULE))
    assert "git worktree add tmp/" in instead and "origin/main" in instead


@pytest.mark.parametrize(
    "command",
    [
        "git switch --detach origin/main",
        "git -C {gate} switch -d origin/main",
        "git switch -qd HEAD",
        "git checkout --detach origin/main",
        "git checkout --detach",
        "git checkout origin/main",
        "git checkout origin/main~2",
        "git checkout abc1234",
        "git checkout HEAD~1",
        "git checkout refs/tags/v1.0",
        "git checkout",
        "git checkout -- README.md",
        "git checkout main -- README.md",
        "git checkout main README.md",
        "git switch --help",
        "git status",
        "git log --oneline -3",
        "git worktree add tmp/wt-3955 origin/main",
        "git -C {worktree} commit -m x",
        "git -C {worktree} switch -c fix/y",
    ],
)
def test_3955_the_sessions_detach_read_or_other_worktree_passes(checkout: GateCheckout, command: str) -> None:
    text = command.format(gate=checkout.gate, worktree=checkout.worktree)
    allowed(hook(session(text, checkout.gate), env=project_env(checkout.gate)))


def test_3955_the_sessions_commit_in_its_own_worktree_passes(checkout: GateCheckout) -> None:
    allowed(hook(session("git commit -m x", checkout.worktree), env=project_env(checkout.gate)))


def test_3955_only_a_session_shipmill_gate_started_is_judged(checkout: GateCheckout) -> None:
    """A session a person started (no SHIPMILL_GATE), or one whose environment names no project
    dir, is unchanged"""
    data = session("git switch -c fix/3955", checkout.gate)
    allowed(hook(data, env=project_env(checkout.gate, gate=False)))
    allowed(hook(data, env=gate_env()))


def test_3955_the_subagents_refusal_stays_d155s(checkout: GateCheckout) -> None:
    """A subagent's write in the gate checkout still names the fresh agent, under D-155's words"""
    command = "git switch -c fix/3955"
    lines = hook(subagent(command, checkout.gate), env=project_env(checkout.gate)).stderr.splitlines()
    assert lines[1].startswith("Rule: a subagent writes with git only in its own worktree")
    assert "fresh agent" in lines[2]


def test_3955_the_refusal_reads_as_the_rule(checkout: GateCheckout) -> None:
    command = f"git -C {checkout.gate} switch -c fix/3955"
    lines = hook(session(command, checkout.worktree), env=project_env(checkout.gate)).stderr.splitlines()
    assert lines[0] == f"shipmill hook gate-checkout: {command}"
    assert lines[1].startswith("Rule: a gate session never puts its own checkout on a branch")
    assert lines[1].endswith("(D-264)")
    assert str(checkout.gate) in lines[2]
