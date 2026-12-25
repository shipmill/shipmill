"""github-ship-watch's fleet report (spec S-001): the fleet file, from fixtures"""

import datetime as dt
import json
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from . import fleet_out, watch_out
from .conftest import at_origin_head

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "github-ship-watch" / "scripts"

# each script a fleet read ran as a child, by its file's name, and the shipmill command it runs as
# in a child since spec 148 (S-148-9): the package's own commands, no path to a script
CHILDREN = {
    "watch_state.py": fleet_out.WATCH_STATE,
    "metrics.py": fleet_out.METRICS,
    "triage_state.py": fleet_out.TRIAGE_STATE,
    "intake_state.py": fleet_out.INTAKE_STATE,
    "chains.py": fleet_out.CHAINS,
}


def child(cmd: Sequence[str]) -> tuple[str, list[str]]:
    """The script a fleet child command runs, by its file's name, and its arguments; ("", []) for
    any other command, such as gh's"""
    for name, prefix in CHILDREN.items():
        if tuple(cmd[: len(prefix)]) == prefix:
            return name, list(cmd[len(prefix) :])
    return "", []


def runs(cmd: Sequence[str], name: str, *first: str) -> bool:
    """Whether cmd runs the script name, its arguments starting with first"""
    step, args = child(cmd)
    return step == name and args[: len(first)] == list(first)


@pytest.fixture(scope="module")
def fl() -> ModuleType:
    return fleet_out


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return watch_out


FLEET = """\
# the fleet
[[repos]]
repo = "romamo/shipmill"

[[repos]]
repo = 'owner/other'
incident_label = "sev"   # that repo's incidents
"""


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "fleet.toml"
    path.write_text(text, encoding="utf-8")
    return path


def refusal(fl: ModuleType, path: Path) -> str:
    with pytest.raises(fl.Refused) as refused:
        fl.load(path)
    return str(refused.value)


def test_the_fleet_file_lists_the_repos_in_order(fl: ModuleType, tmp_path: Path) -> None:
    assert fl.load(write(tmp_path, FLEET)) == [
        fl.Entry("romamo/shipmill", None),
        fl.Entry("owner/other", "sev"),
    ]


def test_the_fleet_file_reads_as_toml(fl: ModuleType) -> None:
    """tomllib's reading, the one the package has (S-148-9 dropped the plain form Python 3.10 read)"""
    want = {"repos": [{"repo": "romamo/shipmill"}, {"repo": "owner/other", "incident_label": "sev"}]}
    assert fl.parse(FLEET) == want


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ('[[repos]\nrepo = "o/r"\n', "not TOML"),
        ("# nothing yet\n", "no [[repos]]"),
        ('owner = "o"\n', "unknown key 'owner'"),
        ('[[repos]]\nincident_label = "sev"\n', "repos[0] has no repo"),
        ('[[repos]]\nrepo = "o/r"\npath = "~/src/r"\n', "repos[0] has an unknown key 'path'"),
        ('[[repos]]\nrepo = "o/r"\n\n[[repos]]\nrepo = "shipmill"\n', "repos[1]: repo 'shipmill' is not in owner/name"),
        ('[[repos]]\nrepo = "o/r/x"\n', "not in owner/name form"),
        ('[[repos]]\nrepo = "o/.."\n', "not in owner/name form"),
        ('[[repos]]\nrepo = "romamo/demo\\n"\n', "repo 'romamo/demo\\n' is not in owner/name form"),  # 2707
        ('[[repos]]\nrepo = "o/r"\nincident_label = ""\n', "incident_label must be a non-empty string"),
    ],
)
def test_s001_3_a_malformed_fleet_file_is_refused_naming_the_file_and_the_problem(
    fl: ModuleType, tmp_path: Path, text: str, problem: str
) -> None:
    path = write(tmp_path, text)
    message = refusal(fl, path)
    assert str(path) in message
    assert problem in message


