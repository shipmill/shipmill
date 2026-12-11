"""Spec 131: the four moves print `status --item N`'s state line and write no state label;
`queue` and `status --summary` read the repo's facts in every repo; `status --item N --json`
carries `zone` in place of `labels`"""

import datetime as dt
import json
import re
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill.cli import main
from shipmill.decision_label import QUESTION_MARKER, Comment, known_zones, question_zone

from .test_answer import FakeGh as PlanGh
from .test_app_gh import Host, checkout
from .test_app_token import MintApi
from .test_moves import URL, FakeGh, cli
from .test_moves import host as host
from .test_read_as_app import DecisionGh
from .test_status_picture import REPO, repo_with_release
from .test_status_picture import host as login
from .test_status_summary import NOW, SummaryFake, configured, run_summary

STATE = "o/r#7 (https://github.com/o/r/issues/7): active\n  why:  2 of 3 parts open\n"
LINE = "state: active; 2 of 3 parts open"
BASE = '[agents]\nprompt = "/t"\nidentity = "host"\n'
KEYS = {"unset": "", "false": "state_labels = false\n", "true": "state_labels = true\n"}
GOALS = (
    "# Demo\n\n## Mission\n\nShip widgets.\n\n## Users\n\n- U-1: Buyers\n\n## Goals\n\n"
    "- G-6: Buyers can track a widget. Check: `track` names its van. By: 2026-12-31\n\n"
    "## Non-goals\n\n- N-1: Vans\n\n## Quality bar\n\n- Q-1: Tests pass\n"
)
STATE_PREFIXES = ("holder:", "step:", "zone:")
BOT = "shipmill-demo[bot]"
# the picture SummaryFake gives: issue #4 is an opportunity, pull request #9's check failed
OFF = '[agents]\nprompt = "/shipmill:github-issue-triage {repo}"\nidentity = "host"\n\n[autonomy]\nland = "act"\n'


def asked(zone: str | None, author: str = "amy", association: str = "OWNER") -> Comment:
    lines = [QUESTION_MARKER, *([] if zone is None else [f"<!-- shipmill:zone {zone} -->"]), "Decision needed: which?"]
    return author, association, "\n".join(lines)


class Reads(SummaryFake):
    """SummaryFake's picture, plus each item's own labels and comments, as `status --item` reads
    them"""

    def __init__(
        self,
        carried: Mapping[int, Sequence[str]] | None = None,
        comments: Mapping[int, Sequence[Comment]] | None = None,
    ) -> None:
        super().__init__()
        self.carried: dict[int, Sequence[str]] = {4: [], 9: []} | dict(carried or {})
        self.comments = dict(comments or {})

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[:3] != ["gh", "api", "--paginate"]:
            return super().__call__(cmd)
        self.seen.append(cmd)
        route = cmd[3]
        if (found := re.fullmatch(rf"repos/{REPO}/issues/(\d+)/comments", route)) is not None:
            lines = [json.dumps(list(c)) for c in self.comments.get(int(found[1]), ())]
        elif (found := re.fullmatch(rf"repos/{REPO}/issues/(\d+)/labels", route)) is not None:
            lines = list(self.carried[int(found[1])])
        else:
            raise AssertionError(f"an unexpected read: {route}")
        return subprocess.CompletedProcess(cmd, 0, "".join(line + "\n" for line in lines), "")

    def routes(self) -> list[str]:
        return [c[3] for c in self.seen if c[:3] == ["gh", "api", "--paginate"]]


def labels_checkout(tmp_path: Path, config: str = OFF) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    root = repo_with_release(tmp_path / "repo")
    (root / ".github").mkdir()
    (root / ".github" / "shipmill.toml").write_text(config, encoding="utf-8")
    return root


@dataclass
class TextState:
    """`status --item N` as a move runs it: the text form alone, since it takes no form to ask"""

    asked: list[int] = field(default_factory=list)

    def __call__(self, root: Path, number: int) -> subprocess.CompletedProcess[str]:
        self.asked.append(number)
        return subprocess.CompletedProcess([], 0, STATE, "")


