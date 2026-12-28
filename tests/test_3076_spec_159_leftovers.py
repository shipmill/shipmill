"""#3076: the leftovers of #3009's review (spec 159, the verdict store), one test per point: the
Verification's draft sentence (N-2), a failed release job on the base's head (N-1), errors read as
no verdict (F-5), the old "none stored" line (F-6), --tool stored as typed (F-7), and the watch's
Window.due on model.queued (spec 159's clock section)"""

import ast
import datetime as dt
import io
import os
import sqlite3
import subprocess
from pathlib import Path
from typing import Any

import pytest

import shipmill
from shipmill.commands.item_read import verdict_inputs
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import verdict as items_verdict
from shipmill.domain.items.item import Rollup
from shipmill.domain.items.verdict import BaseHead
from shipmill.domain.items.walk import GateRecord
from shipmill.ops import item_answer
from shipmill.store import verdict_row
from shipmill.store.answers import ANSWER_AGE
from shipmill.store.cache import Cache
from shipmill.store.files import NAME

from . import answer_shown
from . import gate_command as gate
from . import test_pr_gate as pg
from . import watch_out as watch
from .test_s158_item_cache import LOCAL, Clock, Forge, pull
from .test_s158_items_show import NOW, S149_3, Store
from .test_s159_verdict_store import (
    BASE40,
    PULL_REF,
    REPO,
    RULES,
    UPDATED,
    Kept,
    inputs,
    keyed,
    person,
    pull_key,
    stored_ready,
)

ROOT = Path(shipmill.__file__).parent.parent.parent
SRC = ROOT / "src" / "shipmill"
SHA7 = "a" * 7  # pull(9)'s head, as NOT_JUDGED names it


def judged(
    tmp_path: Path,
    work: Path | None,
    *args: str,
    store: items_verdict.VerdictStore,
    base: dict[str, Any] | None = None,
    thread: dict[str, Any] | None = None,
) -> subprocess.CompletedProcess[str]:
    """pr_gate.py in process on #7, a person's pull request, as test_s159_verdict_store's run runs
    it, with the base's check runs and workflow runs given whole"""
    tmp_path.mkdir(parents=True, exist_ok=True)
    fake: dict[str, Any] = {
        "7": {"updatedAt": UPDATED, **person()},
        "repo": REPO,
        "issues": {},
        "base": {"sha": BASE40, "statuses": [], "check_runs": [pg.base_run("success")], "runs": {}, **(base or {})},
        "threads": {"7": thread or keyed()},
        "permissions": {},
        "reviews": {"7": [pg.APPROVED]},
        "holds": [],
        "deployments": {},
        "incidents": {},
        "behind": {},
        "gained": {},
    }
    fakes = tmp_path / "fakes"
    fakes.mkdir(exist_ok=True)
    env = {
        **os.environ,
        "PATH": os.pathsep.join([str(fakes), "/usr/bin", "/bin"]),
        "GIT_CEILING_DIRECTORIES": str(tmp_path),
    }
    where = ["--checkout", str(work)] if work is not None else []
    cwd = work if work is not None else tmp_path / "outside"
    cwd.mkdir(exist_ok=True)
    argv = ["7", *where, *args]
    out, err = io.StringIO(), io.StringIO()
    execute = pg.in_process(fake, tmp_path / "gh-calls", env, cwd)
    with pg.environ(env):
        code = gate.main(argv, execute=execute, cwd=str(cwd), out=out, err=err, store=store)
    return subprocess.CompletedProcess(argv, code, out.getvalue(), err.getvalue())


# -- N-2: the Verification says why a draft's or a closed pull request's verdict isn't stored -------


def test_3076_n2_the_verification_names_the_reads_a_draft_or_closed_pr_skips() -> None:
    text = (ROOT / "docs" / "specs" / "159-verdict-store.md").read_text(encoding="utf-8")
    found = " ".join(text.split("## Verification", 1)[1].split())
    assert "which gives no `updatedAt`" not in found
    assert "A draft or closed pull request is judged with no thread read and no base read" in found


# -- N-1: a failed release job on the base's head no longer costs the base's verdicts their store --


RELEASE_RED = {"check_runs": [pg.base_run("failure")], "runs": {"900": pg.workflow_run(900)}}


def test_3076_n1_a_failed_release_job_on_the_base_head_keeps_the_verdict(tmp_path: Path) -> None:
    """GitHub's rollup of the base head counts the failed release job, which pr_gate.py leaves out
    of the base's checks (#1485): the key names the rollup GitHub gives, read whole"""
    work = pg.checkout(tmp_path, {".github/shipmill.toml": pg.RELEASE_CONFIG})
    store = Kept()
    proc = judged(tmp_path, work, store=store, base=RELEASE_RED, thread=keyed(base_rollup="FAILURE"))
    assert proc.returncode == gate.READY, proc.stdout + proc.stderr
    assert [(k.base, v.word) for _, k, v in store.puts] == [(BaseHead("main", BASE40, Rollup.FAILURE), "READY")]


