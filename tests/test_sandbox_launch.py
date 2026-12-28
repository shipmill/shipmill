"""A sandboxed headless launch (spec 087, #1531): `shipmill gate --sandbox` passes one inline
`--settings` JSON holding the session's env, its sandbox, and its permissions"""

import ast
import functools
import importlib
import json
import plistlib
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

import shipmill
from shipmill.commands.gate import STATE_FILES
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.session_launch import SANDBOX_REFUSED
from shipmill.domain.items.origin import GATE_ENV as GATE_SESSION
from shipmill.domain.items.origin import SESSION_ENV
from shipmill.host.claude_session import ClaudeCli
from shipmill.host.git import Git, state_dir
from shipmill.host.launchd import build
from shipmill.host.sandbox import (
    DENIED,
    GH_CONFIG,
    TOKEN_CACHES,
    WIDENING_FIX,
    WIDENS,
    Unconfined,
    Where,
    launch,
    project_folder,
)
from shipmill.host.session_sandbox import Sandboxer, sandbox_for, trusted_sandbox
from shipmill.policy.roles import GATE_MAINTAINER as MAINTAINER
from shipmill.policy.sandbox import Domain, GrantKind, SandboxConfig
from shipmill.store.launchd_jobs import cli_fix, read_job

from . import source_tree
from .connecting import printed_job
from .gate_wiring import asked
from .test_app import APP_ID, REPO
from .test_gate_headless import (
    LOGIN,
    NAME,
    SESSION,
    Spawned,
)
from .test_launchd import nothing, tools

KEY = f"app-{APP_ID}.pem"
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "init.defaultBranch=main"]


@pytest.fixture
def home(tmp_path: Path) -> Path:
    folder = tmp_path / "home"
    folder.mkdir()
    return folder


@pytest.fixture
def checkout(tmp_path: Path) -> Git:
    """A clone of a local origin named as the gate's repo, with one commit on main"""
    seed = tmp_path / "seed"
    subprocess.run([*GIT, "init", "-q", str(seed)], check=True)
    (seed / "README.md").write_text("demo\n", encoding="utf-8")
    subprocess.run([*GIT, "-C", str(seed), "add", "README.md"], check=True)
    subprocess.run([*GIT, "-C", str(seed), "commit", "-q", "-m", "first"], check=True)
    origin = tmp_path / REPO  # its URL ends in owner/name, as check_checkout reads it
    subprocess.run([*GIT, "clone", "-q", "--bare", str(seed), str(origin)], check=True)
    root = tmp_path / "demo"
    subprocess.run([*GIT, "clone", "-q", str(origin), str(root)], check=True)
    git = Git(root)
    git.run("remote", "set-url", "origin", str(origin))
    return git


def declared(config: SandboxConfig) -> Callable[[Git], SandboxConfig]:
    return lambda git: config


NONE_DECLARED = SandboxConfig()


def sandboxer(git: Git, home: Path, config: SandboxConfig = NONE_DECLARED) -> Sandboxer:
    """The host confines, whatever it is: no test runs the real Linux probe (S-087-17)"""
    return sandbox_for(git, REPO, home, STATE_FILES, declared(config), lambda: None)


def started_settings(spawned: Spawned) -> tuple[list[str], dict[str, object]]:
    """The one headless command spawned, and its one --settings JSON"""
    [(cmd, _, _)] = spawned.commands
    assert cmd.count("--settings") == 1
    settings: dict[str, object] = json.loads(cmd[cmd.index("--settings") + 1])
    return cmd, settings


def filesystem(settings: dict[str, object]) -> dict[str, list[str]]:
    sandbox = settings["sandbox"]
    assert isinstance(sandbox, dict)
    found: dict[str, list[str]] = sandbox["filesystem"]
    return found


# S-087-2