def no_label_command(calls: Sequence[Sequence[str]]) -> bool:
    """No call names a state label, and none reads or writes the item's own labels"""
    for call in calls:
        for part in call:
            if any(prefix in part for prefix in STATE_PREFIXES) or "/issues/7/labels" in part:
                return False
    return True


# -- S-131-6: the moves


@pytest.mark.parametrize("key", list(KEYS))
@pytest.mark.parametrize(
    ("entity", "args"),
    [("project", ("focus",)), ("opportunity", ("accept", "7", "G-6"))],
)
def test_s131_6_project_and_opportunity_print_the_text_state_line_and_run_no_label_command(
    tmp_path: Path,
    host: Host,
    capsys: pytest.CaptureFixture[str],
    key: str,
    entity: str,
    args: tuple[str, ...],
) -> None:
    root = checkout(tmp_path, BASE + KEYS[key])
    (root / "docs").mkdir(exist_ok=True)
    (root / "docs" / "product.md").write_text(GOALS, encoding="utf-8")
    after = TextState()
    gh = FakeGh(labels=(entity,))
    assert cli(root, host, gh, *args, after=after, entity=entity) == 0  # type: ignore[arg-type]
    assert capsys.readouterr().out.splitlines() == [URL, LINE]
    assert after.asked == [7]
    assert no_label_command(gh.calls)


@pytest.mark.parametrize("key", list(KEYS))
def test_s131_6_decision_answer_prints_the_text_state_line_and_runs_no_label_command(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str], key: str
) -> None:
    root = checkout(tmp_path, BASE + KEYS[key])
    gh, after = DecisionGh(), TextState()
    code = main(
        ["--repo", str(root), "decision", "answer", "7", "1", "--by", "amy"],
        api=MintApi(expires_from=dt.datetime.now(dt.UTC)),
        environ=host.env(),
        home=host.home,
        gh_capture=gh,
        login=lambda: "amy",
        item_state=after,
    )
    assert code == 0 and after.asked == [7]
    assert capsys.readouterr().out.splitlines()[-1] == LINE
    assert no_label_command(gh.calls)


@pytest.mark.parametrize("key", list(KEYS))
def test_s131_6_goal_plan_answer_prints_the_text_state_line_and_runs_no_label_command(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str], key: str
) -> None:
    root = checkout(tmp_path, BASE + KEYS[key])
    gh, after = PlanGh(), TextState()
    code = main(
        ["--repo", str(root), "goal-plan", "answer", "7", "accept", "--by", "amy"],
        api=MintApi(expires_from=dt.datetime.now(dt.UTC)),
        environ=host.env(),
        home=host.home,
        gh_capture=gh,
        login=lambda: "amy",
        item_state=after,
    )
    assert code == 0 and after.asked == [7]
    assert capsys.readouterr().out.splitlines()[-1] == LINE
    assert no_label_command(gh.calls)


# -- S-131-7: queue and status --summary


class NoList(SummaryFake):
    """SummaryFake's reads; the open items' list query of spec 123 is refused"""

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[:3] == ["gh", "api", "graphql"] and "issues(states: OPEN" in cmd[4]:
            raise AssertionError("the labels' list read")
        return super().__call__(cmd)


def keyed(tmp_path: Path, key: str) -> Path:
    root = configured(repo_with_release(tmp_path / "repo"))
    config = root / ".github" / "shipmill.toml"
    config.write_text(config.read_text(encoding="utf-8").replace("[agents]\n", "[agents]\n" + KEYS[key]))
    return root


def scripts(fake: SummaryFake) -> list[str]:
    return [Path(c[1]).name for c in fake.seen if len(c) > 1 and c[1].endswith(".py")]


