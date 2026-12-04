"""Spec 117: a gate tick sets the state labels of the items somebody changed, after its decision,
and the moves that read `status --item` set their item's"""

import datetime as dt
import json
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pytest

from shipmill import label_reconcile, state_labels
from shipmill.cli import _RELAYS, _gate_writes, _GhHub, _GhPath, _GhReaders, _tick_labels
from shipmill.errors import ReleaseError
from shipmill.gate import Action, Decision, failing, state_dir
from shipmill.github_budget import PRIORITY_ENV
from shipmill.gitrepo import Git
from shipmill.label_reconcile import LABELS, Record, Run, due, load, save, step
from shipmill.moves import placed
from shipmill.walk import CONNECTIONS, Changes, change_query

from .test_app_gh import Host
from .test_app_gh import checkout as move_checkout
from .test_gate import FakeClaude
from .test_gate_walk import INCIDENT, LATER, NOW, PRS, Source, cfg, changed, graphql_answer, pull, tick
from .test_gate_walk import checkout as checkout
from .test_moves import URL, FakeGh, ItemState, cli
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
    """The reconcile's GitHub calls: the items it was asked to set, the ones it says it wrote on
    (wrote; None: every one asked), and each written item's updatedAt after the write"""

    stamps: dict[int, dt.datetime] = field(default_factory=dict)
    wrote: tuple[int, ...] | None = None
    fail: str | None = None
    asked: list[tuple[int, ...]] = field(default_factory=list)
    read: list[tuple[int, ...]] = field(default_factory=list)

    def set(self, numbers: Sequence[int]) -> tuple[int, ...]:
        self.asked.append(tuple(numbers))
        if self.fail is not None:
            raise ReleaseError(self.fail)
        return tuple(numbers) if self.wrote is None else self.wrote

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


def test_s117_16_a_tick_sets_labels_on_the_items_its_change_check_listed_and_no_other(checkout: Git) -> None:
    source = Stamped({1: [INCIDENT]}, stamps={12: T1, 3: T2})
    labels = Labels(stamps={3: T3, 12: T3})
    decision = tick(checkout, source, agents=cfg(state_labels=True), labels=labels)
    assert decision.action is Action.LAUNCH  # after its decision, whatever it is
    assert labels.asked == [(3, 12)] and labels.read == [(3, 12)]
    assert decision.labels == Run((3, 12), 2)
    assert recorded(checkout) == {
        "at": NOW.isoformat(),
        "changed": 2,
        "error": None,
        "written": {"3": T3.isoformat(), "12": T3.isoformat()},
    }


@pytest.mark.parametrize("why", ["lists none", "dry run", "no key", "no labeller"])
def test_s117_16_a_tick_that_lists_none_a_dry_run_and_one_without_the_key_reconcile_nothing(
    checkout: Git, why: str
) -> None:
    source = Stamped({1: [INCIDENT]}, stamps={} if why == "lists none" else {12: T1})
    labels = Labels(stamps={12: T3})
    flags: dict[str, Any] = {"labels": None if why == "no labeller" else labels}
    if why == "dry run":
        flags["dry_run"] = True
    decision = tick(checkout, source, agents=cfg(state_labels=why != "no key"), **flags)
    assert labels.asked == [] and labels.read == []  # none of the reconcile's reads
    assert not (state_dir(checkout) / LABELS).exists()
    assert decision.labels == (Run() if why == "lists none" else None)


def test_s117_16_a_tick_that_runs_no_change_check_leaves_labels_json_as_it_is(checkout: Git) -> None:
    kept = Record(T1, 1, None, {12: T3})
    save(state_dir(checkout) / LABELS, kept)
    # nothing listed: the step is given no change check's answer at all
    assert step(state_dir(checkout) / LABELS, None, (), Labels(), lambda: True, NOW, False) is None
    assert load(state_dir(checkout) / LABELS) == kept


