"""D-161 (#2487): shipmill sends no desktop notification, so no code path runs osascript or
notify-send"""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOTIFIERS = ("osascript", "notify-send")


def test_2487_no_source_file_runs_a_desktop_notifier() -> None:
    code = [*(ROOT / "src").rglob("*.py"), *(ROOT / "skills").rglob("*.py"), *(ROOT / "hooks").rglob("*.py")]
    assert code  # the scan reads the package, the skills' scripts, and the hooks
    found = [
        f"{path.relative_to(ROOT)}: {name}"
        for path in code
        for name in NOTIFIERS
        if name in path.read_text(encoding="utf-8")
    ]
    assert found == []


def test_2487_the_notifier_module_is_gone() -> None:
    assert importlib.util.find_spec("shipmill.notify") is None
