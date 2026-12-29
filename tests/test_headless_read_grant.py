"""#2221: a headless gate session reads the installed shipmill plugin's files, and its own gate's
checkout, without a prompt, and nothing more: the plugin read is in HEADLESS_TOOLS, and the
checkout read names exactly the launching gate's repo, built at launch, never every gate's"""

import uuid
from pathlib import Path

from shipmill.domain.gate.command_rules import rules
from shipmill.domain.gate.session_launch import HEADLESS_TOOLS
from shipmill.host.claude_session import ClaudeCli
from shipmill.host.sandbox import Sandbox
from shipmill.host.verify import Headless

from .test_gate_headless import Spawned

PLUGIN_READ = "Read(~/.claude/plugins/cache/shipmill/**)"  # the form #2236's probe verified
GATES = Path(".local/share/shipmill/gates")
SESSION = uuid.UUID("00000000-0000-4000-8000-000000002221")


def launched(workspace: Path, home: Path | None, sandbox: Sandbox | None = None) -> str:
    """The --allowedTools argument of one headless start in workspace"""
    spawned = Spawned()
    claude = ClaudeCli([], run=spawned.runner, spawn=spawned, environ={}, home=home)
    claude.start(workspace, "shipmill acme/widget", "x", SESSION, workspace / "s.log", maintainer="m", sandbox=sandbox)
    [(cmd, _, _)] = spawned.commands
    return cmd[cmd.index("--allowedTools") + 1]


def reads(allowed: str) -> list[str]:
    return [rule for rule in allowed.split(" ") if rule.startswith("Read(")]


def test_2221_the_allowlist_reads_the_plugin_cache_and_writes_nothing_there() -> None:
    entries = HEADLESS_TOOLS.split(" ")
    assert PLUGIN_READ in entries
    assert [e for e in entries if "(~" in e] == [PLUGIN_READ]  # no Edit or Write rule on it
    assert "gates" not in HEADLESS_TOOLS  # no gate's checkout is in the fixed part


def test_2221_a_launch_in_the_gates_checkout_reads_that_checkout_alone(tmp_path: Path) -> None:
    home = tmp_path / "home"
    allowed = launched(home / GATES / "acme" / "widget", home)
    assert reads(allowed) == [PLUGIN_READ, "Read(~/.local/share/shipmill/gates/acme/widget/**)"]
    assert allowed.startswith(HEADLESS_TOOLS + " ")
    assert "gates/**" not in allowed and str(home) not in allowed  # never every gate, never the home spelt out


def test_2221_a_session_in_its_own_worktree_reads_its_gates_checkout(tmp_path: Path) -> None:
    """Spec 116: above max_sessions 1 a session runs in `<checkout>/.claude/worktrees/gate-<id>`,
    so the checkout around it is outside its working directory"""
    home = tmp_path / "home"
    tree = home / GATES / "acme" / "widget" / ".claude" / "worktrees" / f"gate-{SESSION}"
    assert reads(launched(tree, home)) == [PLUGIN_READ, "Read(~/.local/share/shipmill/gates/acme/widget/**)"]


def test_2221_two_gates_on_one_host_never_read_each_other(tmp_path: Path) -> None:
    home = tmp_path / "home"
    widget = launched(home / GATES / "acme" / "widget", home)
    gadget = launched(home / GATES / "other" / "gadget", home)
    assert "other/gadget" not in widget and "acme/widget" not in gadget
    assert reads(gadget)[-1] == "Read(~/.local/share/shipmill/gates/other/gadget/**)"


def test_2221_a_checkout_elsewhere_gets_no_checkout_read(tmp_path: Path) -> None:
    home = tmp_path / "home"
    for workspace, given in (
        (tmp_path / "work" / "widget", home),  # outside the gates folder
        (home / GATES / "acme", home),  # the owner's folder, not a checkout
        (home / GATES / "acme" / "widget" / "sub", home),  # deeper than a checkout
        (home / GATES / "acme" / "widget", None),  # no home to place it by
        (home / GATES / "acme" / "wid get", home),  # a name no allow rule can carry
    ):
        assert launched(workspace, given) == HEADLESS_TOOLS, workspace


def test_2221_a_sandboxed_launch_carries_both_reads_and_narrows_only_edit_and_write(tmp_path: Path) -> None:
    home = tmp_path / "home"
    checkout = home / GATES / "acme" / "widget"
    box = Sandbox(env={}, settings={}, editable=(checkout,))
    allowed = launched(checkout, home, box)
    assert reads(allowed) == [PLUGIN_READ, "Read(~/.local/share/shipmill/gates/acme/widget/**)"]
    assert f"Edit(/{checkout}/**)" in allowed and "Edit " not in f"{allowed} "


def test_2221_verify_reads_the_same_grant(tmp_path: Path) -> None:
    """spec 064's check simulates the session the gate starts: the plugin read from HEADLESS_TOOLS,
    and the checkout read for the checkout its sessions start in"""
    home = tmp_path / "home"
    session = Headless.of([], {}, home)
    assert PLUGIN_READ in session.allowed
    checkout = home / GATES / "acme" / "widget"
    allow = session.allowlist(tmp_path / "tree", checkout).allow
    assert reads(" ".join(allow)) == reads(launched(checkout, home))
    assert reads(" ".join(rules(HEADLESS_TOOLS))) == [PLUGIN_READ]
    elsewhere = session.allowlist(tmp_path / "tree", tmp_path / "elsewhere").allow
    assert reads(" ".join(elsewhere)) == [PLUGIN_READ]