def test_s117_17_a_reconcile_that_fails_leaves_the_decision_and_the_exit_code(
    checkout: Git, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def ticked(git: Git, labels: Labels | None) -> Decision:
        source = Stamped({1: [INCIDENT]}, stamps={12: T1})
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
    assert failed.labels == Run((12,), 0, error)
    assert capsys.readouterr().err.splitlines() == [
        f"shipmill: the tick stands, but its state labels weren't set: {error}"
    ]
    assert recorded(checkout) == {"at": NOW.isoformat(), "changed": 0, "error": error, "written": {}}


def test_s117_17_a_malformed_labels_json_is_the_runs_error_and_stays_for_a_person(checkout: Git) -> None:
    path = state_dir(checkout) / LABELS
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"at": 1}\n', encoding="utf-8")
    labels = Labels()
    found = step(path, {12: T1}, (), labels, lambda: True, NOW, False)
    assert found is not None and found.error is not None and "is malformed" in found.error
    assert labels.asked == [] and path.read_text(encoding="utf-8") == '{"at": 1}\n'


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
    assert labeller.set([4, 77]) == (4,)  # #77 is no longer open, so it is left out
    assert labeller.updated([4]) == {4: T3}
    assert envs and all(env is not None and env[PRIORITY_ENV] == "report" for env in envs)
    assert all(env is not None and env["GH_TOKEN"] == "read-token" for env in envs)  # as the tick reads
    # the writes go the way `shipmill labels --item 4` writes them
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


def test_s117_18_the_written_items_updated_at_is_recorded_and_a_later_tick_leaves_them_out(checkout: Git) -> None:
    source = Stamped({1: [INCIDENT]}, stamps={12: T1, 3: T2})
    labels = Labels(stamps={12: T3}, wrote=(12,))  # #3's labels matched: no write on it, no entry
    tick(checkout, source, agents=cfg(state_labels=True), labels=labels)
    assert labels.read == [(12,)]  # one query, for the written items alone
    assert recorded(checkout)["written"] == {"12": T3.isoformat()}
    (state_dir(checkout) / "gate.json").unlink()  # the session ended
    # the next change check lists #12 with the updatedAt the write left, and #3 unchanged since
    source.stamps = {12: T3, 3: T2}
    later = Labels(stamps={}, wrote=())
    tick(checkout, source, LATER, agents=cfg(state_labels=True), labels=later)
    assert later.asked == [(3,)]  # #12's only change since is the reconcile's own write
    assert recorded(checkout)["written"] == {"12": T3.isoformat()}


def test_s117_18_an_item_updated_again_is_set_and_written_keeps_only_the_listed_items(checkout: Git) -> None:
    path = state_dir(checkout) / LABELS
    save(path, Record(T1, 2, None, {12: T2, 40: T2}))
    newer = T3 + dt.timedelta(minutes=1)
    labels = Labels(stamps={12: newer})
    found = step(path, {12: T3}, (), labels, lambda: True, NOW, False)  # somebody wrote on #12 after the label
    assert found == Run((12,), 1) and labels.asked == [(12,)]
    assert load(path) == Record(NOW, 1, None, {12: newer})  # #40 is listed no more: its entry goes
    # a tick with nothing due still drops the entries of the items it no longer lists, reading nothing
    quiet = Labels()
    assert step(path, {7: T1}, (7,), quiet, lambda: True, LATER, False) == Run()
    assert quiet.asked == [] and load(path) == Record(NOW, 1, None, {})


def test_s117_18_due_leaves_out_the_handed_and_the_items_its_own_write_left() -> None:
    assert due({3: T1, 12: T2, 40: T3}, (3,), {12: T2, 40: T1}) == (40,)
    assert due({}, (), {12: T2}) == ()


def test_s117_21_the_reconcile_leaves_out_the_subjects_the_tick_handed_to_a_session(checkout: Git) -> None:
    source = Stamped({3: [PRS]}, stamps={3: T1, 12: T2})  # PRS_OPEN #3 is the item the tick hands
    labels = Labels(stamps={12: T3})
    decision = tick(checkout, source, agents=cfg(state_labels=True), labels=labels)
    assert decision.action is Action.LAUNCH and decision.work == (PRS,)
    assert labels.asked == [(12,)]  # the session writes on #3, and it comes back as updated
    assert recorded(checkout)["written"] == {"12": T3.isoformat()}