@pytest.mark.parametrize("full", [(), ("--full",)])
@pytest.mark.parametrize("key", list(KEYS))
def test_s131_7_queue_reads_the_facts_and_its_json_carries_no_read_or_unlabelled(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], key: str, full: tuple[str, ...]
) -> None:
    root = keyed(tmp_path, key)
    fake = NoList()
    assert main(["--repo", str(root), "queue", "--json", *full], state=fake, login=login) == 0
    found = json.loads(capsys.readouterr().out)
    assert "watch_state.py" in scripts(fake)
    assert found["schema"] == 1 and "read" not in found and "unlabelled" not in found
    assert main(["--repo", str(root), "queue", *full], state=NoList(), login=login) == 0
    assert "labelled" not in capsys.readouterr().out


@pytest.mark.parametrize("full", [(), ("--full",)])
@pytest.mark.parametrize("key", list(KEYS))
def test_s131_7_status_summary_reads_the_facts_and_its_split_carries_no_unlabelled(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], key: str, full: tuple[str, ...]
) -> None:
    root = keyed(tmp_path, key)
    code, out, fake = run_summary(root, capsys, *full, "--json", fake=NoList(), now=NOW)
    found = json.loads(out)
    assert code == 0 and "watch_state.py" in scripts(fake)
    assert "unlabelled" not in found["split"] and set(found["split"]) == {"maintainer", "agent", "attention", "nobody"}
    code, out, _ = run_summary(root, capsys, *full, fake=NoList(), now=NOW)
    assert code == 0 and "labelled" not in out


# -- S-131-8: step_kind and zone


@pytest.mark.parametrize("config", [BASE, BASE + "state_labels = true\n"])
def test_s131_8_status_item_json_carries_step_kind_and_zone_and_no_labels(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], config: str
) -> None:
    root = labels_checkout(tmp_path, config)
    carried, comments = {4: ["needs-decision", "opportunity"]}, {4: [asked("scope")], 9: [asked("security")]}
    reads = Reads(carried, comments)
    assert main(["--repo", str(root), "status", "--item", "4", "--json"], state=reads, login=login) == 0
    found = json.loads(capsys.readouterr().out)
    assert found["schema"] == 1 and "labels" not in found
    assert (found["zone"], found["step_kind"]) == ("scope", "accept")  # S-117-5, S-117-3
    reads = Reads(carried, comments)
    assert main(["--repo", str(root), "status", "--item", "9", "--json"], state=reads, login=login) == 0
    found = json.loads(capsys.readouterr().out)
    assert (found["zone"], found["step_kind"], "labels" in found) == (None, "land", False)
    assert not any(r.endswith("/comments") for r in reads.routes())  # no label, no comment read


def test_s117_5_the_zone_is_the_newest_trusted_questions() -> None:
    known = known_zones()
    assert question_zone([asked("scope")], BOT, known) == "scope"
    assert question_zone([asked("scope", BOT, "NONE")], BOT, known) == "scope"  # the App's own
    assert question_zone([asked("scope"), asked("security")], BOT, known) == "security"  # the newest
    assert question_zone([asked("scope")], None, known) == "scope"  # no App: a person's question
    # no such question, no zone line, or an unknown id: none
    assert question_zone([asked("scope", "mallory", "NONE")], BOT, known) is None
    assert question_zone([("amy", "OWNER", "just a comment")], BOT, known) is None
    assert question_zone([asked(None)], BOT, known) is None
    assert question_zone([asked("no-such-zone")], BOT, known) is None
    assert question_zone([], BOT, known) is None


def test_s131_8_a_question_with_no_known_zone_reads_null(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = labels_checkout(tmp_path)
    reads = Reads({4: ["needs-decision"]}, {4: [asked(None), asked("no-such-zone")]})
    assert main(["--repo", str(root), "status", "--item", "4", "--json"], state=reads, login=login) == 0
    assert json.loads(capsys.readouterr().out)["zone"] is None
    assert reads.routes().count(f"repos/{REPO}/issues/4/comments") == 1


def test_s131_8_queue_json_carries_step_kind(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = labels_checkout(tmp_path)
    assert main(["--repo", str(root), "queue", "--json"], state=Reads(), login=login) == 0
    found = json.loads(capsys.readouterr().out)
    assert {i["number"]: i["step_kind"] for i in found["items"]} == {4: "accept", 9: "land"}
