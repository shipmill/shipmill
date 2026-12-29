"""Spec 166 section 6, build 6 (#3272): `policy/`, the settings types and their parsers, the strict
`load`, the raw read and `RefusedKey`"""

import ast
import json
import pkgutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill import ops, policy
from shipmill.domain import ShipmillError
from shipmill.policy import KeyCode, RefusedKey, Settings
from shipmill.policy.agents import MergeMethod
from shipmill.policy.autonomy import Autonomy
from shipmill.policy.table import CONFIG_PATH

from .moved_commands import moved

ROOT = Path(__file__).resolve().parent.parent
WHERE = "shipmill.toml"

BASE = """\
name = "demo"
mode = "release"
version_files = "none"

[changelog]
style = "keep-a-changelog"

[bump]
from = "headings"
minor = ["Added"]

[lanes.dev]
quiet_minutes = 5

[lanes.stable]
quiet_minutes = 30
{stable}
[environments.production]
lane = "stable"
workflow = "deploy.yml"

[agents]
prompt = "{prompt}"
app_id = 1
{agents}
{tail}"""

PROMPT = "/shipmill:github-issue-triage {repo} triage"


def config(stable: str = "", agents: str = "", tail: str = "", prompt: str = PROMPT) -> str:
    return BASE.format(stable=stable, agents=agents, tail=tail, prompt=prompt)


# The catalogued keys and readings of section 6's table, each as a config sets it
CATALOGUED = {
    "min_soak_days": {"stable": "min_soak_days = 3"},
    "plugin_update": {"agents": "plugin_update = true"},
    "prs": {"agents": "prs = true"},
    "roadmap": {"tail": "[roadmap]\nwip = 3"},
    "notices": {"tail": '[notices]\npin = "uvx demo=={version}"'},
    "credit": {"agents": 'credit = "decider"'},
    "notify": {"agents": "notify = false"},
    "remind_hours": {"agents": "remind_hours = 4"},
    "state_labels": {"agents": "state_labels = true"},
}


# -- S-166-1: `policy` is a package exporting every name the old tree imported from `policy.py` ---


def imported_names(roots: Sequence[Path]) -> set[str]:
    """Every name a module under roots imports from `shipmill.policy`"""
    found: set[str] = set()
    for root in roots:
        for path in root.rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.ImportFrom) and node.module == "shipmill.policy":
                    found.update(alias.name for alias in node.names)
    return found


def test_s166_1_policy_is_a_package_exporting_every_name_the_old_tree_imports() -> None:
    """S-166-1, `policy`'s part: `policy.py` became the package `policy/`, whose `__init__.py`
    exports every name a module of src, tests or skills imports from it. A module of the package is
    imported by its file and exported by none, and is an attribute only once some test imported it"""
    src = ROOT / "src" / "shipmill"
    assert (src / "policy" / "__init__.py").is_file() and not (src / "policy.py").exists()
    names = imported_names([src, ROOT / "tests", ROOT / "skills"])
    before = {"Policy", "Style", "Lane", "BumpFrom", "Mode", "VersionFiles", "HooksConfig"}
    assert before <= names
    for name in names - {module.name for module in pkgutil.iter_modules(policy.__path__)}:
        assert hasattr(policy, name), name
    assert policy.Policy is policy.Settings


def test_s166_1_importing_the_package_loads_none_of_its_modules() -> None:
    """S-166-1: the package's names load on first use. An `__init__` that imported its modules
    let a thread importing it and one importing `land_window` (`policy.land_window`) wait on each
    other's import lock: the intake run's reads failed with `_DeadlockError` beside its
    `state.watch` import"""
    code = "import sys, shipmill.policy; print(sorted(m for m in sys.modules if m.startswith('shipmill.policy.')))"
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert proc.stdout == "[]\n"


# -- S-166-16: `load` reads strictly --------------------------------------------------------------


def test_s166_16_load_returns_one_settings_for_shipmills_own_config() -> None:
    """S-166-16: shipmill's own `.github/shipmill.toml` loads strictly into one `Settings`"""
    text = (ROOT / CONFIG_PATH).read_text(encoding="utf-8")
    found = policy.load(text, WHERE)
    assert isinstance(found, Settings) and found.name == "shipmill" and found.refused == ()