def test_s117_21_a_tick_that_hands_nothing_leaves_no_subject_out(checkout: Git) -> None:
    source = Stamped({3: [PRS]}, stamps={3: T1})
    claude = FakeClaude()
    tick(checkout, source, agents=cfg(state_labels=True), claude=claude)
    (state_dir(checkout) / "gate.json").unlink()
    labels = Labels(stamps={3: T3})
    # the same item, handed a quarter of an hour ago: this tick starts nothing, so #3 is set
    decision = tick(checkout, source, LATER, agents=cfg(state_labels=True), claude=claude, labels=labels)
    assert decision.action is Action.UNCHANGED and labels.asked == [(3,)]


# -- the gate's set of items, as `labels --item` sets them


def test_s117_16_the_gates_set_reads_no_facts_when_no_item_is_still_open() -> None:
    class Hub:
        def open_items(self) -> dict[int, state_labels.Open]:
            return {}

    def unread() -> Any:
        raise AssertionError("no item is open: the repo's facts aren't read")

    assert state_labels.reconcile([12], "o/r", unread, lambda n: None, Hub()) == ()  # type: ignore[arg-type]


# -- the moves


def item_json(labels: Sequence[str], kind: str = "issue") -> str:
    record = {
        "schema": 1,
        "repo": MOVED,
        "number": 7,
        "kind": kind,
        "url": f"https://github.com/{MOVED}/issues/7",
        "bucket": "active",
        "conditions": [{"reason": "2 of 3 parts open", "who": "agents", "clears": "the parts land"}],
        "holder": "agent",
        "labels": list(labels),
    }
    return json.dumps(record) + "\n"


@dataclass
class LabelGh(FakeGh):
    """FakeGh, plus the item's own labels read, the repo's labels, and the label writes"""

    carried: tuple[str, ...] = ()
    known: tuple[str, ...] = ()
    fail_write: bool = False

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        args = list(argv[1:])
        if args[:2] == ["api", "--paginate"] and args[2] == f"repos/{MOVED}/issues/7/labels?per_page=100":
            self.calls.append(args)
            return 0, "".join(f"{name}\n" for name in self.carried)
        if args[:2] == ["api", "--paginate"] and args[2] == f"repos/{MOVED}/labels?per_page=100":
            self.calls.append(args)
            return 0, "".join(f"{name}\n" for name in self.known)
        if args[:3] == ["api", "--silent", "-X"]:
            self.calls.append(args)
            return (1, "HTTP 502\n") if self.fail_write else (0, "")
        return super().__call__(argv, env)

    @property
    def label_calls(self) -> list[list[str]]:
        return [c for c in self.calls if c[:3] == ["api", "--silent", "-X"]]


KEY_ON = '[agents]\nprompt = "/t"\nidentity = "host"\nstate_labels = true\n'
KEY_OFF = '[agents]\nprompt = "/t"\nidentity = "host"\n'
GOALS = (
    "# Demo\n\n## Mission\n\nShip widgets.\n\n## Users\n\n- U-1: Buyers\n\n## Goals\n\n"
    "- G-6: Buyers can track a widget. Check: `track` names its van. By: 2026-12-31\n\n"
    "## Non-goals\n\n- N-1: Vans\n\n## Quality bar\n\n- Q-1: Tests pass\n"
)


def test_s117_19_the_four_moves_share_the_one_state_read() -> None:
    # decision answer, goal-plan answer, project, and opportunity: every relay ends in the same read
    assert set(_RELAYS) == {"decision", "goal-plan", "project", "opportunity"}


@pytest.mark.parametrize(
    ("entity", "labels", "args"),
    [("project", ("project",), ("focus",)), ("opportunity", ("opportunity",), ("accept", "7", "G-6"))],
)
def test_s117_19_with_the_key_a_move_reads_the_json_form_once_and_sets_the_items_labels(
    tmp_path: Path,
    host: Host,
    capsys: pytest.CaptureFixture[str],
    entity: str,
    labels: tuple[str, ...],
    args: tuple[str, ...],
) -> None:
    root = move_checkout(tmp_path, KEY_ON)
    (root / "docs").mkdir(exist_ok=True)
    (root / "docs" / "product.md").write_text(GOALS, encoding="utf-8")
    after = ItemState(out=item_json(["holder:agent", "step:build"]))
    gh = LabelGh(labels=labels, carried=("project", "holder:maintainer", "step:build"), known=("holder:maintainer",))
    assert cli(root, host, gh, *args, after=after, entity=entity) == 0
    assert capsys.readouterr().out.splitlines() == [URL, "state: active; 2 of 3 parts open"]
    assert (after.asked, after.forms) == ([7], [True])  # `status --item 7 --json`, once
    route = f"repos/{MOVED}/issues/7/labels"
    assert gh.label_calls == [
        ["api", "--silent", "-X", "POST", f"repos/{MOVED}/labels", *created("holder:agent")],
        ["api", "--silent", "-X", "POST", route, "-f", "labels[]=holder:agent"],
        ["api", "--silent", "-X", "DELETE", f"{route}/holder%3Amaintainer"],
    ]


