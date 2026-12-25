"""The sandbox cases of S-173-6: each one's settings, checks and grants as plain JSON, every path of
the run written as a placeholder. `tests/fixtures/sandbox/release.json` holds the answers of the last
release's published wheel, whose modules `released` names, and `tests/test_s173_sandbox.py` puts the
same cases to `host`. Recorded again by

    uvx --from shipmill==0.415.1 python tests/sandbox_cases.py > tests/fixtures/sandbox/release.json
"""

import dataclasses
import importlib
import itertools
import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from shipmill.domain.items.credit import Actor
from shipmill.errors import ReleaseError
from shipmill.policy.sandbox import GrantKind, SandboxConfig

REPO = "acme/demo"
KEY = "app-1.pem"
GIT = ("git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "init.defaultBranch=main")
TOOLS = "Bash(gh *) Edit Read Write"

DECLARED: dict[str, dict[str, object]] = {
    "nothing": {},
    "domains": {"domains": ["registry.npmjs.org", "*.example.com"]},
    "read a store": {"read": ["~/.aws", "~/.config"]},
    "read the key folder": {"read": ["~/.config/shipmill"]},
    "write": {"write": ["~/.cache/pre-commit", "/opt/out"]},
    "local ports": {"local_ports": True},
    "tunnel": {"tunnels": [{"ssh": "db.example.com", "local": 15433, "remote": "localhost:5432"}]},
    "malformed": {"domains": ["https://x.org"], "read": ["../up"], "write": ["~/ok"], "local_ports": "yes"},
}
GRANT: dict[str, object] = {
    "domains": ["granted.example.com"],
    "read": ["~/.cache/granted"],
    "write": ["~/granted"],
    "local_ports": True,
    "tunnels": [{"ssh": "g.example.com", "local": 15434, "remote": "localhost:5432"}],
}
KINDS: dict[str, tuple[GrantKind, ...]] = {
    "no kind": (),
    **{k.value: (k,) for k in GrantKind},
    "every kind": tuple(GrantKind),
}
SETTINGS: dict[str, object] = {
    "none": {},
    "sandbox": {"sandbox": {"enabled": False}},
    "additional directories": {"permissions": {"additionalDirectories": ["/x"]}},
    "bypass": {"permissions": {"defaultMode": "bypassPermissions"}},
    "accept edits": {"permissions": {"defaultMode": "acceptEdits"}},
    "plan": {"permissions": {"defaultMode": "plan"}},
    "bare Edit": {"permissions": {"allow": ["Edit"]}},
    "Write anywhere": {"permissions": {"allow": ["Write(//**)"]}},
    "Edit up and out": {"permissions": {"allow": ["Edit(src/../../**)"]}},
    "Edit home": {"permissions": {"allow": ["Edit(~/notes/**)"]}},
    "Edit inside": {"permissions": {"allow": ["Edit(src/**)", "Bash(ls)"]}},
    "Edit empty": {"permissions": {"allow": ["Edit()"]}},
    "permissions no table": {"permissions": []},
    "allow no list": {"permissions": {"allow": "Edit"}},
    "no object": [],
}
HOSTS: dict[str, tuple[str, tuple[str, ...], int, str]] = {  # the platform, what is on PATH, bwrap's exit and stderr
    "macos": ("darwin", (), 1, ""),
    "linux": ("linux", ("bwrap", "socat"), 0, ""),
    "linux without either": ("linux", (), 0, ""),
    "linux without socat": ("linux", ("bwrap",), 0, ""),
    "linux namespaces off": ("linux", ("bwrap", "socat"), 1, "bwrap: No permissions to create new namespace\n"),
    "linux bwrap fails": ("linux", ("bwrap", "socat"), 1, "bwrap: broken\n"),
}
BLOCK = "Exit code 56\n<sandbox_violations>\n{}\n</sandbox_violations>"
OUTPUTS = {
    "a host": BLOCK.format("deny network-outbound example.com:443 (not allowed)"),
    "a read": BLOCK.format("deny file-read-data /etc/x"),
    "a write": BLOCK.format("deny file-write-create /etc/x\ndeny network-outbound a.org:80"),
    "another": BLOCK.format("deny mach-lookup com.apple.x"),
    "the proxy": "curl: (56) Connection blocked by network allowlist",
    "a quoted tag": "the text <sandbox_violations> in a document",
    "nothing": "ok",
}
AMY = Actor("amy", False)
BOT = Actor("ci[bot]", True)
ACTORS: dict[str, Actor | None] = {
    "amy": AMY,
    "bot": BOT,
    "the app typed as a user": Actor("gate[bot]", False),
    "nobody": None,
}
PERMISSIONS = ("admin", "maintain", "write", "triage", "read", "none", "unread")


def current() -> SimpleNamespace:
    """The names a case calls, from `host`"""
    host, grants, session = (
        importlib.import_module(f"shipmill.host.{m}") for m in ("sandbox", "sandbox_grant", "session_sandbox")
    )
    return _api(host, grants, session)


def released() -> SimpleNamespace:
    """The same names where the last release keeps them"""
    host, grants, session = (importlib.import_module(f"shipmill.{m}") for m in ("sandbox", "sandbox_grant", "gate"))
    return _api(host, grants, session)


def _api(host: Any, grants: Any, session: Any) -> SimpleNamespace:
    moved = host.__name__.startswith("shipmill.host")
    git = importlib.import_module("shipmill.host.git" if moved else "shipmill.gitrepo")
    refusal = importlib.import_module("shipmill.domain.gate.sandbox_refusal") if moved else host
    return SimpleNamespace(
        host=host,
        refusal=refusal,
        granted=grants.granted,
        trusted=session.trusted_sandbox,
        where=session.sandbox_where,
        git=git.Git,
    )


@dataclasses.dataclass(frozen=True, slots=True)
class Reads:
    """One item's labels and events, and every login's permission; `unread` can't be read"""

    labels: tuple[str, ...]
    events: tuple[tuple[str, Actor | None, bool], ...] | None
    permission: str = "write"

    def item_labels(self, number: int) -> tuple[str, ...]:
        return self.labels

    def label_events(self, number: int) -> tuple[tuple[str, Actor | None, bool], ...]:
        if self.events is None:
            raise ReleaseError("no events")
        return self.events

    def credit_permission(self, login: str) -> str:
        if self.permission == "unread":
            raise ReleaseError("no permission")
        return self.permission


def answered(call: Callable[[], object]) -> object:
    """What call gives, or its refusal with the fix"""
    try:
        return call()
    except ReleaseError as exc:
        return {"refused": str(exc), "fix": exc.fix}


def machine(root: Path) -> None:
    """A home with stores, keys and projects, a main checkout and a linked worktree's folders"""
    home = root / "home"
    for name in (".config/shipmill", ".claude/projects/other", ".ssh"):
        (home / name).mkdir(parents=True)
    for name in (KEY, "app-2.pem", "claude-token"):
        (home / ".config/shipmill" / name).write_text("x", encoding="utf-8")
    for tree in ("main", "linked"):
        folder = re.sub(r"[^A-Za-z0-9-]", "-", str(root / tree))
        (home / ".claude/projects" / folder).mkdir()
    state = root / "main/.git/shipmill"
    state.mkdir(parents=True)
    for name in ("gate.json", "app-token.json", "extra.json"):
        (state / name).write_text("{}", encoding="utf-8")
    (root / "linked").mkdir()


def where_of(api: SimpleNamespace, root: Path, tree: str, ledger: bool = False) -> Any:
    main = root / "main"
    return api.host.Where(
        root / "home",
        root / tree,
        main / ".git",
        main,
        main / ".git/shipmill",
        REPO,
        root / "ledger" if ledger else None,
    )


def built(api: SimpleNamespace, where: Any, raw: Mapping[str, object], platform: str, **more: Any) -> object:
    config, _ = SandboxConfig.parse({**raw}, "[agents]", where.home)
    key = where.home / ".config/shipmill" / KEY if more.get("app", True) else None
    made = api.host.launch(where, config, key, ("gate.json", "tick.json"), more.get("kinds", ()), platform)
    return {
        "env": dict(made.env),
        "settings": made.settings,
        "editable": [str(p) for p in made.editable],
        "rules": made.rules,
        "pinned": made.pinned,
        "tools": made.tools(TOOLS),
        "key file denied": api.host.deny_file(made.settings, where.home / "elsewhere/key"),
    }


def launches(api: SimpleNamespace, root: Path) -> dict[str, object]:
    found: dict[str, object] = {}
    main = where_of(api, root, "main")
    for platform, (name, raw) in itertools.product(("darwin", "linux"), DECLARED.items()):
        found[f"{platform}, {name}"] = built(api, main, raw, platform)
    for platform, (name, kinds) in itertools.product(("darwin", "linux"), KINDS.items()):
        raw = {"domains": ["declared.example.com"], "grant": GRANT}
        found[f"{platform}, granted {name}"] = built(api, main, raw, platform, kinds=kinds)
    found["without an app"] = built(api, main, {}, "darwin", app=False)
    found["a linked worktree with the ledger"] = built(api, where_of(api, root, "linked", True), {}, "darwin")
    found["key file denied without a sandbox"] = api.host.deny_file({"env": {"A": "b"}}, Path("/k/key"))
    return found


def widenings(api: SimpleNamespace, root: Path) -> dict[str, object]:
    where = where_of(api, root, "main")
    scope = api.host.editable(where, SandboxConfig())
    found: dict[str, object] = {}
    for file in api.host.settings_files(where.checkout, where.home):
        file.parent.mkdir(parents=True, exist_ok=True)
        texts = {name: json.dumps(value) for name, value in SETTINGS.items()} | {"no JSON": "{"}
        for name, text in texts.items():
            file.write_text(text, encoding="utf-8")

            def read() -> object:
                widened = api.host.widening(where.checkout, where.home, scope)
                return None if widened is None else {"message": widened.message, "fix": widened.error().fix}

            found[f"{file.relative_to(root)}, {name}"] = answered(read)
        file.unlink()
    return found


def confinements(api: SimpleNamespace) -> dict[str, object]:
    found: dict[str, object] = {}
    for name, (platform, on_path, code, err) in HOSTS.items():
        asked: list[Sequence[str]] = []

        def run(cmd: Sequence[str], code: int = code, err: str = err, asked: list[Sequence[str]] = asked) -> Any:
            asked.append(cmd)
            return code, err

        failed = api.host.confinement(platform, run, lambda tool, on=on_path: tool if tool in on else None)
        found[name] = {"ran": asked, "failed": None if failed is None else [failed.message, failed.fix]}
    return found


def refusals(api: SimpleNamespace) -> dict[str, object]:
    found: dict[str, object] = {}
    for name, text in OUTPUTS.items():
        detail = api.refusal.refused_detail(text)
        found[name] = {
            "violations": [[v.operation, v.target, v.named, v.said, v.fix()] for v in api.refusal.violations(text)],
            "detail": detail,
            "fix": None if detail is None else api.refusal.detail_fix(detail),
        }
    return found


def grants(api: SimpleNamespace) -> dict[str, object]:
    """Every label event by every kind of actor, and the items whose labels need more than one"""
    table, _ = SandboxConfig.parse({"grant": GRANT}, "[agents]")
    narrow, _ = SandboxConfig.parse({"grant": {"read": ["~/x"]}}, "[agents]")
    label = "sandbox:domains"
    cases: dict[str, tuple[Reads, SandboxConfig | None]] = {}
    for (who, actor), permission in itertools.product(ACTORS.items(), PERMISSIONS):
        cases[f"by {who}, {permission}"] = (Reads((label,), ((label, actor, True),), permission), table.grant)
    added, removed = (label, AMY, True), (label, AMY, False)
    every = tuple(k.label for k in GrantKind)
    cases |= {
        "each kind by amy": (Reads(every, tuple((n, AMY, True) for n in every)), table.grant),
        "two by amy, one by a bot": (
            Reads(every[:3], ((every[0], AMY, True), (every[1], BOT, True), (every[2], AMY, True))),
            table.grant,
        ),
        "removed last": (Reads((label,), (added, removed)), table.grant),
        "added again": (Reads((label,), (added, removed, added)), table.grant),
        "a bot last": (Reads((label,), (added, (label, BOT, True))), table.grant),
        "no event": (Reads((label,), ()), table.grant),
        "events unread": (Reads((label,), None), table.grant),
        "in capitals": (Reads(("Sandbox:Domains",), (added,)), table.grant),
        "an unknown kind": (Reads(("sandbox:root", "sandbox:", "bug"), (added,)), table.grant),
        "not declared": (Reads((label, "sandbox:read"), (added, ("sandbox:read", AMY, True))), narrow.grant),
        "no table": (Reads((label,), (added,)), None),
        "no label": (Reads(("bug",), (added,)), table.grant),
    }
    found: dict[str, object] = {}
    for name, (reads, declared) in cases.items():
        given = api.granted(7, declared, reads, "gate[bot]")
        found[name] = {"kinds": [k.value for k in given.kinds], "lines": list(given.lines)}
    return found


def origins(api: SimpleNamespace, root: Path) -> dict[str, object]:
    """[agents.sandbox] read from origin's default branch, never the working tree, and the paths
    git names for a checkout, one of its worktrees and a session's own"""
    seed, checkout, tree = root / "seed", root / "clone", root / "clone-tree"
    home = root / "home"
    texts = {
        "no config": None,
        "no table": "[agents]\n",
        "a table": '[agents.sandbox]\ndomains = ["a.example.com"]\nlocal_ports = true\n',
        "a malformed key": '[agents.sandbox]\ndomains = ["https://x"]\nwrite = ["~/ok"]\n',
        "no TOML": "[agents",
    }
    found: dict[str, object] = {}
    _git(root, "init", "-q", str(seed))
    _git(seed, "commit", "-q", "--allow-empty", "-m", "first")
    _git(root, "clone", "-q", str(seed), str(checkout))
    config = Path(".github/shipmill.toml")
    (checkout / config).parent.mkdir()
    (checkout / config).write_text('[agents.sandbox]\ndomains = ["wide.example.com"]\n', encoding="utf-8")
    for name, text in texts.items():
        if text is not None:
            (seed / config).parent.mkdir(exist_ok=True)
            (seed / config).write_text(text, encoding="utf-8")
            _git(seed, "add", ".")
            _git(seed, "commit", "-q", "-m", name)
        for platform in ("darwin", "linux"):
            found[f"{platform}, {name}"] = answered(lambda p=platform: _said(api.trusted(api.git(checkout), p)))  # type: ignore[misc]
    _git(checkout, "worktree", "add", "-q", "--detach", str(tree))
    for name, at, own in (("checkout", checkout, None), ("worktree", tree, None), ("session's own", checkout, tree)):
        where = api.where(api.git(at), REPO, home, root / "ledger", own)
        found[f"paths of the {name}"] = {k: str(getattr(where, k)) for k in ("checkout", "common", "main", "state")}
    return found


def _said(config: SandboxConfig) -> dict[str, object]:
    return {
        "domains": [str(d) for d in config.domains],
        "write": [str(p) for p in config.write],
        "local_ports": config.local_ports,
    }


def _git(at: Path, *args: str) -> None:
    subprocess.run([*GIT, "-C", str(at), *args], check=True)


def cases(api: SimpleNamespace, root: Path) -> dict[str, object]:
    """Each case's answer in a new folder root, whose path is written `<root>`"""
    root = root.resolve()
    machine(root)
    found = {
        "launches": launches(api, root),
        "widenings": widenings(api, root),
        "confinements": confinements(api),
        "refusals": refusals(api),
        "grants": grants(api),
        "origins": origins(api, root),
    }
    text = json.dumps(found)
    for path, name in ((str(root), "<root>"), (re.sub(r"[^A-Za-z0-9-]", "-", str(root)), "<root-folder>")):
        text = text.replace(path, name)
    answers: dict[str, object] = json.loads(text)
    return answers


def written(found: Mapping[str, Any]) -> str:
    """The answers as JSON, one case a line"""
    groups = (
        f"{json.dumps(group)}: {{\n"
        + ",\n".join(f"{json.dumps(n)}: {json.dumps(a)}" for n, a in answers.items())
        + "\n}"
        for group, answers in found.items()
    )
    return "{\n" + ",\n".join(groups) + "\n}\n"


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        sys.stdout.write(written(cases(released(), Path(folder))))