@pytest.mark.parametrize("key", sorted(CATALOGUED))
def test_s166_16_load_refuses_each_catalogued_key_naming_it(key: str) -> None:
    """S-166-16 (R-4): each key of section 6's table is an unknown key to `load`: `Invalid`, a
    `ShipmillError`, naming the key and the fix"""
    with pytest.raises(policy.Invalid) as raised:
        policy.load(config(**CATALOGUED[key]), WHERE)
    assert isinstance(raised.value, ShipmillError)
    assert f"unknown keys ['{key}']" in str(raised.value)
    assert raised.value.fix is not None and key in raised.value.fix


@pytest.mark.parametrize(
    ("parts", "where"),
    [
        ({"stable": "nope = 1"}, "[lanes] [stable]"),
        ({"agents": "nope = 1"}, "[agents]"),
        ({"tail": "[agents.sandbox]\nnope = 1"}, "[agents] [sandbox]"),
        ({"tail": "[decisions.earned]\nnope = 1"}, "[decisions]"),
        ({"tail": "[nope]\nx = 1"}, ""),
    ],
)
def test_s166_16_load_refuses_an_unknown_key_at_any_level(parts: dict[str, str], where: str) -> None:
    """S-166-16: a key no parser declares, at any level, fails naming it"""
    with pytest.raises(policy.Invalid, match="nope") as raised:
        policy.load(config(**parts), WHERE)
    assert str(raised.value).startswith(f"{WHERE}{' ' + where if where else ''}:")
    assert raised.value.fix


def test_s166_16_a_command_loading_settings_it_cant_read_exits_2_with_bad_arguments() -> None:
    """S-166-16, O-5: `policy` can't import `ops`, so `Invalid` reaches the moved command's
    runner, which prints it as the refusal `BAD_ARGUMENTS` and exits 2"""

    def reads(rest: Sequence[str]) -> ops.Result:
        policy.load(config(agents="prs = true"), WHERE)
        return ops.Result("ship it")

    ran = moved({("ship", "it"): reads}, ["ship", "it"])
    assert ran.code == 2
    (refusal,) = json.loads(ran.out)["refusals"]
    assert refusal["code"] == ops.Code.BAD_ARGUMENTS.value and "prs" in refusal["message"]
    assert refusal["fix"] and "prs" in refusal["fix"]


def test_s166_16_any_fault_of_load_is_invalid() -> None:
    """S-166-16: a syntax error, an unmet `requires` and a bad value are `Invalid` too"""
    for text in ("name = ", 'requires = ">=999.0"\n' + config(), config(agents="mode = 'loud'")):
        with pytest.raises(policy.Invalid):
            policy.load(text, WHERE)


@pytest.mark.parametrize("key", ["tag_message", "release_title"])
@pytest.mark.parametrize(
    "template",
    [
        "{nme}",
        "{}",
        "{0}",
        "{name",
        "name}",
        "{name.nope}",
        "{name:d}",
        "{version:d}",
        "{version!x}",
        "{version.pre[0]}",
    ],
)
def test_3345_load_refuses_a_publish_template_that_wont_format(key: str, template: str) -> None:
    """#3345: a template `land` can't format is refused when the config is read, not after the
    release commit is pushed"""
    with pytest.raises(policy.Invalid) as raised:
        policy.load(config(tail=f'[publish]\n{key} = "{template}"'), WHERE)
    assert str(raised.value) == f"{WHERE} [publish]: {key} takes {{name}} and {{version}}; got {template!r}"


@pytest.mark.parametrize(
    "template", ["Released", "{{literal}}", "{name} {version!s}", "{version.semver}", "{version.pre}", "{name:>9}"]
)
def test_3345_load_keeps_a_publish_template_that_formats(template: str) -> None:
    """#3345: whatever `land` can format still loads as written"""
    found = policy.load(config(tail=f'[publish]\ntag_message = "{template}"\nrelease_title = "{template}"'), WHERE)
    assert (found.tag_message, found.release_title) == (template, template)


@pytest.mark.parametrize(
    ("text", "named"),
    [
        ("after_stamp = ['uv \"lock']\n" + config(), "after_stamp"),
        ("after_stamp = ['uv lock \\']\n" + config(), "after_stamp"),
        (config(stable='schedule = ["Mon 07:00 /UTC"]'), "'/UTC'"),
        (config(stable='schedule = ["Mon 07:00 ../UTC"]'), "'../UTC'"),
    ],
    ids=["unclosed quote", "trailing backslash", "absolute zone", "zone outside"],
)
def test_3346_load_refuses_a_command_or_a_zone_it_cant_read(text: str, named: str) -> None:
    """#3346: a command shlex can't split and a zone that is no zone's key are `Invalid`, not a
    bare ValueError"""
    with pytest.raises(policy.Invalid) as raised:
        policy.load(text, WHERE)
    assert named in str(raised.value)