def created(name: str) -> list[str]:
    color = state_labels.COLORS[state_labels.group(name)]
    return ["-f", f"name={name}", "-f", f"description={state_labels.description(name)}", "-f", f"color={color}"]


def test_s117_19_without_the_key_a_move_reads_the_text_form_and_writes_no_label(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = move_checkout(tmp_path, KEY_OFF)
    after, gh = ItemState(), LabelGh()
    assert cli(root, host, gh, "focus", after=after) == 0
    assert capsys.readouterr().out.splitlines() == [URL, "state: active; 2 of 3 parts open"]
    assert (after.asked, after.forms) == ([7], [False])
    assert not any(state_labels.is_state(part.removeprefix("labels[]=")) for call in gh.calls for part in call)
    assert not any(call[2].endswith("/issues/7/labels?per_page=100") for call in gh.calls if len(call) > 2)


def test_s117_19_a_closed_item_gets_no_labels(tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]) -> None:
    root = move_checkout(tmp_path, KEY_ON)
    (root / "docs").mkdir(exist_ok=True)
    (root / "docs" / "product.md").write_text(GOALS, encoding="utf-8")
    after, gh = ItemState(), LabelGh(labels=("opportunity",))
    assert cli(root, host, gh, "decline", "7", "--reason", "no", after=after, entity="opportunity") == 0
    assert capsys.readouterr().out.splitlines() == [URL, "state: closed as not planned"]
    assert after.asked == [] and gh.label_calls == []


def test_s117_19_an_item_whose_labels_match_gets_no_write(tmp_path: Path, host: Host) -> None:
    root = move_checkout(tmp_path, KEY_ON)
    gh = LabelGh(carried=("project", "holder:agent"))
    assert cli(root, host, gh, "focus", after=ItemState(out=item_json(["holder:agent"]))) == 0
    assert gh.label_calls == []


def test_s117_19_the_json_record_is_read_strictly() -> None:
    found = placed(item_json(["holder:agent"], kind="pull"))
    assert (found.line, found.pull, found.labels) == ("state: active; 2 of 3 parts open", True, ("holder:agent",))
    bare = json.dumps({"bucket": "done", "kind": "issue", "conditions": [], "labels": []})
    assert placed(bare).line == "state: done"
    for out in ("nothing\n", "[]\n", json.dumps({"bucket": "closed", "kind": "issue", "conditions": []})):
        with pytest.raises(ReleaseError, match="status --item --json printed no"):
            placed(out)


def test_s117_19_a_label_outside_the_three_groups_is_refused_before_any_write(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = move_checkout(tmp_path, KEY_ON)
    gh = LabelGh()
    assert cli(root, host, gh, "focus", after=ItemState(out=item_json(["holder:agent", "focus"]))) == 0
    assert gh.label_calls == []
    assert "the move is written, but #7's state labels aren't: 'focus' is no state label" in capsys.readouterr().err


def test_s117_20_a_label_write_that_fails_is_one_stderr_line_and_the_moves_exit_code_stays(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = move_checkout(tmp_path, KEY_ON)
    gh = LabelGh(known=("holder:agent",), fail_write=True)
    assert cli(root, host, gh, "focus", after=ItemState(out=item_json(["holder:agent"]))) == 0
    said = capsys.readouterr()
    assert said.out.splitlines() == [URL, "state: active; 2 of 3 parts open"]
    lines = [line for line in said.err.splitlines() if "state labels" in line]
    assert len(lines) == 1 and lines[0].startswith("shipmill: the move is written, but #7's state labels aren't: ")


# -- the record


def test_s117_18_labels_json_round_trips_and_a_malformed_one_fails(tmp_path: Path) -> None:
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