def test_s087_2_with_an_app_the_env_is_the_sessions_and_holds_no_more_than_the_two_folders(
    checkout: Git, home: Path, tmp_path: Path
) -> None:
    spawned = Spawned()
    claude = ClaudeCli([], run=spawned.runner, spawn=spawned)
    session_env = {"PATH": "/helpers:/usr/bin", "SHIPMILL_APP_KEY": str(home / ".config" / "shipmill" / KEY)}
    sandbox = sandboxer(checkout, home)
    built = sandbox(session_env)
    started = claude.start(
        checkout.root, NAME, "x", SESSION, tmp_path / "s.log", session_env, maintainer=LOGIN, sandbox=built
    )
    assert started == 4242
    _, settings = started_settings(spawned)
    assert settings["env"] == {
        **session_env,
        "UV_CACHE_DIR": str(home / ".cache" / "shipmill" / "romamo-demo" / "uv"),
        "GH_CONFIG_DIR": str(state_dir(checkout).resolve() / "gh-config"),
        GATE_SESSION: "1",
        MAINTAINER: LOGIN,
        SESSION_ENV: str(SESSION),  # S-119-3
    }


# S-087-3


def test_s087_3_the_list_is_the_specs() -> None:
    assert DENIED == (
        ".ssh",
        ".gnupg",
        ".netrc",
        ".git-credentials",
        ".pypirc",
        ".npmrc",
        ".docker/config.json",
        ".kube",
        ".aws",
        ".azure",
        ".config/gcloud",
        ".password-store",
        "Library/Keychains",
        ".config/gh/hosts.yml",
        ".claude.json",
        ".claude/.credentials.json",
        ".claude/history.jsonl",
    )


# S-087-4


def test_s087_4_the_app_key_and_the_sessions_project_stay_readable_and_the_rest_is_denied(
    checkout: Git, home: Path
) -> None:
    config = home / ".config" / "shipmill"
    config.mkdir(parents=True)
    for name in (KEY, "app-99.pem", "claude-token"):
        (config / name).write_text("x", encoding="utf-8")
    projects = home / ".claude" / "projects"
    own = project_folder(checkout.root.resolve())
    for name in (own, "-Users-amy-other"):
        (projects / name).mkdir(parents=True)
    (home / ".claude" / "plugins").mkdir()
    built = sandboxer(checkout, home)({"SHIPMILL_APP_KEY": str(config / KEY)})
    denied = filesystem(dict(built.settings))["denyRead"]
    assert str(config / "app-99.pem") in denied and str(config / "claude-token") in denied
    assert str(config / KEY) not in denied
    assert str(projects / "-Users-amy-other") in denied
    assert str(projects / own) not in denied
    assert not any(p.startswith(str(home / ".claude" / "plugins")) for p in denied)
    assert str(home / ".claude") not in denied


def test_s087_4_without_an_app_every_entry_of_the_config_folder_is_denied(checkout: Git, home: Path) -> None:
    config = home / ".config" / "shipmill"
    config.mkdir(parents=True)
    (config / KEY).write_text("x", encoding="utf-8")
    denied = filesystem(dict(sandboxer(checkout, home)(None).settings))["denyRead"]
    assert str(config / KEY) in denied


def test_s087_4_an_entry_created_after_one_launch_is_denied_at_the_next(checkout: Git, home: Path) -> None:
    sandbox = sandboxer(checkout, home)
    config = home / ".config" / "shipmill"
    projects = home / ".claude" / "projects"
    first = filesystem(dict(sandbox(None).settings))["denyRead"]
    config.mkdir(parents=True)
    (config / "app-5.pem").write_text("x", encoding="utf-8")
    (projects / "-Users-amy-new").mkdir(parents=True)
    second = filesystem(dict(sandbox(None).settings))["denyRead"]
    for added in (config / "app-5.pem", projects / "-Users-amy-new"):
        assert str(added) not in first and str(added) in second


# S-087-5


def test_s087_5_gh_config_is_created_empty_before_each_launch(checkout: Git, home: Path) -> None:
    gh = state_dir(checkout) / "gh-config"
    gh.mkdir(parents=True)
    (gh / "config.yml").write_text("aliases: {}\n", encoding="utf-8")
    sandboxer(checkout, home)(None)
    assert gh.is_dir() and list(gh.iterdir()) == []


