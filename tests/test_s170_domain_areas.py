"""Spec 170 slice 2: `domain`'s modules in the base and five areas, at their new paths alone.
`tests/test_v2_imports.py` holds the area rules themselves (S-170-1, S-170-2)"""

import importlib
import inspect
from pathlib import Path

import pytest

from shipmill import domain, marker_text
from shipmill.domain.marks import codec
from tests.test_v2_imports import AREAS, BASE, SRC, imports

DOCS = SRC.parent.parent / "docs"

SECTION_1: dict[str, tuple[str, ...]] = {
    "marks": ("codec", "agent_marker", "thread_marks", "plan_marks", "verdicts", "question_family", "config_marks"),
    "items": (
        "item",
        "state",
        "change",
        "source",
        "listing",
        "verdict",
        "repo_reads",
        "hub",
        "clause",
        "kind",
        "label",
        "label_registry",
        "link",
        "step",
        "stage",
        "holder",
        "fields",
        "walk",
        "graph",
        "graph_filter",
        "goal",
        "goal_state",
        "goal_plan",
        "readings",
        "item_marks",
        "command_marks",
        "item_text",
        "item_rules",
        "plan_rule",
        "closed_rules",
        "closing",
        "plan_section",
        "triage_context",
        "triage_patch",
        "triage_rows",
        "triage_states",
        "triage_text",
        "window",
    ),
    "gate": (
        "gate_records",
        "gate_history",
        "host_pauses",
        "bucket",
        "claim",
        "start_record",
        "watch_row",
        "watch_facts",
        "watch_tiers",
        "watch_expedite",
        "watch_landing",
    ),
    "measures": ("measured", "weekly", "deciders", "drift"),
    "release": ("version", "lane"),
}
"""Section 1's table, with slice 18's `watch_*` modules in `gate` as it says: each module's area
and its name there (`measures.py` as `weekly`)"""

SINCE: dict[str, tuple[str, ...]] = {
    "marks": ("intake_marks",),
    "items": (
        "graph_build",
        "area_history",
        "intake_text",
        "intake_answers",
        "intake_rows",
        "plan_answers",
        "plan_rows",
        "project_rows",
        "goal_state_rows",
    ),
    "measures": ("thread_answers", "decision_tally", "goal_work", "goal_rows", "retro_weeks", "review_tally"),
}
"""The modules spec 169's slices 6, 13 and 13a added flat after the spec's table was read, each in
the area slice 2 moved it to (spec 170 section 6), and slice 15's, which were made in their areas"""

MOVED = {area: names + SINCE.get(area, ()) for area, names in SECTION_1.items()}

OLD_NAMES = tuple(sorted({"measures" if name == "weekly" else name for names in MOVED.values() for name in names}))
"""Each moved module by its name in the flat `domain` of before"""

EXPORTS = frozenset({"Clause", "ShipmillError", "Hub", "RepoReads", "ItemSource", "VerdictStore"})
"""What `domain/__init__.py` exports (S-166-10)"""


def test_s170_4_each_module_of_section_1_is_in_its_area_under_its_name() -> None:
    """S-170-4: each module of section 1's table is in its area under its own name, save
    `measures.py`, which is `domain/measures/weekly.py`; the base is `BASE`"""
    assert set(SECTION_1) == set(AREAS)
    assert sum(len(names) for names in SECTION_1.values()) + len(BASE) == 67
    for area, names in MOVED.items():
        for name in names:
            assert (SRC / "domain" / area / f"{name}.py").is_file(), f"{area}/{name}"
    for name in BASE:
        assert (SRC / "domain" / f"{name}.py").is_file(), name


def test_s170_4_the_architecture_page_names_the_base_the_areas_and_helper_packages() -> None:
    """S-170-4: section 2 of `docs/v2-architecture.md` names the base, the five areas and
    `commands/_<owner>/`"""
    page = (DOCS / "v2-architecture.md").read_text(encoding="utf-8")
    section = page.split("\n## 2. ", 1)[1].split("\n## 3. ", 1)[0]
    for name in BASE:
        assert f"`{name}`" in section, name
    for area in AREAS:
        assert f"`domain/{area}/`" in section, area
    assert "`commands/_<owner>/`" in section


@pytest.mark.parametrize("name", OLD_NAMES)
def test_s170_3_a_moved_module_at_its_old_path_is_not_found(name: str) -> None:
    """S-170-3: importing a moved module at its old path, such as `shipmill.domain.codec` or
    `shipmill.domain.item`, raises `ModuleNotFoundError`: no module is left there to re-export"""
    assert not (SRC / "domain" / f"{name}.py").exists()
    if name == "measures":  # the area's package now; the old module's names are gone from it
        assert not hasattr(importlib.import_module("shipmill.domain.measures"), "measures")
        with pytest.raises(ModuleNotFoundError):
            importlib.import_module("shipmill.domain.measures.measures")
        return
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module(f"shipmill.domain.{name}")


def test_s170_3_marker_text_re_exports_the_codec_at_its_new_path() -> None:
    """S-170-3: `marker_text.py` re-exports `domain.marks.codec`: each name it imports comes from
    that module and is the codec's own object"""
    path = Path(inspect.getfile(marker_text))
    taken = [imp for imp in imports(SRC, path) if imp.target.startswith("shipmill.domain")]
    assert taken and {imp.target for imp in taken} == {"shipmill.domain.marks.codec"}
    for imp in taken:
        for name in imp.names:
            assert getattr(marker_text, name) is getattr(codec, name), name


def test_s170_3_domain_exports_the_six_names_it_exported() -> None:
    """S-170-3: `domain/__init__.py` exports the six names it exported before, now from their
    areas, and imports nothing else"""
    path = SRC / "domain" / "__init__.py"
    names = {name for imp in imports(SRC, path) for name in imp.names}
    assert names == EXPORTS
    for name in EXPORTS:
        assert getattr(domain, name).__module__.startswith("shipmill.domain."), name


def test_s170_8_the_weekly_measures_and_the_drift_series_are_measures_and_read_there() -> None:
    """S-170-8: `domain/measures/weekly.py` and `domain/measures/drift.py` hold the weekly measures
    and the drift series, and `script metrics`, `script trends`, `policy/trends.py` and
    `scripts/pr_gate.py` import them there"""
    weekly = importlib.import_module("shipmill.domain.measures.weekly")
    drift = importlib.import_module("shipmill.domain.measures.drift")
    assert weekly.Measure.__module__ == "shipmill.domain.measures.weekly"
    assert drift.Series.__module__ == "shipmill.domain.measures.drift"
    readers = {
        "commands/script_metrics.py": {"shipmill.domain.measures.weekly"},
        "commands/script_trends.py": {"shipmill.domain.measures.weekly", "shipmill.domain.measures.drift"},
        "policy/trends.py": {"shipmill.domain.measures.drift"},
        "scripts/pr_gate.py": {"shipmill.domain.measures.weekly"},
    }
    for rel, wanted in readers.items():
        taken = {imp.target for imp in imports(SRC, SRC / rel)}
        taken |= {
            f"{imp.target}.{name}"
            for imp in imports(SRC, SRC / rel)
            if imp.target == "shipmill.domain.measures"
            for name in imp.names
        }
        assert wanted <= taken, rel
