"""Spec 131: shipmill writes and reads no state labels. No tick reconciles them or touches
labels.json, `shipmill labels` and its modules are gone, `[agents] state_labels` is deprecated,
and the docs, this repo's config and specs 117 and 123 say so"""

import ast
import importlib.util
import inspect
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from shipmill.cli import _parser, main
from shipmill.deprecations import STATE_LABELS_ROW
from shipmill.doctor import Check, doctor
from shipmill.errors import ReleaseError
from shipmill.gate import STATE_FILES, gate, state_dir
from shipmill.gitrepo import Git
from shipmill.policy import Policy

from .conftest import POLICY, Repo
from .test_deprecations_report import PLAIN, Fake, run
from .test_gate_walk import INCIDENT, cfg, tick
from .test_gate_walk import checkout as checkout
from .test_state_from_labels import Listed4, item, listing

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "shipmill"
SPECS = ROOT / "skills" / "github-issue-triage" / "scripts" / "specs.py"
STATE_PREFIXES = ("holder:", "step:", "zone:")
LABELS_JSON = "labels.json"
# labels.json as an earlier release's reconcile left it, malformed so a read of it would fail
LEFT = '{"at": "not a time"}\n'
WARNING = Check(
    "WARN",
    STATE_LABELS_ROW,
    "[agents] state_labels is deprecated (D-154) and read by nothing: shipmill writes and reads no state labels"
    " (holder:, step:, zone:); delete state_labels",
)


def literals(path: Path) -> list[str]:
    """Every string a module spells: each constant, and each f-string's literal parts"""
    found: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            found.append(node.value)
    return found


# -- S-131-4: no tick writes a state label or reads labels.json


def test_s131_4_no_module_names_a_state_label_or_labels_json() -> None:
    # a label name or a prefix has no space ("zone: " is a line's caption); the file is named whole
    label = re.compile(rf"(?:{'|'.join(STATE_PREFIXES)})\S*")
    named = [
        f"{path.name}: {text!r}"
        for path in sorted(SRC.glob("*.py"))
        for text in literals(path)
        if label.fullmatch(text) or text == LABELS_JSON or text.endswith("/" + LABELS_JSON)
    ]
    assert named == []
    assert LABELS_JSON not in STATE_FILES  # the gate keeps no such file
    assert "labels" not in inspect.signature(gate).parameters  # no reconcile to pass


@pytest.mark.parametrize("key", [None, False, True])
def test_s131_4_a_sweep_tick_leaves_a_labels_json_an_earlier_release_wrote_unread_and_unwritten(
    checkout: Git, key: bool | None
) -> None:
    path = state_dir(checkout) / LABELS_JSON
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(LEFT, encoding="utf-8")
    source = Listed4({1: [INCIDENT]}, listed=listing(item(7, "holder:agent")))
    decision = tick(checkout, source, agents=cfg(state_labels=key))  # a first tick sweeps
    assert decision.walk is not None and decision.walk.sweep
    assert path.read_text(encoding="utf-8") == LEFT  # malformed, so a read would have failed the tick
    assert not hasattr(decision, "labels")


def test_s131_4_a_sweep_tick_writes_no_labels_json(checkout: Git) -> None:
    source = Listed4({1: [INCIDENT]}, listed=listing(item(7)))
    decision = tick(checkout, source, agents=cfg(state_labels=True))
    assert decision.walk is not None and decision.walk.sweep
    assert not (state_dir(checkout) / LABELS_JSON).exists()


# -- S-131-5: `shipmill labels` and its modules are gone