def test_s087_5_in_a_linked_worktree_the_common_dir_is_gits_and_the_main_trees_worktrees_are_writable(
    checkout: Git, home: Path, tmp_path: Path
) -> None:
    linked = tmp_path / "gate"
    checkout.run("worktree", "add", "-q", "--detach", str(linked))
    built = sandboxer(Git(linked), home)(None)
    main = checkout.root.resolve()
    scope = filesystem(dict(built.settings))["allowWrite"]
    assert scope[:3] == [str(linked.resolve()), str(main / ".claude" / "worktrees"), str(main / ".git")]
    assert built.env["GH_CONFIG_DIR"] == str(main / ".git" / "shipmill" / "gh-config")
    deny = filesystem(dict(built.settings))["denyWrite"]
    for tree in (linked.resolve(), main):
        assert str(tree / ".claude" / "settings.json") in deny


# S-087-6


def test_s087_6_deny_write_names_the_git_config_hooks_state_and_settings_files(home: Path, tmp_path: Path) -> None:
    root, common, state = tmp_path / "demo", tmp_path / "demo" / ".git", tmp_path / "demo" / ".git" / "shipmill"
    state.mkdir(parents=True)
    for name in ("app-token.json", "app-token-product-romamo.json", "gate.json", "extra.json"):
        (state / name).write_text("{}", encoding="utf-8")
    (state / "gh-config").mkdir()
    built = launch(Where(home, root, common, root, state, REPO), SandboxConfig(), None, ("tick.json", "gate.json"))
    assert filesystem(dict(built.settings))["denyWrite"] == [
        str(common / "config"),
        str(common / "hooks"),
        str(state / "extra.json"),
        str(state / "gate.json"),
        str(state / "tick.json"),  # the gate writes it, so it is denied before it exists
        str(root / ".claude" / "settings.json"),
        str(root / ".claude" / "settings.local.json"),
        str(root / ".mcp.json"),
    ]


PATH_METHODS = frozenset({"absolute", "resolve"})
SRC = Path(shipmill.__file__).resolve().parent
SKILLS = Path(__file__).resolve().parents[1] / "skills"


def _is_state_dir(node: ast.expr) -> bool:
    """Whether node names the gate's state dir as the code spells it: `state`, `x.state`,
    `self._state`, `state_dir(git)` or watch_state.py's `gate_state(folder)`, with any
    `.absolute()` or `.resolve()` after it"""
    while isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in PATH_METHODS:
        node = node.func.value
    if isinstance(node, ast.Name):
        return node.id == "state"
    if isinstance(node, ast.Attribute):
        return node.attr in {"state", "_state"}
    return (
        isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {"state_dir", "gate_state"}
    )


def _state_entries(path: Path, value: Callable[[ast.expr], object]) -> set[str]:
    """The names path's code joins onto the state dir (`state / NAME`, a constant or a literal),
    each read by value; a name built by a call, such as a token cache's, or held in a local
    variable, such as denied_writes' loop over them, is left out"""
    found: set[str] = set()
    for node in source_tree.nodes(path):
        if not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div) and _is_state_dir(node.left)):
            continue
        right = node.right
        named = (
            isinstance(right, ast.Name)
            and right.id.isupper()
            or isinstance(right, ast.Attribute)
            and right.attr.isupper()
        )
        if isinstance(right, ast.Constant) or named:
            name = value(node.right)
            assert isinstance(name, str), f"{path.name}:{node.lineno}: {ast.unparse(node.right)} is not a name"
            found.add(name)
    return found


def _literals(path: Path) -> dict[str, str]:
    """A skill script's module-level `NAME = "text"` constants"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        t.id: n.value.value
        for n in tree.body
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)
        for t in n.targets
        if isinstance(t, ast.Name)
    }


def _imported(module: object, node: ast.expr) -> object:
    """node, a constant, a name, or a dotted name, as module's namespace has it"""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return getattr(module, node.id)
    assert isinstance(node, ast.Attribute)
    return getattr(_imported(module, node.value), node.attr)


