"""Spec 171 slice 4: what the merge gate reads of the default branch, through one `policy` call
(S-171-12), and a `shipmill` run's refusal, read where v2 prints it"""

import ast
import inspect
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands import script_pr__gate
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.gate.protected import areas_over
from shipmill.forge import gate_shipmill
from shipmill.gitrepo import Git
from shipmill.policy.autonomy import Autonomy
from shipmill.policy.merge_base import BaseSettings
from shipmill.store import change_base, merge_base
from shipmill.store import checkout as store_checkout

from .conftest import POLICY
from .test_pr_gate import checkout

CONFIG = """\
[agents.roles]
maintainer = ["Amy", "@demo/leads", "bob"]

[land.window]
timezone = "UTC"

[autonomy]
revert = "propose"

[environments.staging]
workflow = "deploy.yml"

[environments.prod]
from = "staging"
bake_minutes = 30

[operate]
incident_label = "down"

[lanes.hotfix]
dispatch = ["publish.yml"]
after_publish = ["tag.yml"]

[changelog]
fragments = "changelog.d"

[a_section_no_release_knows]
key = 1
"""


def base_of(tmp_path: Path, config: str | None) -> merge_base.Base:
    """What origin/main holds, the working tree's config a text no reader takes"""
    work = checkout(tmp_path, {"README.md": "demo\n"} if config is None else {merge_base.CONFIG: config})
    (work / ".github").mkdir(exist_ok=True)
    (work / merge_base.CONFIG).write_text("never read", encoding="utf-8")
    return merge_base.read_base(str(work), "origin/main")


def test_s171_12_the_gate_reads_the_config_at_the_merge_base_through_one_policy_call(tmp_path: Path) -> None:
    base = base_of(tmp_path, CONFIG)
    read = base.settings
    assert (read.agents, sorted(read.maintainers), read.window) == (True, ["amy", "bob"], True)
    assert (read.revert, read.fragments, read.hotfix_lane) == (Autonomy.PROPOSE, "changelog.d", True)
    assert (read.environments, read.incident_label) == (("staging", "prod"), "down")
    assert base.release_workflows() == {"publish.yml", "tag.yml", "deploy.yml"}


def test_s171_12_no_reader_of_the_config_is_left_in_the_gate() -> None:
    """neither `tomllib` nor `policy`'s parse is reached from the gate, and no pattern of it names a table"""
    tree = ast.parse(inspect.getsource(script_pr__gate))
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    imports = [n for n in ast.walk(tree) if isinstance(n, ast.Import | ast.ImportFrom)]
    imported = {f"{getattr(n, 'module', '')}.{a.name}" for n in imports for a in n.names}
    assert not names & {"tomllib", "CONFIG", "CONFIG_PATH"}
    assert not [n for n in imported if "tomllib" in n or "policy.table" in n or n.endswith("policy.raw")]
    patterns = [
        str(arg.value)
        for call in ast.walk(tree)
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "compile"
        for arg in call.args
        if isinstance(arg, ast.Constant)
    ]
    assert not [p for p in patterns if any(t in p for t in ("land", "lanes", "agents", "environments"))]


def test_s171_12_a_repo_with_no_config_reads_as_the_defaults(tmp_path: Path) -> None:
    base = base_of(tmp_path, None)
    assert (base.settings, base.release_workflows()) == (BaseSettings(), frozenset())
    assert base.settings.revert is Autonomy.OBSERVE