def test_s131_5_labels_is_a_command_shipmill_doesnt_know(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_:
        main(["labels"])
    assert exit_.value.code == 2
    assert "invalid choice: 'labels'" in capsys.readouterr().err


def test_s131_5_help_names_no_labels_command() -> None:
    parser = _parser()
    assert not re.search(r"^\s+labels\s", parser.format_help(), re.MULTILINE)
    commands = next(a for a in parser._actions if a.dest == "command")
    assert commands.choices is not None and "labels" not in commands.choices


def test_s131_5_the_modules_no_longer_exist() -> None:
    for name in ("state_labels", "label_reconcile"):
        assert not (SRC / f"{name}.py").exists()
        assert importlib.util.find_spec(f"shipmill.{name}") is None


# -- S-131-10: [agents] state_labels is deprecated


def agents_config(lines: str) -> str:
    return POLICY + f'\n[agents]\nprompt = "/t"\n{lines}'


@pytest.mark.parametrize("value", ["true", "false"])
def test_s131_10_a_config_setting_the_key_loads_and_doctor_warns_naming_it(repo: Repo, value: str) -> None:
    text = agents_config(f"state_labels = {value}\n")
    Policy.parse(tomllib.loads(text), "shipmill.toml")  # loads: deprecated, not refused (D-63)
    repo.write(repo.policy_file, text)
    assert [c for c in doctor(repo.root, repo.github) if c.name == STATE_LABELS_ROW] == [WARNING]


def test_s131_10_a_config_without_the_key_gets_no_warning(repo: Repo) -> None:
    repo.write(repo.policy_file, agents_config(""))
    assert [c for c in doctor(repo.root, repo.github) if c.name == STATE_LABELS_ROW] == []


@pytest.mark.parametrize("bad", ['"true"', "1", '["true"]'])
def test_s131_10_a_value_that_isnt_a_boolean_is_refused(bad: str) -> None:
    with pytest.raises(ReleaseError, match="state_labels"):
        Policy.parse(tomllib.loads(agents_config(f"state_labels = {bad}\n")), "shipmill.toml")


def test_s131_10_deprecations_lists_each_repo_that_sets_the_key(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = Fake({"acme/web": PLAIN + "state_labels = true\n", "acme/api": PLAIN + "state_labels = false\n"})
    fake.configs["acme/docs"] = PLAIN
    code, out = run(["--repo", "acme/web", "--repo", "acme/api", "--repo", "acme/docs"], fake, tmp_path, capsys)
    assert code == 1
    block = out.split("agents-state-labels:", 1)[1]
    assert "acme/web" in block and "acme/api" in block and "acme/docs" not in block


# -- S-131-11: the install guide and this repo's config


def test_s131_11_install_md_names_no_state_label_and_says_the_walk_skips_by_the_list_read() -> None:
    text = (ROOT / "docs" / "install.md").read_text(encoding="utf-8")
    assert not re.search(r"holder:|`step:|`zone:", text)
    assert "shipmill labels" not in text and "$CR labels" not in text
    assert "A walk reads tiers 4 and 6 only when the list read shows an item due, in every repo" in text


def test_s131_11_this_repos_config_sets_no_state_labels() -> None:
    config = tomllib.loads((ROOT / ".github" / "shipmill.toml").read_text(encoding="utf-8"))
    assert "state_labels" not in config["agents"]


# -- S-131-12: specs 117 and 123 mark the criteria spec 131 lists

DROPPED = {
    "117-item-state-labels.md": (4, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 17, 19, 20, 22),
    "123-state-from-labels.md": (2, 3, 4, 7, 8, 9, 10, 11),
}
STANDING = {"117-item-state-labels.md": (1, 5), "123-state-from-labels.md": (1, 5, 6)}
# what #2395 left standing and #3048 dropped later with `status --item` and `queue` (D-205)
LATER = {"117-item-state-labels.md": (2, 3), "123-state-from-labels.md": ()}


def criteria(name: str) -> dict[int, str]:
    text = (ROOT / "docs" / "specs" / name).read_text(encoding="utf-8")
    section = text.split("## Acceptance criteria", 1)[1].split("\n## ", 1)[0]
    return {int(m[1]): m[2] for m in re.finditer(r"^- S-\d{3}-(\d+): (.*)$", section, re.MULTILINE)}


@pytest.mark.parametrize("name", sorted(DROPPED))
def test_s131_12_specs_117_and_123_mark_the_listed_criteria_dropped(name: str) -> None:
    found = criteria(name)
    for number in DROPPED[name]:
        assert found[number].startswith("dropped in #2395"), number
    for number in STANDING[name]:
        assert not found[number].startswith("dropped"), number
    for number in LATER[name]:
        assert found[number].startswith("dropped in #3048"), number


@pytest.mark.parametrize("command", ["check", "coverage"])
def test_s131_12_specs_check_and_coverage_pass(command: str) -> None:
    proc = subprocess.run(
        [sys.executable, str(SPECS), command], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=False
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