# -- S-166-17: [autonomy] alone sets the levels ------------------------------------------------


def test_s166_17_load_reads_no_level_from_the_prompt() -> None:
    """S-166-17 (R-9): a config with an [agents] prompt that says "merge when green" and no
    [autonomy] level reads land = "propose" (#3490)"""
    text = config(prompt=f"{PROMPT}; merge when green")
    found = policy.load(text, WHERE)
    assert found.autonomy.land is Autonomy.PROPOSE
    assert found.agents is not None and found.agents.autonomy.land is Autonomy.PROPOSE


# -- S-166-18: a malformed [agents.sandbox] key is a RefusedKey in the settings -------------------


def test_s166_18_a_malformed_sandbox_key_is_a_refused_key_and_the_rest_loads() -> None:
    """S-166-18 (O-10, R-5): the key is dropped with its `RefusedKey`, coded, in the settings'
    refusals, and the rest of the config loads"""
    found = policy.load(config(tail='[agents.sandbox]\ndomains = ["https://x.org"]\nread = ["~/.cache"]'), WHERE)
    (key,) = found.refused
    assert isinstance(key, RefusedKey) and key.code is KeyCode.MALFORMED
    assert (key.table, key.key) == ("[agents.sandbox]", "domains") and "has a scheme" in key.why
    assert found.agents is not None and found.agents.refused == found.refused
    assert found.agents.sandbox.domains == () and [str(p) for p in found.agents.sandbox.read] == ["~/.cache"]
    assert found.name == "demo" and found.agents.app_id == 1


def test_s166_18_a_key_this_host_cant_open_is_coded_off_host() -> None:
    """S-166-18: local_ports on a gate off macOS is dropped with its `RefusedKey`, `OFF_HOST`"""
    found = policy.load(config(tail="[agents.sandbox]\nlocal_ports = true"), WHERE, platform="linux")
    (key,) = found.refused
    assert (key.key, key.code) == ("local_ports", KeyCode.OFF_HOST)


def test_s166_18_the_code_takes_no_part_in_comparing_refusals() -> None:
    """O-10: a refusal compares and hashes as it did before it had a code, so the tick's
    stored refusals read it as before"""
    plain = RefusedKey("[agents.sandbox]", "domains", "087", "each declared domain", "fix it", why="bad")
    coded = replace(plain, code=KeyCode.MALFORMED)
    assert plain == coded and hash(plain) == hash(coded)


# -- S-166-19: the defaults chosen under D-63 stay -------------------------------------------------


def test_s166_19_load_keeps_the_defaults_main_read() -> None:
    """S-166-19: for a config that sets none of them, each of section 6's defaults is as `main`
    read it before 4.0"""
    found = policy.load(config(), WHERE)
    if found:
        agents = found.agents
        assert agents is not None
        assert found.autonomy.revert is Autonomy.OBSERVE
        assert (found.autonomy.upgrade, found.autonomy.land) == (Autonomy.PROPOSE, Autonomy.PROPOSE)
        assert found.veto_lanes == frozenset()
        assert not any(rule.close_milestone for rule in found.lanes.values())
        assert agents.merge is None and agents.merge_method is MergeMethod.SQUASH
        assert (agents.max_sessions, agents.fanout_usage) == (1, None)
        assert found.decisions.earned is None
        assert found.environments["production"].probes == ()
        assert (agents.idle_days, agents.parked_days) == (3, 7)


# -- S-166-21: the raw read ------------------------------------------------------------------------


def test_s166_21_raw_returns_the_table_of_a_config_load_refuses() -> None:
    """S-166-21 (R-14): `raw` returns a config's TOML table, no settings and no check, the
    `requires` check included, for a config `load` refuses"""
    text = 'requires = ">=999.0"\n' + config(agents="prs = true", tail="[roadmap]\nwip = 3")
    with pytest.raises(policy.Invalid):
        policy.load(text, WHERE)
    found = policy.raw(text, WHERE)
    assert found["requires"] == ">=999.0" and found["agents"]["prs"] is True and found["roadmap"] == {"wip": 3}
    with pytest.raises(policy.Unparsed) as raised:
        policy.raw("name = ", WHERE)
    assert str(raised.value) == f"{WHERE}: {raised.value.syntax}"