@pytest.mark.parametrize(
    ("config", "why"),
    [
        ("agents = 1\n", "agents is not a table"),
        ("[agents]\nroles = 1\n", "[agents.roles] is not a table"),
        (
            '[agents.roles]\nmaintainer = "amy"\n',
            "[agents.roles] maintainer is not an array of logins and @org/team entries",
        ),
        ('[autonomy]\nrevert = "x"\n', "[autonomy] revert must be one of ['observe', 'propose', 'act'], got 'x'"),
        ("[environments]\nprod = 1\n", "environments.prod is not a table"),
        ("[environments.prod]\nbake_minutes = true\n", "environments.prod has a malformed from or bake_minutes"),
        (
            '[environments.prod]\n[operate]\nincident_label = ""\n',
            "[operate] incident_label must be a non-empty string",
        ),
    ],
)
def test_s171_12_a_setting_the_gate_takes_that_is_malformed_stops_it(tmp_path: Path, config: str, why: str) -> None:
    with pytest.raises(GateError) as stopped:
        base_of(tmp_path, config)
    assert str(stopped.value) == f".github/shipmill.toml at origin/main: {why}"


def test_s171_12_a_malformed_lane_stops_only_a_judgment_that_asks_for_the_workflows(tmp_path: Path) -> None:
    base = base_of(tmp_path, '[lanes.stable]\ndispatch = "publish.yml"\n')
    assert base.settings.hotfix_lane is False
    with pytest.raises(GateError, match=r"lanes.stable dispatch is not an array of workflow files: 'publish.yml'$"):
        base.release_workflows()


AREA = "## Protected areas\n\n- `src/land.py`: pushes\n"


@pytest.mark.parametrize(
    ("text", "covered"),
    [
        pytest.param(f"# Review\n\n``` a line of code ```\n\n{AREA}", True, id="code spans"),
        pytest.param(f"# Review\n\n```\na\n``` b\n{AREA}```\n", False, id="a fence"),
    ],
)
def test_s171_12_changed_a_review_mds_sections_read_as_commonmark(text: str, covered: bool) -> None:
    """The gate reads REVIEW.md's sections by `plan_section`, as a plan's are read (S-169-12)"""
    assert bool(areas_over({"REVIEW.md": text}, ["src/land.py"])) is covered


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(f"# Review\n\n{AREA}", id="plain"),
        pytest.param(f"# Review\n\n``` a line of code ```\n\n{AREA}", id="code spans"),
        pytest.param(f"# Review\n\n```\na\n``` b\n{AREA}\n## Notes\n```\n", id="a fenced heading"),
    ],
)
def test_s171_12_the_gate_and_decide_classify_read_one_review_md_alike(tmp_path: Path, text: str) -> None:
    """The areas over a path are the same for the gate and for the zones of a change, a folder's
    REVIEW.md included, where the review commands' splitter reads the text otherwise too"""
    config = {merge_base.CONFIG: POLICY, "REVIEW.md": text, "src/REVIEW.md": "## Protected areas\n\n- `*.py`: code\n"}
    work = checkout(tmp_path, config)
    settings = store_checkout.settings_at(work, "origin/main")
    zones = change_base.read(Git(work), "origin/main", settings)
    gate = merge_base.read_base(str(work), "origin/main")
    for path in ("src/land.py", "src/other.py", "docs/a.md"):
        assert zones.covering(path) == [area for area in gate.protected((path,)) if area.covers(path)]


REFUSED: dict[str, Any] = {"ok": False, "refusals": [{"message": "no config at main", "fix": "run doctor"}]}


@pytest.mark.parametrize(
    ("stdout", "stderr", "said"),
    [
        (json.dumps(REFUSED), "Installed 12 packages in 9ms", "no config at main; run doctor"),
        ("", "shipmill: no config", "shipmill: no config"),
        ("no config", "", "no config"),
    ],
)
def test_s171_12_a_refusal_of_shipmill_is_read_from_stdout_before_stderr(
    tmp_path: Path, stdout: str, stderr: str, said: str
) -> None:
    """v2 prints its refusals on stdout, and uvx its own lines on stderr, which hid them until now"""
    script = f"import sys\nsys.stdout.write({stdout!r})\nsys.stderr.write({stderr!r})\nsys.exit(2)\n"
    ran = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, cwd=tmp_path)
    assert gate_shipmill.failure_of(ran) == said
    assert inspect.getsource(gate_shipmill).count("failure_of(proc)") == 3  # the zones, the window and --park
