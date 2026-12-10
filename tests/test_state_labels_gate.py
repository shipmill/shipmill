"""Spec 117: a gate tick sets the state labels after its decision, on a sweep tick since spec
123; the moves set none since spec 131 (tests/test_read_facts.py)"""

import datetime as dt
import json
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pytest

from shipmill import label_reconcile
from shipmill.cli import _gate_writes, _GhHub, _GhPath, _GhReaders, _tick_labels
from shipmill.errors import ReleaseError
from shipmill.gate import Action, Decision, failing, state_dir
from shipmill.github_budget import PRIORITY_ENV
from shipmill.gitrepo import Git
from shipmill.label_reconcile import LABELS, Record, Run, load, save
from shipmill.walk import CONNECTIONS, Changes, change_query

from .test_app_gh import Host
from .test_gate import FakeClaude
from .test_gate_walk import INCIDENT, NOW, Source, cfg, changed, graphql_answer, pull, tick
from .test_gate_walk import checkout as checkout
from .test_moves import host as host
from .test_state_labels import WANTED, Gh, Reads
from .test_state_labels import checkout as labels_checkout
from .test_status_picture import REPO as PICTURE
from .test_status_picture import host as login

T1 = dt.datetime(2026, 10, 27, 11, 50, tzinfo=dt.UTC)
T2 = dt.datetime(2026, 10, 27, 11, 55, tzinfo=dt.UTC)
T3 = dt.datetime(2026, 10, 27, 12, 5, tzinfo=dt.UTC)
MOVED = "romamo/demo"  # the repo of the moves' checkout


@dataclass
class Stamped(Source):
    """A state read whose change check lists these items as updated, each with its updatedAt"""

    stamps: dict[int, dt.datetime] = field(default_factory=dict)

    def changes(self, since: dt.datetime | None) -> Changes:
        found = super().changes(since)
        return replace(found, updated=tuple(sorted(self.stamps)), stamps=dict(self.stamps))


@dataclass
class Labels:
    """The reconcile's GitHub calls: how often it was asked to set every open item, the items it
    says it wrote on, and each written item's updatedAt after the write"""

    stamps: dict[int, dt.datetime] = field(default_factory=dict)
    wrote: tuple[int, ...] = ()
    fail: str | None = None
    asked: int = 0
    read: list[tuple[int, ...]] = field(default_factory=list)

    def set(self) -> tuple[int, ...]:
        self.asked += 1
        if self.fail is not None:
            raise ReleaseError(self.fail)
        return self.wrote

    def updated(self, numbers: Sequence[int]) -> Mapping[int, dt.datetime]:
        self.read.append(tuple(numbers))
        return {n: self.stamps[n] for n in numbers}


def recorded(git: Git) -> dict[str, Any]:
    found: dict[str, Any] = json.loads((state_dir(git) / LABELS).read_text(encoding="utf-8"))
    return found


# -- the change check


def test_s117_16_the_change_check_reads_each_updated_issues_updated_at_in_its_one_query() -> None:
    assert CONNECTIONS["updated"][1].startswith("number updatedAt ")
    assert "updated: issues(" in change_query(tuple(CONNECTIONS)) and change_query(("updated",)).count("query(") == 1
    found = changed(graphql_answer(pulls=[pull(3, updated="2026-10-27T12:30:00Z"), pull(5)], updated=[12]))
    # the open pull request updated before the cursor (#5, 09:00) is no updated item
    assert found.stamps == {
        3: dt.datetime(2026, 10, 27, 12, 30, tzinfo=dt.UTC),
        12: dt.datetime(2026, 10, 27, 12, 10, tzinfo=dt.UTC),
    }
    assert found.updated == tuple(sorted(found.stamps))


def test_s117_16_an_updated_issue_without_its_updated_at_is_refused() -> None:
    answer = graphql_answer(updated=[12])
    del answer["data"]["repository"]["updated"]["nodes"][0]["updatedAt"]
    with pytest.raises(ValueError, match="#12's updatedAt must be a timestamp string"):
        changed(answer)


@pytest.mark.parametrize("label", ["holder:agent", "step:land", "zone:release-policy"])
def test_s117_22_a_state_label_on_a_pull_request_is_no_change_of_the_signature(label: str) -> None:
    def labelled(*names: str) -> str:
        found = pull(3)
        found["labels"] = {"nodes": [{"name": name} for name in names]}
        return changed(graphql_answer(pulls=[found])).signature

    assert labelled(label) == labelled()
    assert labelled("shipmill-ready", label) == labelled("shipmill-ready")
    assert labelled("shipmill-ready") != labelled()  # any other label still moves it


