"""Spec 166 build 3 (#3269): `domain/` concepts, part one. The item, its facts and changes, kind,
label, holder, state, step, link, the walk, the read path and the verdicts are lifted from
`model.py` into `domain/`; `Clause` from `start.py` (M-4); `triage_states` with `StageKind`; the
`Hub` base (O-4) and `RepoReads` (S-5) are declared; `app_of` and the `text-wait` label's name are
the domain's (S-3). Each old module imports each moved name back, as the same object"""

import ast
import datetime as dt
import importlib
import typing

import pytest

from shipmill import autonomy, domain, item_list, label_registry, model, readings, start, triage_states
from shipmill.domain import author, clause, hub, label, repo_reads, source, stage, verdict
from shipmill.domain import triage_states as domain_triage_states

from .test_v2_imports import SRC, imports, under, v2_files

LIFTED = {
    "holder": ("Holder", "Who", "Condition", "GOAL_HOLDER", "HEAD_HOLDER", "PRECEDENCE", "LINES", "placed", "carrier"),
    "step": ("Step",),
    "kind": ("Kind",),
    "label": ("LabelName", "Labels"),
    "link": ("LinkKind",),
    "item": ("ItemFacts", "TextFacts", "Remark", "PullFacts", "LinkedPull", "Rollup", "Closed", "Waiter", "Item"),
    "change": ("Commented", "Labelled", "Linked", "Unlinked", "Change", "CHANGES", "apply_change", "created_facts"),
    "source": ("ItemSource", "ItemWrites", "Known", "Unread", "AS_IS"),
    "state": ("Triaged", "Rules", "PullRow", "WAITING", "waiting_holder", "prose_rule", "Handed", "UNREAD"),
    "walk": ("Walk", "ClauseHold", "Reading", "Placement", "chain", "next_of", "WalkReading", "GateRecord", "derive"),
    "verdict": ("VerdictKey", "StoredVerdict", "StoredRefusal", "BaseHead", "VerdictStore", "VERDICT_WORDS"),
}


def test_s166_10_clause_hub_item_source_repo_reads_and_verdict_store_are_declared_in_domain() -> None:
    """S-166-10: `Clause`, the `Hub` base, `ItemSource`, `RepoReads` and `VerdictStore` are
    declared in `domain/` and exported by it; `model` imports back the ones it named"""
    declared = {
        "Clause": clause,
        "Hub": hub,
        "ItemSource": source,
        "RepoReads": repo_reads,
        "VerdictStore": verdict,
    }
    for name, module in declared.items():
        found = getattr(domain, name)
        assert found is getattr(module, name), name
        assert found.__module__ == module.__name__, name
        tree = ast.parse((SRC / "domain" / f"{module.__name__.rpartition('.')[2]}.py").read_text(encoding="utf-8"))
        assert name in {n.name for n in tree.body if isinstance(n, ast.ClassDef)}, name
    for name in ("Hub", "ItemSource", "RepoReads", "VerdictStore"):
        assert getattr(getattr(domain, name), "_is_protocol", False), name
    assert model.ItemSource is domain.ItemSource and model.VerdictStore is domain.VerdictStore


def test_s166_10_start_imports_clause_from_domain() -> None:
    """S-166-10 (M-4): `start.py` declares no `Clause` and imports it from `domain`; the model
    names it with no type-only import of `start`, so `ClauseHold`'s annotations resolve"""
    tree = ast.parse((SRC / "start.py").read_text(encoding="utf-8"))
    assert "Clause" not in {n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}
    found = {imp.target for imp in imports(SRC, SRC / "start.py") if "Clause" in imp.names}
    assert found == {"shipmill.domain.clause"}
    assert start.Clause is domain.Clause
    assert [c.value for c in domain.Clause] == [
        "blocker",
        "spec",
        "revert",
        "veto",
        "stack",
        "claim",
        "wip",
        "questions",
        "hold",
        "found",  # spec 165 (S-165-6): last
    ]
    model_imports = {imp.target for imp in imports(SRC, SRC / "model.py")}
    assert "shipmill.start" not in model_imports
    assert typing.get_type_hints(model.ClauseHold)["clause"] is domain.Clause


def test_s166_10_the_hub_base_declares_the_repo_a_write_touches() -> None:
    """S-166-10 (O-4): `domain.Hub` is the base protocol of a write's hub, declaring the repo it
    writes to; a family's narrower hub that names its repo satisfies it"""
    assert isinstance(domain.Hub.__dict__["repo"], property)
    members = {n for n in vars(domain.Hub) if not n.startswith("_")}
    assert members == {"repo"}

    class Writes:
        @property
        def repo(self) -> str:
            return "acme/app"

    def touched(written: domain.Hub) -> str:
        return written.repo

    assert touched(Writes()) == "acme/app"