def _module_value(path: Path, node: ast.expr) -> object:
    """node as the module at path has it, imported only when a name is read; a name one of its
    functions imports, from the module it comes from"""
    if isinstance(node, ast.Name):
        for found in source_tree.nodes(path):
            if isinstance(found, ast.ImportFrom) and found.module is not None and found.level == 0:
                for alias in found.names:
                    if (alias.asname or alias.name) == node.id:
                        return getattr(importlib.import_module(found.module), alias.name)
    stem = ".".join(path.relative_to(SRC).with_suffix("").parts)
    return _imported(importlib.import_module(f"shipmill.{stem}"), node)


def _literal_value(literals: dict[str, str], node: ast.expr) -> object:
    """node as a skill script's constants have it; None for a name that isn't one"""
    return node.value if isinstance(node, ast.Constant) else literals.get(ast.unparse(node))


def test_s087_6_state_files_names_every_entry_the_code_keeps_in_the_state_dir() -> None:
    """Every name shipmill's modules and the skills' scripts join onto the state dir is in
    STATE_FILES, so a session can't create one the gate reads back before the gate first
    writes it; the token caches and gh-config stay the session's, as S-087-6 says"""
    found: set[str] = set()
    for path in source_tree.files():
        found |= _state_entries(path, functools.partial(_module_value, path))
    for path in sorted(SKILLS.glob("*/scripts/*.py")):
        found |= _state_entries(path, functools.partial(_literal_value, _literals(path)))
    sessions = {n for n in found if n == GH_CONFIG or n.startswith(TOKEN_CACHES)}
    assert {"gate.json", "sweep-failed.json", "denied.json", "precheck.json"} <= found  # the scan reads the code
    assert sorted(found - sessions - set(STATE_FILES)) == []


def test_s087_6_a_linked_worktree_denies_the_main_trees_settings_files_too(home: Path, tmp_path: Path) -> None:
    where = Where(home, tmp_path / "gate", tmp_path / "main" / ".git", tmp_path / "main", tmp_path / "state", REPO)
    built = launch(where, SandboxConfig(), None, ())
    deny = filesystem(dict(built.settings))["denyWrite"]
    for tree in (tmp_path / "gate", tmp_path / "main"):
        for name in (".claude/settings.json", ".claude/settings.local.json", ".mcp.json"):
            assert str(tree / name) in deny


# S-087-8


def commit_config(git: Git, text: str) -> None:
    """Commit .github/shipmill.toml holding text to the checkout's main and push it to origin"""
    config = git.root / ".github" / "shipmill.toml"
    config.parent.mkdir(exist_ok=True)
    config.write_text(text, encoding="utf-8")
    subprocess.run([*GIT, "-C", str(git.root), "add", ".github/shipmill.toml"], check=True)
    subprocess.run([*GIT, "-C", str(git.root), "commit", "-q", "-m", "config"], check=True)
    subprocess.run([*GIT, "-C", str(git.root), "push", "-q", "origin", "HEAD:main"], check=True)


TRUSTED = '[agents]\nprompt = "/t"\n\n[agents.sandbox]\ndomains = ["registry.npmjs.org"]\n'


def test_s087_8_the_domains_are_read_from_origins_default_branch_not_the_working_tree(checkout: Git) -> None:
    commit_config(checkout, TRUSTED)
    widened = TRUSTED.replace('["registry.npmjs.org"]', '["registry.npmjs.org", "evil.example.com"]')
    (checkout.root / ".github" / "shipmill.toml").write_text(widened, encoding="utf-8")
    assert trusted_sandbox(checkout).domains == (Domain("registry.npmjs.org"),)


def test_s087_8_no_config_or_no_table_at_origin_declares_nothing(checkout: Git) -> None:
    assert trusted_sandbox(checkout) == SandboxConfig()
    commit_config(checkout, '[agents]\nprompt = "/t"\n')
    assert trusted_sandbox(checkout) == SandboxConfig()


