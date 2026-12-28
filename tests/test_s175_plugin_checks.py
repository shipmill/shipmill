"""Spec 175 slice 6 (S-175-17): the checks of the plugin and `[agents] verify` are v2's modules for the gate's tick
and for `doctor`, the delivery hook's for `doctor` alone (D-244), and the old ones are gone"""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src" / "shipmill"
GONE = ("plugin", "plugin_clean", "hooks", "verify", "command_forms")
CHECKS = {
    "commands/gate.py": {
        "shipmill.forge.plugin_release": "loaded",
        "shipmill.host.verify": "plan",
        "shipmill.store.verified": "load_verified",
    },
    "doctor.py": {
        "shipmill.forge.plugin_release": "pypi",
        "shipmill.host.hook_test": "HookTest",
        "shipmill.store.verified": "load_verified",
    },
    "cli.py": {"shipmill.host.hook_test": "self_test"},
}


def taken(path: Path) -> set[tuple[str, str]]:
    """Each name a module imports, with the module it comes from"""
    nodes = ast.walk(ast.parse(path.read_text(encoding="utf-8")))
    return {(n.module, a.name) for n in nodes if isinstance(n, ast.ImportFrom) and n.module for a in n.names}


def test_s175_17_the_old_modules_are_gone_and_nothing_imports_them() -> None:
    assert [name for name in GONE if (SRC / f"{name}.py").exists()] == []
    old = {f"shipmill.{name}" for name in GONE}
    found = [
        (path.relative_to(SRC).as_posix(), module, name)
        for path in sorted(SRC.rglob("*.py"))
        for module, name in taken(path)
        if module in old or (module == "shipmill" and f"shipmill.{name}" in old)
    ]
    assert found == []


@pytest.mark.parametrize("reader", CHECKS)
def test_s175_17_the_tick_and_doctor_take_the_checks_from_v2(reader: str) -> None:
    assert set(CHECKS[reader].items()) <= taken(SRC / reader)


def test_s175_17_the_gate_takes_no_check_of_the_delivery_hook() -> None:
    assert "shipmill.host.hook_test" not in {module for module, _ in taken(SRC / "commands/gate.py")}