def test_3076_n1_a_base_rollup_disagreeing_with_its_checks_still_keeps_nothing(tmp_path: Path) -> None:
    """Fail-closed for anything else: the thread read saw the base green, the base checks' read
    saw a job failed, release or not"""
    work = pg.checkout(tmp_path, {".github/shipmill.toml": pg.RELEASE_CONFIG})
    store = Kept()
    proc = judged(tmp_path, work, store=store, base=RELEASE_RED, thread=keyed(base_rollup="SUCCESS"))
    assert proc.returncode == gate.READY and store.puts == []


# -- F-5: an error is said, never read as "no verdict" ----------------------------------------------


def test_3076_f5_a_key_that_is_no_json_object_is_refused_not_read_as_another_schema() -> None:
    row = {"pull": f"{REPO}#7", "key": "{not json"}
    for read in (verdict_row.schema_of, verdict_row.threads):
        with pytest.raises(ShipmillError, match=f"{REPO}#7"):
            read(row)
    with pytest.raises(ShipmillError, match=f"{REPO}#7"):
        verdict_row.matching({**row, "key": "[1]"}, pull_key())


def test_3076_f5_a_corrupt_row_names_what_failed_in_verdict_error(tmp_path: Path) -> None:
    forge = Forge()
    forge.put(pull(9))
    cache = Cache(tmp_path / "shipmill", forge, Clock(NOW), listed_mounts=LOCAL)
    try:
        cache.put(PULL_REF, pull_key(), stored_ready())
        db = sqlite3.connect(tmp_path / "shipmill" / NAME)
        db.execute("UPDATE verdicts SET key = ?", ("{not json",))
        db.commit()
        db.close()
        shown = answer_shown.show(
            cache, PULL_REF, GateRecord(), S149_3, NOW, dt.timedelta(days=1), verdicts=inputs(cache)
        )
    finally:
        cache.close()
    prefix = f"unread at {SHA7}: the verdict store's row acme/widget#9 holds a key that is no JSON object"
    assert shown.verdict is None and (shown.verdict_error or "").startswith(prefix), shown.verdict_error


def test_3076_f5_a_base_read_that_failed_says_so(clone: Path, tmp_path: Path) -> None:
    """`verdict_inputs`' base read refuses with GitHub's failure, and the answer's verdict_error
    names it rather than the gate not having judged it"""

    def graphql(query: str, variables: Any) -> dict[str, Any]:
        raise ShipmillError("gh api graphql failed: HTTP 502")

    forge = Forge()
    forge.put(pull(9))
    unlisted = Cache(tmp_path / "unlisted", Forge(), Clock(NOW), listed_mounts=LOCAL)  # no list read: one base read
    cache = Cache(tmp_path / "shipmill", forge, Clock(NOW), listed_mounts=LOCAL)
    try:
        built = verdict_inputs(clone, unlisted, None, True, graphql, source=lambda: False)
        with pytest.raises(ShipmillError, match="HTTP 502"):
            built.base(PULL_REF, "main")
        store = Kept()
        store.put(PULL_REF, pull_key(), stored_ready())
        failing = item_answer.VerdictInputs(store, built.base, built.policy, RULES, (), built.window)
        found = item_answer.answer(
            cache,
            PULL_REF,
            GateRecord(),
            S149_3,
            NOW,
            dt.timedelta(days=1),
            start_of=lambda derivation: lambda facts: None,
            listed=cache.refresh,
            later=ANSWER_AGE,
            open_age=dt.timedelta(days=1),
            verdicts=failing,
        )
    finally:
        cache.close()
        unlisted.close()
    detail = found.detail  # spec 162 (D-213): the root's detail carries the verdict and why none
    assert detail.verdict is None
    assert detail.verdict_error is not None and detail.verdict_error.startswith(f"unread at {SHA7}: ")
    assert "main" in detail.verdict_error and "HTTP 502" in detail.verdict_error


def test_3076_f5_a_time_that_doesnt_parse_is_refused() -> None:
    assert item_answer.moment_of(None) is None
    assert item_answer.moment_of("2026-12-15T09:00:00+00:00") == dt.datetime(2026, 12, 15, 9, tzinfo=dt.UTC)
    with pytest.raises(ShipmillError, match="'yesterday'"):
        item_answer.moment_of("yesterday")