def test_s001_3_a_missing_fleet_file_is_refused(fl: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / "absent.toml"
    assert refusal(fl, path) == f"{path}: no such fleet file"


def test_s001_4_a_repo_listed_twice_is_refused(fl: ModuleType, tmp_path: Path) -> None:
    path = write(tmp_path, FLEET + '\n[[repos]]\nrepo = "Romamo/Shipmill"\n')
    assert refusal(fl, path) == f"{path}: lists Romamo/Shipmill twice"


def test_s001_8_the_fleet_files_incident_label_is_passed_to_the_watch(fl: ModuleType, tmp_path: Path) -> None:
    shipmill, other = fl.load(write(tmp_path, FLEET))
    checkout = tmp_path / "checkout"
    assert fl.watch_command(other, checkout) == [
        *fl.WATCH_STATE,
        "owner/other",
        "--repo-dir",
        str(checkout),
        "--json",
        "--incident-label",
        "sev",
    ]
    assert "--incident-label" not in fl.watch_command(shipmill, checkout)


def test_s001_8_the_watch_uses_the_given_incident_label_over_the_configs(tmp_path: Path) -> None:
    text = watch_out.whole('mode = "release"\n\n[operate]\nincident_label = "sev1"\n')
    assert watch_out.configured(text, tmp_path).incident_label == "sev1"
    assert watch_out.watch(tmp_path, incident_label="sev").incident_label == "sev"
    plain = watch_out.whole('mode = "release"\n')
    assert watch_out.configured(plain, tmp_path, incident_label="sev").incident_label == "sev"
    args = watch_out.arguments().parse_args(["owner/other", "--incident-label", "sev"])
    assert args.incident_label == "sev"
    assert watch_out.arguments().parse_args(["owner/other"]).incident_label is None


# -- the report: watch_state.py, metrics.py, and the clone answered by a fake runner --------

NOW = dt.datetime(2026, 10, 5, 7, 0, tzinfo=dt.timezone.utc)  # noqa: UP017 (runs under 3.10 too)
NOT_FOUND = "GraphQL: Could not resolve to a Repository with the name 'owner/gone'. (repository)\nmore"


def row(state: str, subject: str, detail: str = "") -> dict[str, object]:
    return {"state": state, "subject": subject, "detail": detail}


def reported(line: dict[str, object]) -> dict[str, object]:
    """A row as the report's object holds it: with whether it needs action"""
    return {**line, "action": line["state"] in WATCH_ACTION}


def proc(code: int, out: str = "", err: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, out, err)


def measures(*texts: str) -> dict[str, Any]:
    names = ("Deploy frequency", "Lead time")
    return {
        "repo": "o/r",
        "days": 30,
        "start": "2026-09-05T07:00:00+00:00",
        "end": NOW.isoformat(),
        "measures": [
            {"measure": n, "value": None if t == "no data" else 1.0, "unit": "hours", "text": t}
            for n, t in zip(names, texts, strict=True)
        ],
    }


@dataclass
class Fake:
    """Answers each repo's clone, watch_state.py, and metrics.py as a real run would"""

    watch: dict[str, list[dict[str, object]]] = field(default_factory=dict)  # rows by repo; exit 1 on an action
    metrics: dict[str, dict[str, Any]] = field(default_factory=dict)
    failing: dict[str, tuple[str, str]] = field(default_factory=dict)  # repo: (the step that fails, its stderr)
    configs: dict[str, str] = field(default_factory=dict)  # repo: the .github/shipmill.toml its clone holds
    calls: list[list[str]] = field(default_factory=list)

    def __call__(self, cmd: Sequence[str]) -> subprocess.CompletedProcess[str]:
        cmd = list(cmd)
        self.calls.append(cmd)
        if cmd[:3] == ["gh", "repo", "clone"]:
            step, repo = "clone", cmd[3]
        else:
            step, (repo, *_) = child(cmd)
        failing = self.failing.get(repo)
        if failing is not None and failing[0] == step:
            failed = proc(2, err=failing[1])
            return watch_out.answering(failed) if step == "watch_state.py" else failed
        if step == "clone":
            assert Path(cmd[4]).parent.is_dir()
            if repo in self.configs:
                policy = Path(cmd[4]) / ".github" / "shipmill.toml"
                policy.parent.mkdir(parents=True)
                policy.write_text(self.configs[repo], encoding="utf-8")
            return proc(0)
        if step == "watch_state.py":
            rows = self.watch[repo]
            # a row may say its own agent, as watch_state.py's FEEDBACK_DUE does by the intake level
            shown = [{"agent": r["state"] in WATCH_ACTION, **r} for r in rows]
            action = any(r["agent"] for r in shown)
            lines = (json.dumps(r, sort_keys=True) + "\n" for r in shown)
            return watch_out.answering(proc(1 if action else 0, "".join(lines)))
        assert step == "metrics.py", cmd
        return proc(0, json.dumps(self.metrics[repo]))


# the action states these fixtures use; each also needs an agent (watch_state.py's AGENT)
WATCH_ACTION = {"BOT_FAILED", "NOT_PUBLISHED", "ISSUES", "INCIDENT_OPEN"}

THREE = """\
[[repos]]
repo = "romamo/shipmill"

[[repos]]
repo = "owner/gone"

[[repos]]
repo = "owner/other"
incident_label = "sev"
"""


def fleet_run(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str], fake: Fake, text: str, *flags: str
) -> tuple[int, str]:
    path = write(tmp_path, text)
    code = fl.main(["report", "--fleet", str(path), *flags], runner=fake, clock=lambda: NOW)
    return code, capsys.readouterr().out