# -- the tick's reconcile


def test_s117_17_a_reconcile_that_fails_leaves_the_decision_and_the_exit_code(
    checkout: Git, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def ticked(git: Git, labels: Labels | None) -> Decision:
        source = Stamped({1: [INCIDENT]}, stamps={12: T1})  # a first tick sweeps
        return tick(git, source, agents=cfg(state_labels=True), claude=FakeClaude(), labels=labels)

    other = tmp_path / "other"
    other.mkdir()
    subprocess.run(["git", "init", "-q", str(other)], check=True)
    Git(other).run("remote", "add", "origin", "https://github.com/romamo/demo.git")
    without = ticked(Git(other), None)
    capsys.readouterr()
    failed = ticked(checkout, Labels(fail="gh api for the open items' labels failed (exit 75)\nand more"))
    assert replace(failed, labels=None) == without  # the decision as it would be without it
    assert not failing(failed) and failed.action is Action.LAUNCH  # so the tick's exit code is 0 still
    error = "gh api for the open items' labels failed (exit 75)"
    assert failed.labels == Run((), 0, error)
    assert capsys.readouterr().err.splitlines() == [
        f"shipmill: the tick stands, but its state labels weren't set: {error}"
    ]
    assert recorded(checkout) == {"at": NOW.isoformat(), "changed": 0, "error": error, "written": {}}


def test_s117_17_the_reconciles_reads_run_at_the_report_priority(tmp_path: Path, host: Host) -> None:
    root = labels_checkout(tmp_path)
    reads, gh = Reads(), Gh()
    envs: list[Mapping[str, str] | None] = []

    def run(cmd: list[str], env: Mapping[str, str] | None) -> subprocess.CompletedProcess[str]:
        envs.append(env)
        if cmd[:3] == ["gh", "api", "graphql"] and "issueOrPullRequest" in cmd[4]:
            node = {"updatedAt": "2026-10-27T12:05:00Z"}
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"data": {"repository": {"i4": node}}}), "")
        return reads(cmd)

    def unused(*args: object) -> Any:
        raise AssertionError("the reconcile reads nothing through this")

    readers = _GhReaders(unused, unused, unused, gh, unused, host.home, unused, unused)  # type: ignore[arg-type]
    path = _GhPath(_GhHub(unused, unused, unused), host.env(), host.home, readers)  # type: ignore[arg-type]
    token = {"GH_TOKEN": "read-token", "PATH": "/shims:/bin"}
    labeller = _tick_labels(root, PICTURE, path, lambda: token, NOW, run=run, login=login)
    assert labeller.set() == (4, 9)  # every open item whose labels differ
    assert labeller.updated([4]) == {4: T3}
    assert envs and all(env is not None and env[PRIORITY_ENV] == "report" for env in envs)
    assert all(env is not None and env["GH_TOKEN"] == "read-token" for env in envs)  # as the tick reads
    # the writes go the way `shipmill labels` writes them
    assert [c for c in gh.writes if f"repos/{PICTURE}/issues/4/labels" in c][0][-4:] == [
        "-f",
        f"labels[]={WANTED[4][0]}",
        "-f",
        f"labels[]={WANTED[4][1]}",
    ]


def test_s117_17_a_gates_app_key_is_the_key_its_label_writes_use(tmp_path: Path) -> None:
    def unused(*args: object) -> Any:
        raise AssertionError("unused")

    readers = _GhReaders(unused, unused, unused, unused, unused, tmp_path, unused, unused)  # type: ignore[arg-type]
    path = _GhPath(_GhHub(unused, unused, unused), {"PATH": "/bin"}, tmp_path, readers)  # type: ignore[arg-type]
    assert _gate_writes(path, None) is path
    assert _gate_writes(path, tmp_path / "app.pem").environ["SHIPMILL_APP_KEY"] == str(tmp_path / "app.pem")


# -- the record


def test_s123_8_labels_json_round_trips_and_a_malformed_one_fails(tmp_path: Path) -> None:
    path = tmp_path / LABELS
    assert load(path) is None
    record = Record(NOW, 2, None, {12: T3, 3: T2})
    save(path, record)
    assert load(path) == record and set(json.loads(path.read_text(encoding="utf-8"))) == label_reconcile.KEYS
    for text in ('{"at": 1}', '{"at": "x", "changed": 1, "error": null, "written": {}}', "[]", "{"):
        path.write_text(text, encoding="utf-8")
        with pytest.raises(ReleaseError, match="is malformed"):
            load(path)
    with pytest.raises(ValueError, match="must not be negative"):
        Record(NOW, -1, None, {})