@pytest.fixture
def clone(tmp_path: Path) -> Path:
    from .test_s158_item_cache import GIT_ENV

    found = tmp_path / "clone"
    subprocess.run(["git", "init", "-q", str(found)], check=True)
    subprocess.run(["git", "-C", str(found), "commit", "-q", "--allow-empty", "-m", "x"], check=True, env=GIT_ENV)
    subprocess.run(
        ["git", "-C", str(found), "remote", "add", "origin", "https://github.com/acme/widget.git"], check=True
    )
    return found


# -- F-6: the old "none stored" line is gone ------------------------------------------------------


def test_3076_f6_no_none_stored_line_beside_spec_159s() -> None:
    assert not hasattr(item_answer, "NONE_STORED")
    shown = answer_shown.show(
        Store([pull(9)]), PULL_REF, GateRecord(), S149_3, NOW, dt.timedelta(days=1), verdicts=inputs(Kept())
    )
    assert shown.verdict is None and shown.verdict_error == f"not judged at {SHA7}: the gate hasn't judged it yet"


# -- F-7: --tool is kept in one normal form --------------------------------------------------------


@pytest.mark.parametrize(
    ("typed", "normal"),
    [
        ("shipmill==0.342.0", "shipmill==0.342.0"),
        (" Shipmill == 0.342.0 ", "shipmill==0.342.0"),
        ("SHIPMILL==0.342.0", "shipmill==0.342.0"),
        ("shipmill@0.342.0", "shipmill==0.342.0"),
        ("shipmill@latest", "shipmill@latest"),
        ("git+https://github.com/shipmill/shipmill@v0", "git+https://github.com/shipmill/shipmill@v0"),
        ("dist/../dist/shipmill.whl", os.path.abspath("dist/shipmill.whl")),
        ("./", os.path.abspath(".")),
    ],
)
def test_3076_f7_tool_is_keyed_in_its_normal_form(tmp_path: Path, typed: str, normal: str) -> None:
    store = Kept()
    judged(tmp_path, None, "--tool", typed, store=store)
    [(_, found, _)] = store.puts
    assert found.args == ("--tool", normal)
    assert found.rules[1] == f"uvx --from {normal} shipmill"


def test_3076_f7_a_row_keyed_by_the_old_spelling_just_misses(tmp_path: Path) -> None:
    store = Kept()
    judged(tmp_path, None, "--tool", "Shipmill == 0.342.0", store=store)
    [(pulled, found, verdict)] = store.puts
    typed = items_verdict.VerdictKey(
        found.pull,
        found.head,
        found.checks,
        found.updated,
        found.threads,
        found.base,
        found.policy,
        (found.rules[0], "uvx --from Shipmill == 0.342.0 shipmill"),
        ("--tool", "Shipmill == 0.342.0"),
    )
    old = Kept()
    old.put(pulled, typed, verdict)
    assert old.get(pulled, found) is None and old.get(pulled, typed) == verdict


# -- the clock: the watch's Window.due is model.queued, on the watch's own clock (#2089) -------------


def test_s159_17_the_watchs_window_due_calls_model_queued() -> None:
    tree = ast.parse((SRC / "domain" / "gate" / "watch_landing.py").read_text(encoding="utf-8"))
    window = next(n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == "Window")
    due = next(n for n in window.body if isinstance(n, ast.FunctionDef) and n.name == "due")
    assert "queued" in {ast.unparse(c.func) for c in ast.walk(due) if isinstance(c, ast.Call)}


AT = dt.datetime(2026, 10, 27, 12, 0, tzinfo=dt.UTC)


@pytest.mark.parametrize("open_", [True, False])
@pytest.mark.parametrize("spacing", [0, 30])
@pytest.mark.parametrize(
    "last", [None, AT - dt.timedelta(minutes=45), AT - dt.timedelta(minutes=30), AT - dt.timedelta(minutes=10)]
)
@pytest.mark.parametrize(
    "printed", [AT - dt.timedelta(hours=1), AT, AT + dt.timedelta(seconds=1), AT + dt.timedelta(minutes=20)]
)
def test_s159_17_the_watchs_window_due_gives_what_it_gave(
    open_: bool, spacing: int, last: dt.datetime | None, printed: dt.datetime
) -> None:
    """The output doesn't change: open, and no held merge, no spacing, or the last held merge plus
    the spacing at now or earlier, whatever next_merge `shipmill window` printed on its own clock"""
    window = watch.Window("UTC", open_, None, printed, last, spacing)
    before = open_ and (last is None or spacing == 0 or last + dt.timedelta(minutes=spacing) <= AT)
    assert window.due(AT) is before