def quiet_fake() -> Fake:
    return Fake(
        watch={
            "romamo/shipmill": [row("HOLD", "#7", "by @amy, 2 h"), row("BOT_OK", "release.yml")],
            "owner/other": [row("PUBLISHED", "v1.2.0", "other 1.2.0 on PyPI"), row("PRS_OPEN", "owner/other", "#4")],
        }
    )


def test_the_watch_action_states_are_watch_states(fl: ModuleType, ws: ModuleType) -> None:
    assert fl.ACTION == ws.ACTION


def test_s001_1_every_repos_rows_are_named_with_actions_first(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = quiet_fake()
    fake.watch["romamo/shipmill"].append(row("NOT_PUBLISHED", "v0.11.0", "x 0.11.0 missing from PyPI"))
    fake.watch["owner/other"].insert(0, row("INCIDENT_OPEN", "#9", "prod down, 1 h"))
    _, out = fleet_run(fl, tmp_path, capsys, fake, FLEET)
    lines = out.splitlines()
    assert lines[:2] == [
        "romamo/shipmill NOT_PUBLISHED  v0.11.0          x 0.11.0 missing from PyPI",
        "owner/other     INCIDENT_OPEN  #9               prod down, 1 h",
    ]
    assert lines[2:] == [
        "romamo/shipmill HOLD           #7               by @amy, 2 h",
        "romamo/shipmill BOT_OK         release.yml",
        "owner/other     PUBLISHED      v1.2.0           other 1.2.0 on PyPI",
        "owner/other     PRS_OPEN       owner/other      #4",
    ]


def test_s001_1_each_repo_is_watched_on_its_own_clone(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = quiet_fake()
    fleet_run(fl, tmp_path, capsys, fake, FLEET)
    clones = [c for c in fake.calls if c[:3] == ["gh", "repo", "clone"]]
    watches = [c for c in fake.calls if runs(c, "watch_state.py")]
    assert [c[3] for c in clones] == ["romamo/shipmill", "owner/other"]
    assert [child(c)[1][0] for c in watches] == ["romamo/shipmill", "owner/other"]
    assert [c[c.index("--repo-dir") + 1] for c in watches] == [c[4] for c in clones]
    assert not any(runs(c, "metrics.py") for c in fake.calls)  # metrics only with --metrics


def test_s001_2_the_report_exits_1_on_any_action_row_and_0_on_none(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = quiet_fake()
    assert fleet_run(fl, tmp_path, capsys, fake, FLEET)[0] == 0  # a HOLD and PRS_OPEN are report-only
    fake.watch["owner/other"].append(row("ISSUES", "owner/other", "NEW #12"))
    assert fleet_run(fl, tmp_path, capsys, fake, FLEET)[0] == 1


def test_s074_6_an_observe_feedback_due_is_reported_and_no_action_in_the_fleet(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = quiet_fake()
    # under [autonomy] intake = "observe" watch_state.py prints FEEDBACK_DUE as no agent's row
    observed = {**row("FEEDBACK_DUE", "owner/other", "NEW_FEEDBACK #31"), "agent": False}
    fake.watch["owner/other"].append(observed)
    code, out = fleet_run(fl, tmp_path, capsys, fake, FLEET)
    assert code == 0
    line = "owner/other     FEEDBACK_DUE   owner/other      NEW_FEEDBACK #31"
    assert line in out.splitlines() and out.splitlines()[0] != line  # listed, never among the actions
    # under propose it is an agent's row: an action, listed first
    fake.watch["owner/other"][-1] = {**observed, "agent": True}
    code, out = fleet_run(fl, tmp_path, capsys, fake, FLEET)
    assert code == 1 and out.splitlines()[0] == line


def test_s078_16_a_drift_row_is_reported_with_a_repos_other_rows_and_no_action(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = quiet_fake()
    detail = "50.0% against mean 95.0%, 7.8σ over 8 buckets of 7d: .github/workflows/ci.yml 5 failed"
    fake.watch["owner/other"].append(row("DRIFT", "ci_pass_rate", detail))
    code, out = fleet_run(fl, tmp_path, capsys, fake, FLEET)
    assert code == 0 and "DRIFT" not in fl.ACTION
    assert out.splitlines()[-1] == f"owner/other     DRIFT          ci_pass_rate     {detail}"
    # an action elsewhere still leads, and the drift stays among the report-only rows
    fake.watch["romamo/shipmill"].append(row("ISSUES", "romamo/shipmill", "NEW #12"))
    code, out = fleet_run(fl, tmp_path, capsys, fake, FLEET)
    assert code == 1 and out.splitlines()[0].startswith("romamo/shipmill ISSUES")
    assert out.splitlines()[-1].startswith("owner/other     DRIFT")
    # the queue lists no drift, so its watch makes no trends read
    assert "--no-trends" in fl.queue_watch_command(fl.Entry("o/r", None), tmp_path, None)


def test_s001_5_a_failed_check_is_one_repo_error_row_and_the_rest_is_reported(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = quiet_fake()
    fake.failing["owner/gone"] = ("clone", NOT_FOUND)
    code, out = fleet_run(fl, tmp_path, capsys, fake, THREE)
    assert code == 2
    lines = out.splitlines()
    assert lines[0] == (
        "owner/gone      REPO_ERROR     gh repo clone    "
        "GraphQL: Could not resolve to a Repository with the name 'owner/gone'. (repository)"
    )
    assert [line.split()[0] for line in lines[1:]] == ["romamo/shipmill"] * 2 + ["owner/other"] * 2
    assert not any(runs(c, "watch_state.py", "owner/gone") for c in fake.calls)


def test_s001_5_a_failed_watch_or_metrics_is_a_repo_error_too(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = quiet_fake()
    fake.failing["owner/other"] = ("watch_state.py", "error: gh repo view...: HTTP 403\nsecond line")
    code, out = fleet_run(fl, tmp_path, capsys, fake, FLEET)
    assert code == 2
    assert out.splitlines()[0] == "owner/other     REPO_ERROR     watch_state.py   error: gh repo view...: HTTP 403"
    assert sum("owner/other" in line for line in out.splitlines()) == 1

    fake = quiet_fake()
    fake.metrics["romamo/shipmill"] = measures("2.0 per week", "no data")
    fake.failing["owner/other"] = ("metrics.py", "error: gh api graphql: rate limited")
    code, out = fleet_run(fl, tmp_path, capsys, fake, FLEET, "--json", "--metrics")
    assert code == 2
    other = json.loads(out)["repos"][1]
    assert other["metrics"] is None
    assert other["rows"][-1] == reported(row("REPO_ERROR", "metrics.py", "error: gh api graphql: rate limited"))


def test_s169_30_a_watch_that_crashed_is_a_repo_error(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # exit 1 is a report's too, so `ok` tells them apart, and the row names why rather than "not JSON"
    refusal = {"code": "INTERNAL", "rule": None, "message": "KeyError: 'number'", "fix": None}
    crash = json.dumps({"ok": False, "command": "state watch", "refusals": [refusal]}, indent=2)
    fake = Garbled(watch=quiet_fake().watch, garbled={("watch_state.py", "owner/other"): crash}, code=1)
    code, out = fleet_run(fl, tmp_path, capsys, fake, FLEET)
    assert code == 2
    assert out.splitlines()[0] == "owner/other     REPO_ERROR     watch_state.py   error: KeyError: 'number'"


def test_s001_5_a_failure_with_nothing_on_stderr_names_its_exit(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = Garbled(watch=quiet_fake().watch, garbled={("watch_state.py", "owner/other"): ""}, code=-9)
    _, out = fleet_run(fl, tmp_path, capsys, fake, FLEET)
    assert out.splitlines()[0] == "owner/other     REPO_ERROR     watch_state.py   watch_state.py exited -9"


def test_s001_7_json_is_one_object_with_each_repos_rows(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = quiet_fake()
    fake.failing["owner/gone"] = ("clone", NOT_FOUND)
    code, out = fleet_run(fl, tmp_path, capsys, fake, THREE, "--json")
    assert code == 2
    gone = row("REPO_ERROR", "gh repo clone", NOT_FOUND.splitlines()[0])
    rows = {**fake.watch, "owner/gone": [gone]}
    assert json.loads(out) == {
        "ok": True,
        "command": "script fleet report",
        "outcome": "failed",
        "repos": [
            {"repo": repo, "rows": [reported(line) for line in rows[repo]], "metrics": None}
            for repo in ("romamo/shipmill", "owner/gone", "owner/other")
        ],
    }


def test_s001_7_json_holds_each_repos_metrics_with_metrics(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = quiet_fake()
    fake.metrics = {"romamo/shipmill": measures("2.0 per week", "no data"), "owner/other": measures("no data", "1.0 h")}
    code, out = fleet_run(fl, tmp_path, capsys, fake, FLEET, "--json", "--metrics")
    assert code == 0
    found = json.loads(out)
    assert [r["metrics"] for r in found["repos"]] == [fake.metrics["romamo/shipmill"], fake.metrics["owner/other"]]
    measured = [c for c in fake.calls if runs(c, "metrics.py")]
    assert [c[c.index("--until") + 1] for c in measured] == [NOW.isoformat()] * 2  # one window for the fleet
    assert measured[0][-2:] == ["--incident-label", "incident"]  # no config in the clone: the default
    assert measured[1][-2:] == ["--incident-label", "sev"]


def metrics_labels(fl: ModuleType, fake: Fake) -> dict[str, str]:
    """The --incident-label each repo's metrics.py was given"""
    measured = [c for c in fake.calls if runs(c, "metrics.py")]
    return {child(c)[1][0]: c[c.index("--incident-label") + 1] for c in measured}


OPERATE_SEV = 'mode = "release"\n\n[operate]\nincident_label = "sev"\n'


def test_s001_8_metrics_use_the_repos_config_label_when_the_fleet_entry_has_none(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = quiet_fake()
    fake.metrics = {"romamo/shipmill": measures("no data", "no data"), "owner/other": measures("no data", "no data")}
    fake.configs = {
        "romamo/shipmill": watch_out.whole(OPERATE_SEV),
        "owner/other": watch_out.whole('mode = "release"\n[operate]\nincident_label = "p1"\n'),
    }
    code, _ = fleet_run(fl, tmp_path, capsys, fake, FLEET, "--metrics", "--json")
    assert code == 0
    # romamo/shipmill has no fleet label: its config's; owner/other's fleet label "sev" wins over its config's "p1"
    assert metrics_labels(fl, fake) == {"romamo/shipmill": "sev", "owner/other": "sev"}
    watch = [c for c in fake.calls if runs(c, "watch_state.py")]
    assert "--incident-label" not in watch[0]  # the watch reads the same config itself


def test_s001_8_a_config_without_operate_means_incident(fl: ModuleType, tmp_path: Path, ws: ModuleType) -> None:
    checkout = tmp_path / "checkout"
    (checkout / ".github").mkdir(parents=True)
    (checkout / ".github" / "shipmill.toml").write_text(ws.whole('mode = "release"\n'), encoding="utf-8")
    at_origin_head(checkout)
    assert fl.incident_label(fl.Entry("o/r", None), checkout) == "incident"
    assert fl.incident_label(fl.Entry("o/r", None), tmp_path / "none") == "incident"  # no config at all
    assert fl.incident_label(fl.Entry("o/r", "sev"), tmp_path / "none") == "sev"
    assert ws.watch(checkout).incident_label == "incident"


@pytest.mark.parametrize(
    "text",
    [
        '[operate]\nincident_label = ""\n',  # refused by watch_state.py's reader
        '[environments.prod]\nbake_minutes = "x"\n',  # the whole config is checked, as the watch checks it
    ],
)
def test_s001_8_a_config_the_watch_refuses_is_refused_for_the_metrics_too(
    fl: ModuleType, ws: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str
) -> None:
    with pytest.raises(ws.Refused) as refused:  # the one strict reader's words, the watch's too (D-224)
        ws.configured(ws.whole(text), tmp_path)
    fake = quiet_fake()
    fake.metrics = {"romamo/shipmill": measures("no data", "no data"), "owner/other": measures("no data", "no data")}
    fake.configs = {"romamo/shipmill": ws.whole(text)}
    code, out = fleet_run(fl, tmp_path, capsys, fake, FLEET, "--metrics", "--json")
    assert code == 2
    shipmill, other = json.loads(out)["repos"]
    assert shipmill["metrics"] is None
    said = str(refused.value).splitlines()[0].replace(" at origin/HEAD", "")  # the report reads the fresh clone's file
    assert shipmill["rows"][-1] == reported(row("REPO_ERROR", "incident label", said))
    assert other["metrics"] == fake.metrics["owner/other"]  # the other repos are still reported
    assert metrics_labels(fl, fake) == {"owner/other": "sev"}


def test_s001_6_metrics_sit_side_by_side_one_column_per_repo(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = quiet_fake()
    fake.metrics = {
        "romamo/shipmill": measures("1.4/week (6 deploys)", "median 1.0 h, p90 1.9 h"),
        "owner/other": measures("no data", "no data"),
    }
    code, out = fleet_run(fl, tmp_path, capsys, fake, FLEET, "--metrics")
    assert code == 0
    watch, metrics = out.split("\n\n")
    assert len(watch.splitlines()) == 4
    assert metrics.splitlines() == [
        "Metrics: the 30 days to 2026-10-05 07:00 UTC",
        "Measure          romamo/shipmill         owner/other",
        "Deploy frequency 1.4/week (6 deploys)    no data",
        "Lead time        median 1.0 h, p90 1.9 h no data",
    ]


def test_s001_6_a_repo_whose_check_failed_has_no_metrics_column(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = quiet_fake()
    fake.metrics = {"romamo/shipmill": measures("no data", "no data"), "owner/other": measures("no data", "no data")}
    fake.failing["owner/gone"] = ("clone", NOT_FOUND)
    code, out = fleet_run(fl, tmp_path, capsys, fake, THREE, "--metrics")
    assert code == 2
    assert out.split("\n\n")[1].splitlines()[1:] == [
        "Measure          romamo/shipmill owner/other",
        "Deploy frequency no data         no data",
        "Lead time        no data         no data",
    ]
    fake.failing = {"romamo/shipmill": ("clone", NOT_FOUND), "owner/other": ("metrics.py", "error: gh: 502")}
    code, out = fleet_run(fl, tmp_path, capsys, fake, FLEET, "--metrics")
    assert code == 2
    assert "Metrics" not in out  # no repo measured: no table


def test_s001_6_no_data_stays_no_data_in_json(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = quiet_fake()
    fake.metrics = {"romamo/shipmill": measures("no data", "1.0 h"), "owner/other": measures("no data", "no data")}
    _, out = fleet_run(fl, tmp_path, capsys, fake, FLEET, "--metrics", "--json")
    first = json.loads(out)["repos"][0]["metrics"]["measures"][0]
    assert (first["value"], first["text"]) == (None, "no data")


def test_3446_a_watch_line_that_isnt_a_row_is_unreadable_output_of_the_watch(fl: ModuleType) -> None:
    with pytest.raises(fl.Unreadable) as unread:
        fl.watch_rows("o/r", '{"state": "BOT_OK"}\n')
    assert "not a row" in str(unread.value)
    assert unread.value.step == "watch_state.py"


@pytest.mark.parametrize("agent", ["", ', "agent": "false"', ', "agent": null'])
def test_a_watch_row_needs_a_boolean_agent(fl: ModuleType, agent: str) -> None:
    line = '{"state": "BOT_OK", "subject": "release.yml", "detail": ""' + agent + "}\n"
    with pytest.raises(fl.Refused, match="not a row"):
        fl.watch_rows("o/r", line)
    ok = fl.watch_rows("o/r", '{"state": "BOT_OK", "subject": "release.yml", "detail": "", "agent": false}\n')
    assert ok == [fl.Row("BOT_OK", "release.yml", "")]


@pytest.mark.parametrize(("fix", "read"), [("null", True), ('"gh run rerun 5 --failed -R o/r"', True), ("5", False)])
def test_a_watch_row_may_carry_a_fix(fl: ModuleType, fix: str, read: bool) -> None:
    # watch_state.py --json adds a fix to every line (spec 011): a string or null
    line = '{"state": "BOT_OK", "subject": "release.yml", "detail": "", "agent": false, "fix": ' + fix + "}\n"
    if read:
        assert fl.watch_rows("o/r", line) == [fl.Row("BOT_OK", "release.yml", "")]
    else:
        with pytest.raises(fl.Refused, match="not a row"):
            fl.watch_rows("o/r", line)


def test_s011_10_fleet_reads_the_lines_watch_state_prints_with_their_fix(fl: ModuleType, ws: ModuleType) -> None:
    rows = [
        ws.Row("BOT_FAILED", "release.yml", "failure: https://github.com/o/r/actions/runs/5", "gh run rerun 5 -R o/r"),
        ws.Row("PRS_OPEN", "o/r", "#3 #4", None),
        ws.Row("BOT_OK", "release.yml", "", None),
    ]
    out = "".join(json.dumps(r.json()) + "\n" for r in rows)
    assert all('"fix": ' in line for line in out.splitlines())
    assert fl.watch_rows("o/r", out) == [fl.Row(r.state, r.subject, r.detail, r.action) for r in rows]
    # the fix is accepted, never a pass for a malformed row
    bad = {k: v for k, v in rows[0].json().items() if k != "agent"}
    with pytest.raises(fl.Refused, match="not a row"):
        fl.watch_rows("o/r", json.dumps(bad) + "\n")


def test_fleet_reads_a_row_with_the_keys_only_some_states_have(fl: ModuleType, ws: ModuleType) -> None:
    # `state watch` adds heads to PRS_OPEN (#546), and expedite, impact and start to the rows that have them
    row = ws.Row("PRS_OPEN", "o/r", "#3 #4", None, ((3, "a" * 40), (4, "b" * 40)))
    assert '"heads": ' in json.dumps(row.json())
    assert fl.watch_rows("o/r", json.dumps(row.json()) + "\n") == [fl.Row("PRS_OPEN", "o/r", "#3 #4")]
    issues = {"state": "ISSUES", "subject": "o/r", "detail": "NEW #5", "agent": True, "fix": None}
    more = {"expedite": True, "impact": {"5": 2}, "start": {"5": {}}}
    assert fl.watch_rows("o/r", json.dumps({**issues, **more})) == [fl.Row("ISSUES", "o/r", "NEW #5", True)]


def test_the_fixture_action_rows_are_agent_rows(ws: ModuleType) -> None:
    assert WATCH_ACTION <= ws.AGENT


def workdirs(fake: Fake) -> list[Path]:
    """The folder each clone went into: <temp>/fleet-*/<owner>/<name>"""
    return [Path(c[4]).parent.parent for c in fake.calls if c[:3] == ["gh", "repo", "clone"]]


@pytest.mark.parametrize(
    ("text", "failing"),
    [
        (FLEET, {}),
        (THREE, {"owner/gone": ("clone", NOT_FOUND)}),
        (FLEET, {"owner/other": ("watch_state.py", "error: HTTP 403")}),
    ],
)
def test_the_clones_go_in_a_temporary_folder_removed_after_the_run(
    fl: ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    text: str,
    failing: dict[str, tuple[str, str]],
) -> None:
    fake = quiet_fake()
    fake.failing = failing
    fleet_run(fl, tmp_path, capsys, fake, text)
    found = workdirs(fake)
    assert len(found) == text.count("[[repos]]")
    assert len(set(found)) == 1  # one folder for the run
    assert found[0].name.startswith("fleet-")
    assert found[0].parent.resolve() == Path(tempfile.gettempdir()).resolve()
    assert not found[0].exists()


@dataclass
class Breaking(Fake):
    """A fake whose watch_state.py prints a traceback, or whose run is interrupted"""

    interrupt: bool = False

    def __call__(self, cmd: Sequence[str]) -> subprocess.CompletedProcess[str]:
        done = super().__call__(cmd)
        if not runs(cmd, "watch_state.py"):
            return done
        if self.interrupt:
            raise KeyboardInterrupt
        return proc(1, "Traceback (most recent call last):\n")


@dataclass
class Garbled(Fake):
    """A fake whose given step, for one repo, exits 0 printing what fleet can't read (#3446)"""

    garbled: dict[tuple[str, str], str] = field(default_factory=dict)  # (script, repo): what it prints
    code: int = 0  # what that step exits

    def __call__(self, cmd: Sequence[str]) -> subprocess.CompletedProcess[str]:
        done = super().__call__(cmd)
        step, args = child(cmd)
        text = self.garbled.get((step, args[0] if args else ""))
        return done if text is None else proc(self.code, text)


@pytest.mark.parametrize(
    ("printed", "detail"),
    [
        ("not json", "error: it printed 'not json', not its result"),
        ("Traceback (most recent call last):\n", "error: it printed 'Traceback"),
        ('{"state": "BOT_OK"}\n', 'error: it printed \'{"state": "BOT_OK"}\\n\', not its result'),
    ],
)
def test_3446_a_watch_that_prints_what_fleet_cant_read_is_one_repo_error_row_and_the_rest_is_reported(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str], printed: str, detail: str
) -> None:
    fake = Garbled(watch={**quiet_fake().watch, "owner/gone": []}, garbled={("watch_state.py", "owner/gone"): printed})
    code, out = fleet_run(fl, tmp_path, capsys, fake, THREE)
    assert code == 2  # not a traceback's exit 1, which reads as an action row
    lines = out.splitlines()
    assert lines[0].startswith(f"owner/gone      REPO_ERROR     watch_state.py   {detail}")
    assert [line.split()[0] for line in lines[1:]] == ["romamo/shipmill"] * 2 + ["owner/other"] * 2
    assert any(runs(c, "watch_state.py", "owner/other") for c in fake.calls)  # the repo after it is still read
    assert not workdirs(fake)[0].exists()


def test_3446_metrics_that_print_what_fleet_cant_read_are_that_repos_repo_error_row(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = Garbled(watch=quiet_fake().watch, garbled={("metrics.py", "owner/other"): ""})
    fake.metrics = {"romamo/shipmill": measures("no data", "no data"), "owner/other": measures("no data", "no data")}
    code, out = fleet_run(fl, tmp_path, capsys, fake, FLEET, "--metrics", "--json")
    assert code == 2
    shipmill, other = json.loads(out)["repos"]
    assert shipmill["metrics"] == fake.metrics["romamo/shipmill"]
    assert other["metrics"] is None
    assert other["rows"] == [
        *map(reported, fake.watch["owner/other"]),
        reported(row("REPO_ERROR", "metrics.py", "error: metrics.py for owner/other printed '', not JSON")),
    ]


def test_3446_metrics_that_print_no_json_are_unreadable_output_of_metrics(fl: ModuleType) -> None:
    with pytest.raises(fl.Unreadable) as unread:
        fl.decoded("", "metrics.py for o/r", "metrics.py")
    assert unread.value.step == "metrics.py"
    assert str(unread.value) == "error: metrics.py for o/r printed '', not JSON"


def test_3446_a_malformed_fleet_file_still_stops_the_whole_run(fl: ModuleType, tmp_path: Path) -> None:
    with pytest.raises(fl.Refused) as refused:
        fl.load(write(tmp_path, '[[repos]]\nrepo = "shipmill"\n'))
    assert not isinstance(refused.value, fl.Unreadable)  # a refusal of the run, never a repo's row


def test_an_interrupted_run_removes_its_clones(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = Breaking(watch=quiet_fake().watch, interrupt=True)
    with pytest.raises(KeyboardInterrupt):
        fleet_run(fl, tmp_path, capsys, fake, FLEET)
    assert not workdirs(fake)[0].exists()


def test_s001_3_the_report_refuses_a_malformed_fleet_file_with_exit_2(tmp_path: Path) -> None:
    path = write(tmp_path, '[[repos]]\nrepo = "shipmill"\n')
    done = subprocess.run(
        [sys.executable, str(SCRIPTS / "fleet.py"), "report", "--fleet", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 2
    assert done.stderr == ""
    [refused] = json.loads(done.stdout)["refusals"]
    assert (refused["code"], refused["message"]) == (
        "BAD_ARGUMENTS",
        f"{path}: repos[0]: repo 'shipmill' is not in owner/name form",
    )


# -- fleet.py overview (#1479): the repos read concurrently, at most --jobs at once ---------------


def test_1479_the_overview_reads_at_most_jobs_repos_at_once_and_keeps_their_order(fl: ModuleType) -> None:
    lock = threading.Lock()
    running = [0]
    peak = [0]

    def read(n: int) -> int:
        with lock:
            running[0] += 1
            peak[0] = max(peak[0], running[0])
        time.sleep(0.02 * (6 - n))  # the first repo is the slowest
        with lock:
            running[0] -= 1
        return n * 10

    assert fl.in_order(read, [1, 2, 3, 4, 5], 2) == [10, 20, 30, 40, 50]
    assert peak[0] == 2


def test_1479_a_read_that_stops_the_run_stops_the_overview(fl: ModuleType) -> None:
    def read(n: int) -> int:
        if n == 2:
            raise fl.Refused("error: watch_state.py for o/s printed 'x', not a row")
        return n

    with pytest.raises(fl.Refused, match="not a row"):
        fl.in_order(read, [1, 2, 3], 2)


@pytest.mark.parametrize("jobs", ["0", "-1", "x"])
def test_1479_jobs_must_be_a_positive_number(fl: ModuleType, tmp_path: Path, jobs: str) -> None:
    with pytest.raises(SystemExit) as refused:
        fl.main(["overview", "--fleet", str(write(tmp_path, FLEET)), "--jobs", jobs], runner=Fake())
    assert refused.value.code == 2


# -- the skill documents the fleet --------------------------------------------------------


def test_s001_9_the_skill_documents_the_fleet_file_the_report_and_a_routine(fl: ModuleType) -> None:
    skill = (SCRIPTS.parent / "SKILL.md").read_text(encoding="utf-8")
    section = skill.split("\n## Fleet\n", 1)[1].split("\n## ", 1)[0]
    assert "[[repos]]" in section and "incident_label" in section  # the fleet file
    assert "scripts/fleet.py report --fleet" in section  # the report
    for flag in ("--metrics", "--json", "REPO_ERROR"):
        assert flag in section
    assert "/schedule" in section and "script fleet report" in section.split("/schedule", 1)[1]  # a routine runs it
    example = section.split("```toml\n", 1)[1].split("```", 1)[0]
    assert fl.parse(example) == {
        "repos": [{"repo": "shipmill/shipmill"}, {"repo": "owner/other", "incident_label": "sev"}]
    }