def test_s087_8_a_malformed_key_at_origin_is_dropped(checkout: Git) -> None:
    commit_config(checkout, TRUSTED.replace('"registry.npmjs.org"', '"https://registry.npmjs.org"'))
    assert trusted_sandbox(checkout) == SandboxConfig()


def test_s087_26_origins_local_ports_and_tunnels_open_on_macos_and_drop_on_linux(checkout: Git) -> None:
    tunnel = '\n[[agents.sandbox.grant.tunnels]]\nssh = "db.example.com"\nlocal = 15432\nremote = "db:5432"\n'
    commit_config(checkout, TRUSTED + "local_ports = true\n\n[agents.sandbox.grant]\nlocal_ports = true\n" + tunnel)
    on_mac, on_linux = trusted_sandbox(checkout, "darwin"), trusted_sandbox(checkout, "linux")
    assert on_mac.local_ports and on_mac.grant is not None and on_mac.grant.local_ports and on_mac.grant.tunnels
    assert on_linux == SandboxConfig(domains=(Domain("registry.npmjs.org"),), grant=SandboxConfig())


# S-087-12


def test_s087_12_the_refused_flags_are_the_specs() -> None:
    assert SANDBOX_REFUSED == ("--settings", "--add-dir")


# S-087-19


def test_s087_19_launchd_sandbox_writes_the_flag_into_the_job(tmp_path: Path) -> None:
    path = str(tools(tmp_path / "bin", "claude", "uvx", "gh", "git"))
    job = build(REPO, tmp_path / "gate", "shipmill@latest", [], tmp_path, path, nothing, sandbox=True)
    args = plistlib.loads(job.document)["ProgramArguments"]
    assert args[args.index("--refresh") + 1] == "--sandbox"
    assert asked(args[args.index("--repo") :]).sandbox is True
    plain = build(REPO, tmp_path / "gate", "shipmill@latest", [], tmp_path, path, nothing)
    assert "--sandbox" not in plistlib.loads(plain.document)["ProgramArguments"]
    assert "--sandbox" in printed_job(tmp_path / "printed", REPO, "--sandbox")["ProgramArguments"]
    pinned = build(REPO, tmp_path / "gate", "shipmill==0.1.0", [], tmp_path, path, nothing, sandbox=True)
    pinned.plist.parent.mkdir(parents=True)
    pinned.plist.write_bytes(pinned.document)
    fix = cli_fix(read_job(REPO, tmp_path), REPO)  # a rewrite keeps the sandbox
    assert fix.endswith(f"launchd {REPO} --sandbox")


# S-087-13, S-087-17


@pytest.mark.parametrize(
    ("settings", "key"),
    [
        ({"sandbox": {"enabled": False}}, "sandbox"),
        ({"permissions": {"defaultMode": "bypassPermissions"}}, "permissions.defaultMode"),
        ({"permissions": {"additionalDirectories": ["/"]}}, "permissions.additionalDirectories"),
    ],
)
def test_s087_13_no_sandbox_is_built_over_a_settings_file_that_widens_it(
    checkout: Git, home: Path, settings: dict[str, object], key: str
) -> None:
    path = checkout.root / ".claude" / "settings.json"
    path.parent.mkdir()
    path.write_text(json.dumps(settings), encoding="utf-8")
    with pytest.raises(ShipmillError) as refused:
        sandboxer(checkout, home)(None)
    assert str(refused.value) == f"{path} sets {key}, {WIDENS}" and refused.value.fix == WIDENING_FIX


def test_s087_17_no_sandbox_is_built_on_a_host_that_cant_confine(checkout: Git, home: Path) -> None:
    host = Unconfined("no bwrap", "install it")
    build = sandbox_for(checkout, REPO, home, STATE_FILES, declared(NONE_DECLARED), lambda: host)
    asked: list[object] = []

    def granting(table: SandboxConfig | None) -> tuple[GrantKind, ...]:
        asked.append(table)
        return ()

    with pytest.raises(ShipmillError) as refused:
        build(None, granting)
    assert (str(refused.value), refused.value.fix, asked) == (host.message, "install it", [])