@pytest.mark.parametrize("name", ["tags", "compare", "direction_history", "decided", "direction", "viewer", "app"])
def test_s166_10_repo_reads_declares_each_repo_read_with_its_freshness(name: str) -> None:
    """S-166-10 (S-5): `domain.RepoReads` declares the rules' repo reads, the tags, a compare, the
    direction's history, the decided pull requests, the direction and the two logins, each taking
    its freshness `max_age` as a keyword"""
    method = getattr(domain.RepoReads, name)
    hints = typing.get_type_hints(method)
    assert hints["max_age"] is dt.timedelta
    code = method.__code__
    keywords = code.co_varnames[code.co_argcount : code.co_argcount + code.co_kwonlyargcount]
    assert keywords == ("max_age",)


def test_s166_10_repo_reads_has_no_other_read() -> None:
    """S-166-10 (S-5): the protocol's reads are the seven S-5 names, and none more"""
    members = {n for n in vars(domain.RepoReads) if not n.startswith("_")}
    assert members == {"tags", "compare", "direction_history", "decided", "direction", "viewer", "app"}


@pytest.mark.parametrize(("module", "name"), [(m, n) for m, names in LIFTED.items() for n in names])
def test_s166_10_each_part_one_concept_is_lifted_and_imported_back(module: str, name: str) -> None:
    """S-166-10, spec 166 section 2: each concept of part one is declared in its `domain` module,
    and `model` imports it back as the same object, so no importer changes"""
    lifted = importlib.import_module(f"shipmill.domain.{module}")
    assert getattr(model, name) is getattr(lifted, name)
    tree = ast.parse((SRC / "model.py").read_text(encoding="utf-8"))
    declared = {n.name for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef))}
    assigned = {t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    assert name not in declared | assigned


@pytest.mark.parametrize(
    "name",
    ["HOLDERS", "STEPS", "State", "parse", "states", "ISSUE_BUCKETS", "OPEN_BUCKET", "bucket_of"]
    + ["issue_bucket", "STEP_STAGE", "stage_of"],
)
def test_s166_10_triage_states_is_the_domains(name: str) -> None:
    """S-166-10, spec 166 section 1: `triage_states` is lifted into `domain` with `StageKind`;
    the old module imports each name back"""
    assert getattr(triage_states, name) is getattr(domain_triage_states, name)


def test_s166_10_triage_states_reads_the_table_as_before() -> None:
    """S-166-10: the lifted table reads every row as before, its stages `autonomy`'s `StageKind`"""
    assert autonomy.StageKind is stage.StageKind
    assert triage_states.STEP_STAGE[model.Step.BUILD] is stage.StageKind.FIX
    loaded = triage_states.states()
    assert loaded and all(isinstance(s.holder, model.Holder) for s in loaded.values())
    assert triage_states.stage_of("NEEDS_PR") is autonomy.StageKind.FIX
    assert triage_states.issue_bucket("NO_SUCH_STATE") == "open"


def test_s166_10_only_triage_states_reads_an_old_module_from_domain() -> None:
    """S-166-10, spec 166 section 3: of `domain`, only `triage_states` imports the old tree, and
    only `item_rules` and `state.triage`, the two `ALLOWED` entries 4.1 removes; and, since
    S-169-28, the watch's row imports the start record's types, until they move too"""
    found = set()
    for path in v2_files(SRC):
        for imp in imports(SRC, path):
            outside = under(imp.target, ("shipmill",)) and not under(imp.target, ("shipmill.domain",))
            if imp.module.startswith("shipmill.domain") and outside:
                found.add((imp.module, imp.target))
    assert found == {
        ("shipmill.domain.triage_states", "shipmill.item_rules"),
        ("shipmill.domain.triage_states", "shipmill.state"),
        ("shipmill.domain.watch_row", "shipmill.start"),
    }


@pytest.mark.parametrize(
    ("login", "app"),
    [("shipmill[bot]", "shipmill[bot]"), ("Shipmill[BOT]", "Shipmill[BOT]"), ("alice", None), (None, None)],
)
def test_s166_11_app_of_is_a_login_rule_of_domain(login: str | None, app: str | None) -> None:
    """S-166-11 (S-3): `readings.app_of`, the login rule that tells the App's login from a
    person's, is `domain.author`'s; `readings` imports it back, and it reads as before"""
    assert readings.app_of is author.app_of
    assert author.app_of(login) == app
    assert readings.person_of(login) == (None if app is not None else login)
    tree = ast.parse((SRC / "readings.py").read_text(encoding="utf-8"))
    assert "app_of" not in {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}


def test_s166_11_the_text_wait_labels_name_is_domains() -> None:
    """S-166-11 (S-3): the `text-wait` label's name is `domain.label`'s; `label_registry` imports
    it back, and its record and every reader name it as before"""
    assert label.TEXT_WAIT == "text-wait"
    assert label_registry.TEXT_WAIT is label.TEXT_WAIT
    assert item_list.TEXT_WAIT is label.TEXT_WAIT
    assert label_registry.REGISTRY.by_name("Text-Wait").identity == model.LabelName(label.TEXT_WAIT)
    tree = ast.parse((SRC / "label_registry.py").read_text(encoding="utf-8"))
    assigned = {t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    assert "TEXT_WAIT" not in assigned
