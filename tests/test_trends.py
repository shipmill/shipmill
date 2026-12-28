"""`shipmill script trends` (spec 078, S-169-23) over scripted runs and a fake GraphQL runner"""

import datetime as dt
import io
import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from shipmill import commands
from shipmill.commands import entry
from shipmill.commands.script_trends import configured, read
from shipmill.domain.measures import drift
from shipmill.domain.measures.drift import (
    Bucket,
    Drift,
    Series,
    SlowPull,
    Tier,
    ci_pass_rate,
    flaky_reruns,
    workflow_name,
)
from shipmill.domain.measures.measured import Window
from shipmill.domain.measures.weekly import lead_time, review_time
from shipmill.forge import gh_call, run_reads
from shipmill.forge import measure_reads as reads
from shipmill.forge.measure_reads import fetch
from shipmill.host.tree import WorkingTree
from shipmill.ops.upgrade_apply import apply
from shipmill.policy import Invalid
from shipmill.policy.trends import TrendsConfig
from shipmill.policy.upgrade import UpgradeId
from shipmill.policy.upgrade_catalogue import find

from .conftest import at_origin_head, inited_checkout
from .test_metrics import END, REPO, agent, day, ok, page, pull, release, review, through

CI = ".github/workflows/ci.yml"
RELEASE = ".github/workflows/release.yml"
LINT = ".github/workflows/lint.yml"
ON_DEFAULT = ("ci.yml", "release.yml", "lint.yml")
RUNS = (Series.CI_PASS_RATE, Series.FLAKY_RERUNS)
PULLS = (Series.REVIEW_TIME, Series.LEAD_TIME)


def at(days: float) -> dt.datetime:
    return END - dt.timedelta(days=days)


def stamp(moment: str) -> dt.datetime:
    return dt.datetime.fromisoformat(moment.replace("Z", "+00:00"))


def run(
    number: int,
    days: float,
    conclusion: str | None = "success",
    *,
    branch: str = "main",
    attempt: int = 1,
    path: str = CI,
    repo: str = "o/r",
    status: str = "completed",
) -> dict[str, Any]:
    """A workflow run as the Actions API lists it, with text an outsider may have written"""
    return {
        "id": number,
        "name": "Evil workflow name",
        "display_title": "Evil title",
        "path": path,
        "head_branch": branch,
        "head_repository": {"full_name": repo},
        "status": status,
        "conclusion": conclusion,
        "run_attempt": attempt,
        "created_at": day(days),
        "html_url": f"https://github.com/o/r/actions/runs/{number}",
    }


class Runs:
    """Answers `gh api repos/o/r/actions/runs` from scripted runs, 100 a page; total gives the
    total_count GitHub would report for a created range, from its start, end, and real count"""

    def __init__(
        self,
        runs: list[dict[str, Any]],
        total: Callable[[dt.datetime, dt.datetime, int], int] | None = None,
        broken: bool = False,
    ) -> None:
        self.runs = runs
        self.total = total
        self.broken = broken
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        self.calls.append(args)
        if self.broken:
            return subprocess.CompletedProcess(args, 1, "", "HTTP 404: Not Found")
        assert args[:4] == ["api", "-X", "GET", "repos/o/r/actions/runs"]
        start, end = (stamp(t) for t in next(a for a in args if a.startswith("created="))[8:].split(".."))
        number = int(next(a for a in args if a.startswith("page="))[5:])
        found = [r for r in self.runs if start <= stamp(r["created_at"]) <= end]
        total = len(found) if self.total is None else self.total(start, end, len(found))
        body = {"total_count": total, "workflow_runs": found[(number - 1) * 100 : number * 100]}
        return subprocess.CompletedProcess(args, 0, json.dumps(body), "")


def never(args: list[str]) -> subprocess.CompletedProcess[str]:
    raise AssertionError(f"no run should be read: {args}")


class Forge:
    """The GraphQL side: the default branch and its workflow files, and metrics.py's reads"""

    def __init__(self, pulls: list[dict[str, Any]] | None = None) -> None:
        self.calls: list[str] = []
        self.answers: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
            run_reads.REPO: lambda v: ok(
                {
                    "defaultBranchRef": {"name": "main"},
                    "workflows": {"entries": [{"name": n, "type": "blob"} for n in ON_DEFAULT]},
                }
            ),
            reads.RELEASES: lambda v: ok(
                {"releases": page([release("v1.2.0", day(2)), release("v1.1.0", day(10)), release("v1.0.0", day(60))])}
            ),
            reads.COMPARE: self.compare,
            reads.LINE: lambda v: ok({"line": None}),
            reads.PULLS: lambda v: ok({"pullRequests": page(pulls or [])}),
            reads.DEPLOYMENTS: lambda v: ok({"deployments": page([], totalCount=0)}),
            reads.LABELLED: lambda v: ok({"issues": page([])}),
        }

    def compare(self, v: dict[str, Any]) -> dict[str, Any]:
        commits = {
            "refs/tags/v1.1.0": [{"oid": "m1", "committedDate": day(12)}, {"oid": "m2", "committedDate": day(11)}],
            "refs/tags/v1.2.0": [{"oid": "m3", "committedDate": day(3)}],
        }
        return ok({"base": {"compare": {"commits": page(commits[v["head"]])}}})

    def __call__(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(query)
        return self.answers[query](variables)


def ran(runs: Runs | None, forge: Forge | None, *argv: str) -> tuple[int, str]:
    """`shipmill script trends <argv>`, its newest bucket ending at END, as the CLI's runner runs it:
    its exit code and stdout. None for a side that must not be read"""

    def execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[:3] == ["gh", "api", "graphql"]:
            assert forge is not None, cmd
            return through(forge)(cmd)
        assert runs is not None, cmd
        return runs(cmd[1:])

    found = commands.find(["script", "trends", *argv, "--until", "2026-10-01"])
    assert found is not None
    out, err = io.StringIO(), io.StringIO()
    with gh_call.executing(execute):
        return entry.execute(found, out, err), out.getvalue()


def config(tmp_path: Path, body: str) -> Path:
    if not (tmp_path / ".git").exists():
        inited_checkout(tmp_path)
    (tmp_path / ".github").mkdir(exist_ok=True)
    (tmp_path / ".github" / "shipmill.toml").write_text(f'name = "demo"\nmode = "off"\n{body}', encoding="utf-8")
    at_origin_head(tmp_path)
    return tmp_path


def config_of(*series: Series, baseline: int = 4) -> TrendsConfig:
    return TrendsConfig(series, baseline=baseline)


def judged(series: Series, found: list[Bucket], *, log: float = 1.0, report: float = 2.0) -> Drift:
    """The series judged by drift, at the default bucket size"""
    return drift.drift(series, found, bucket_days=7, log_sigma=log, report_sigma=report)


def middle(k: int, baseline: int = 4) -> float:
    """The middle of bucket k, oldest first, in days before END, for 7-day buckets"""
    return (baseline + 1 - k) * 7 - 3.5


# -- S-078-8: the config ---------------------------------------------------------------------------


def test_s078_8_the_command_reads_the_section_and_its_defaults(tmp_path: Path) -> None:
    repo = config(tmp_path, '[trends]\nseries = ["ci_pass_rate", "lead_time"]\n')
    assert configured(repo) == TrendsConfig((Series.CI_PASS_RATE, Series.LEAD_TIME), 7, 8, 1.0, 2.0)


@pytest.mark.parametrize(
    ("body", "refused"),
    [
        ("bucket_days = 7", "series is required"),
        ("series = []", "series must name at least one of"),
        ('series = ["ci_pass_rate", "uptime"]', "series holds ['uptime']"),
        ('series = ["lead_time"]\ncolour = 1', "unknown keys ['colour']"),
        ('series = ["lead_time"]\nbucket_days = 0', "bucket_days must be 1 or more, got 0"),
        ('series = ["lead_time"]\nbaseline = 3', "baseline must be 4 or more, got 3"),
        ('series = ["lead_time"]\nlog_sigma = 0', "log_sigma must be above 0, got 0.0"),
        ('series = ["lead_time"]\nlog_sigma = nan', "log_sigma must be a number, got nan"),
        ('series = ["lead_time"]\nreport_sigma = inf', "report_sigma must be a number, got inf"),
        ('series = ["lead_time"]\nlog_sigma = 1.5\nreport_sigma = 1.0', "report_sigma must be at least log_sigma"),
    ],
)
def test_s078_8_a_bad_section_is_refused_naming_the_key(tmp_path: Path, body: str, refused: str) -> None:
    with pytest.raises(Invalid) as exc:
        configured(config(tmp_path, f"[trends]\n{body}\n"))
    assert refused in str(exc.value)


OLD_KEYS = {
    "drop-notices": ("notices", "[notices]\nissue_links = true\n"),
    "drop-agents-plugin-update": ("plugin_update", '[agents]\nprompt = "go"\nplugin_update = true\n'),
    "drop-agents-credit": ("credit", '[agents]\nprompt = "go"\ncredit = "off"\n'),
    "drop-agents-notify": ("notify", '[agents]\nprompt = "go"\nnotify = false\n'),
    "drop-agents-remind-hours": ("remind_hours", '[agents]\nprompt = "go"\nremind_hours = 24\n'),
    "drop-agents-state-labels": ("state_labels", '[agents]\nprompt = "go"\nstate_labels = true\n'),
}
"""The keys 0.388.0's upgrades take out, by the upgrade that does"""
SECTION = '[trends]\nseries = ["flaky_reruns"]\nbaseline = 4\n'


@pytest.mark.parametrize("upgrade", sorted(OLD_KEYS))
def test_s169_23_a_config_with_a_removed_key_is_refused_until_the_upgrade_takes_it_out(
    tmp_path: Path, upgrade: str
) -> None:
    """The config is read whole and strictly: a repo with `[trends]` and a key 0.388.0's upgrade
    removes is refused by that key's name, and reads once `shipmill upgrade` has run"""
    key, lines = OLD_KEYS[upgrade]
    repo = config(tmp_path, lines + SECTION)
    code, out = ran(Runs([]), Forge(), "o/r", "--repo-dir", str(repo))
    (refusal,) = json.loads(out)["refusals"]
    assert (code, refusal["code"]) == (2, "BAD_ARGUMENTS")
    assert key in refusal["message"]
    apply(WorkingTree(repo), find(UpgradeId(upgrade)))
    at_origin_head(repo)
    assert configured(repo) == TrendsConfig((Series.FLAKY_RERUNS,), baseline=4)


# -- S-078-9: the run series -----------------------------------------------------------------------


def test_s078_9_ci_pass_rate_and_flaky_reruns_count_the_bucket_s_runs() -> None:
    w = Window(at(7), END)
    runs = [
        run(1, 1),
        run(2, 2, "failure"),
        run(3, 3, "timed_out"),
        run(4, 4, "cancelled"),  # left out
        run(5, 5, None, status="in_progress"),  # unfinished: left out
        run(6, 1, "skipped"),  # left out
        run(7, 2, "failure", branch="feature"),  # not the default branch
        run(8, 2, "failure", repo="fork/r"),  # a fork's main is not the default branch
        run(9, 3, "success", branch="feature", attempt=2),  # green on a rerun, any branch
        run(10, 3, "success", attempt=3),  # green on a rerun, on main
        run(11, 3, "failure", attempt=2),  # a rerun that stayed red
        run(12, 9, "success", attempt=2),  # another bucket
    ]
    rate = ci_pass_rate(runs, w, "o/r", "main")
    assert rate.value == pytest.approx(2 / 5)  # #1 and #10 of #1, #2, #3, #10, #11
    assert sorted(r["id"] for r in rate.runs) == [2, 3, 11]
    flaky = flaky_reruns(runs, w)
    assert flaky.value == 2.0
    assert sorted(r["id"] for r in flaky.runs) == [9, 10]


def test_s078_9_a_bucket_without_counted_runs_has_no_value() -> None:
    w = Window(at(7), END)
    assert ci_pass_rate([run(1, 1, "cancelled")], w, "o/r", "main").value is None
    assert flaky_reruns([], w).value is None
    assert flaky_reruns([run(1, 1)], w).value == 0.0


def test_s078_9_a_bucket_over_1000_runs_is_read_day_by_day() -> None:
    runs = [run(i, 0.5 + i % 7, "failure" if i % 2 else "success") for i in range(1, 15)]
    big = Runs(runs, total=lambda s, e, n: 1500 if e - s > dt.timedelta(days=1) else n)
    found = run_reads.bucket_runs(big, REPO, Window(at(7), END))
    assert sorted(r["id"] for r in found) == list(range(1, 15))
    assert len(big.calls) == 1 + 7  # the bucket, then each day


# -- S-078-10: the pull request series -------------------------------------------------------------


def pulls() -> list[dict[str, Any]]:
    return [
        agent(1, merged=day(12), created=day(14), merge="m1", reviews=(review("APPROVED", day(13)),)),
        agent(2, merged=day(11), created=day(12.5), merge="m2", reviews=(review("APPROVED", day(12)),)),
        agent(3, merged=day(3), created=day(5), merge="m3", reviews=(review("CHANGES_REQUESTED", day(4)),)),
        pull(4, day(20), "m4"),  # a person's PR
    ]


def test_s078_10_review_and_lead_time_equal_script_metrics_for_each_bucket_as_its_window() -> None:
    config = config_of(*PULLS)
    found = {r.series: r for r in read(REPO, config, END, never, Forge(pulls())).series}
    for k, window in enumerate(drift.windows(END, config.bucket_days, config.baseline)):
        data = fetch(REPO, window, frozenset(), "incident", "release-blocker", run=Forge(pulls()))
        assert found[Series.REVIEW_TIME].buckets[k].value == review_time(data, window).value
        assert found[Series.LEAD_TIME].buckets[k].value == lead_time(data, window).value
    values = {series: [b.value for b in found[series].buckets] for series in PULLS}
    assert values[Series.REVIEW_TIME] == [None, None, None, pytest.approx(18.0), 24.0]
    assert values[Series.LEAD_TIME] == [None, None, None, pytest.approx(78.0), 72.0]


def test_s078_10_the_pull_request_series_read_once_over_the_span() -> None:
    forge = Forge(pulls())
    read(REPO, config_of(*PULLS), END, never, forge)
    assert forge.calls.count(reads.PULLS) == 1
    assert run_reads.REPO not in forge.calls  # no run series: no default branch or workflow read


# -- S-078-11 and S-078-12: the band ---------------------------------------------------------------


def buckets(*values: float | None) -> list[Bucket]:
    return [Bucket(Window(at(i + 1), at(i)), v) for i, v in enumerate(values)]


@pytest.mark.parametrize(
    ("series", "newest", "tier", "deviation"),
    [
        (Series.REVIEW_TIME, 12.0, Tier.OK, 0.0),
        (Series.REVIEW_TIME, 12.5, Tier.OK, 0.5),
        (Series.REVIEW_TIME, 13.0, Tier.LOG, 1.0),  # at log_sigma
        (Series.REVIEW_TIME, 13.9, Tier.LOG, 1.9),  # 2.12 population σ would report it
        (Series.REVIEW_TIME, 14.0, Tier.REPORT, 2.0),  # at report_sigma
        (Series.REVIEW_TIME, -50.0, Tier.OK, 0.0),  # better than the mean, however far
        (Series.CI_PASS_RATE, 9.0, Tier.REPORT, 3.0),  # lower is worse
        (Series.CI_PASS_RATE, 40.0, Tier.OK, 0.0),
    ],
)
def test_s078_11_the_tier_is_the_worse_way_distance_in_sample_sigma(
    series: Series, newest: float, tier: Tier, deviation: float
) -> None:
    report = judged(series, buckets(11.0, 13.0, 11.0, 13.0, 12.0, newest))
    assert report.mean == pytest.approx(12.0)
    assert report.sigma == pytest.approx(1.0)  # sample; the population σ is 0.894
    assert report.tier is tier and report.deviation == pytest.approx(deviation, abs=1e-3)


def test_s078_11_the_bands_are_the_configured_sigmas() -> None:
    found = buckets(11.0, 13.0, 11.0, 13.0, 14.0)  # 1.73σ
    assert judged(Series.LEAD_TIME, found).tier is Tier.LOG
    assert judged(Series.LEAD_TIME, found, log=0.5, report=1.5).tier is Tier.REPORT
    assert judged(Series.LEAD_TIME, found, log=2.0, report=3.0).tier is Tier.OK


def test_s078_12_no_data_for_a_newest_bucket_without_a_value_or_a_short_baseline() -> None:
    assert judged(Series.LEAD_TIME, buckets(1.0, 2.0, 3.0, 4.0, None)).tier is Tier.NO_DATA
    short = judged(Series.LEAD_TIME, buckets(1.0, None, 3.0, 4.0, 90.0))
    assert (short.tier, short.baseline_buckets) == (Tier.NO_DATA, 3)
    # a longer baseline with 4 values is enough
    assert judged(Series.LEAD_TIME, buckets(1.0, None, 3.0, 4.0, 2.0, 2.5)).tier is Tier.OK


def test_s078_12_a_flat_baseline_reports_a_worse_bucket_and_passes_an_equal_or_better_one() -> None:
    worse = judged(Series.FLAKY_RERUNS, buckets(2.0, 2.0, 2.0, 2.0, 3.0))
    assert (worse.tier, worse.flat_baseline, worse.deviation) == (Tier.REPORT, True, None)
    assert "deviation flat baseline" in worse.text
    for newest in (2.0, 0.0):
        same = judged(Series.FLAKY_RERUNS, buckets(2.0, 2.0, 2.0, 2.0, newest))
        assert (same.tier, same.flat_baseline) == (Tier.OK, False)
    rate = judged(Series.CI_PASS_RATE, buckets(1.0, 1.0, 1.0, 1.0, 0.9))
    assert (rate.tier, rate.flat_baseline) == (Tier.REPORT, True)


# -- S-078-13 and S-078-14: the output -------------------------------------------------------------


def drifting() -> list[dict[str, Any]]:
    """A main that went red in the newest bucket, and a green newest bucket for reruns"""
    runs: list[dict[str, Any]] = []
    n = 0
    for k, passed in enumerate((9, 8, 9, 10)):
        for i in range(10):
            n += 1
            runs.append(run(n, middle(k) + i * 0.01, "success" if i < passed else "failure"))
        n += 1
        runs.append(run(n, middle(k), "success", branch="secret-branch", attempt=2 if k % 2 == 0 else 1))
    newest = [
        run(100, 3.1),
        run(101, 3.0),
        run(102, 2.9),
        run(103, 2.0, "failure"),
        run(104, 1.0, "failure"),  # ci.yml's newest failure
        run(105, 2.5, "timed_out", path=RELEASE),
        run(106, 2.4, "failure", path=LINT),
        run(107, 1.5, "failure", path=".github/workflows/evil.yml"),  # not on the default branch
        run(108, 1.4, "failure", path=".github/workflows/evil2.yml"),
        run(109, 1.3, "failure", path="dynamic/pages/pages-build-deployment"),
        run(110, 1.2, "success", branch="secret-branch"),
    ]
    return runs + newest


RUN_SERIES = '[trends]\nseries = ["ci_pass_rate", "flaky_reruns"]\nbaseline = 4\n'


# proves: S-169-23
def test_s078_13_one_line_per_series_with_tier_values_and_a_diagnosis(tmp_path: Path) -> None:
    repo = config(tmp_path, RUN_SERIES)
    code, out = ran(Runs(drifting()), Forge(), "o/r", "--repo-dir", str(repo), "--text")
    assert code == 0
    named, until, rate, flaky = out.splitlines()
    assert (named, until) == ("repo: o/r", "until: 2026-10-01T00:00:00+00:00")
    assert rate.startswith(
        "series: ci_pass_rate  tier: report  text: newest 30.0%, mean 90.0%, σ 8.2%, deviation 7.3σ"
        " over 4 buckets of 7d: "
    )
    # up to 3 workflows, most failed first, the newest on a tie: the files off the default branch are one
    assert rate.endswith(
        ": (other workflow) 3 failed, newest https://github.com/o/r/actions/runs/109;"
        " .github/workflows/ci.yml 2 failed, newest https://github.com/o/r/actions/runs/104;"
        " .github/workflows/lint.yml 1 failed, newest https://github.com/o/r/actions/runs/106"
    )
    # no diagnosis for ok
    assert flaky == (
        "series: flaky_reruns  tier: ok  text: newest 0.0, mean 0.5, σ 0.6, deviation 0.0σ over 4 buckets of 7d"
    )


def test_s078_13_json_gives_each_series_its_buckets_values(tmp_path: Path) -> None:
    repo = config(tmp_path, RUN_SERIES)
    code, out = ran(Runs(drifting()), Forge(), "o/r", "--repo", str(repo))
    found = json.loads(out)
    assert (code, found["command"], found["ok"]) == (0, "script trends", True)
    keys = ("repo", "until", "bucket_days", "baseline", "log_sigma", "report_sigma")
    assert [found[key] for key in keys] == ["o/r", END.isoformat(), 7, 4, 1.0, 2.0]
    rate, flaky = found["series"]
    assert (rate["series"], rate["tier"], rate["baseline_buckets"]) == ("ci_pass_rate", "report", 4)
    assert [b["value"] for b in rate["buckets"]] == [0.9, 0.8, 0.9, 1.0, 0.3]
    assert rate["buckets"][-1]["end"] == END.isoformat()
    assert rate["diagnosis"][1] == {"workflow": CI, "count": 2, "url": "https://github.com/o/r/actions/runs/104"}
    assert [b["value"] for b in flaky["buckets"]] == [1.0, 0.0, 1.0, 0.0, 0.0]
    assert flaky["diagnosis"] == []


def test_s078_13_a_pull_request_series_names_its_3_longest_by_number_and_hours() -> None:
    found = buckets(10.0, 12.0, 10.0, 12.0)
    found.append(Bucket(Window(at(5), at(4)), 40.0, pulls=((7, 20.0), (8, 60.0), (9, 40.0), (10, 5.0))))
    report = judged(Series.REVIEW_TIME, found)
    assert report.diagnosis == (SlowPull(8, 60.0), SlowPull(9, 40.0), SlowPull(7, 20.0))
    assert report.text.endswith(": #8 60.0 h, #9 40.0 h, #7 20.0 h")


def test_s078_14_no_title_body_or_branch_name_is_printed(tmp_path: Path) -> None:
    repo = config(tmp_path, RUN_SERIES)
    for form in ("--text", "--json"):
        _, out = ran(Runs(drifting()), Forge(), "o/r", "--repo-dir", str(repo), form)
        assert "(other workflow)" in out
        for text in ("Evil", "secret-branch", "evil.yml", "dynamic/pages"):
            assert text not in out


def test_s078_14_a_workflow_is_named_by_its_path_only_when_on_the_default_branch() -> None:
    files = frozenset({CI})
    assert workflow_name(run(1, 1), files) == CI
    assert workflow_name(run(1, 1, path=CI + "@refs/heads/main"), files) == CI
    assert workflow_name(run(1, 1, path=RELEASE), files) == "(other workflow)"


# -- S-078-15: the exit codes ----------------------------------------------------------------------


def test_s078_15_exit_0_with_and_without_a_drift(tmp_path: Path) -> None:
    repo = config(tmp_path, SECTION)
    steady = Runs([run(k, middle(k)) for k in range(5)])
    code, out = ran(steady, Forge(), "o/r", "--repo-dir", str(repo))
    assert (code, [s["tier"] for s in json.loads(out)["series"]]) == (0, ["ok"])
    config(tmp_path, RUN_SERIES)
    assert ran(Runs(drifting()), Forge(), "o/r", "--repo-dir", str(repo))[0] == 0


FIX = "add a [trends] section with its series to .github/shipmill.toml on the default branch"


@pytest.mark.parametrize(("body", "said"), [("", "has no [trends] section"), (None, "no ")])
def test_s078_15_no_section_or_no_config_exits_2_naming_the_fix_and_reads_nothing(
    tmp_path: Path, body: str | None, said: str
) -> None:
    repo = config(tmp_path, body or "")
    if body is None:
        (repo / ".github" / "shipmill.toml").unlink()
        at_origin_head(repo)
    code, out = ran(None, None, "o/r", "--repo-dir", str(repo))
    (refusal,) = json.loads(out)["refusals"]
    assert (code, refusal["code"]) == (2, "FAILED")
    assert said in refusal["message"] and ".github/shipmill.toml at origin/HEAD" in refusal["message"]
    assert refusal["fix"].startswith(FIX)


def test_s078_15_a_failed_gh_read_exits_2_with_no_partial_report(tmp_path: Path) -> None:
    repo = config(tmp_path, '[trends]\nseries = ["flaky_reruns", "lead_time"]\nbaseline = 4\n')
    code, out = ran(Runs([], broken=True), Forge(), "o/r", "--repo-dir", str(repo))
    found = json.loads(out)
    assert (code, "series" in found) == (2, False)
    assert "HTTP 404: Not Found" in found["refusals"][0]["message"]
    assert "check `gh auth status`" in found["refusals"][0]["fix"]


def test_s078_15_a_day_over_1000_runs_exits_2_naming_it(tmp_path: Path) -> None:
    repo = config(tmp_path, '[trends]\nseries = ["ci_pass_rate"]\nbaseline = 4\n')
    code, out = ran(Runs([], total=lambda s, e, n: 1001), Forge(), "o/r", "--repo-dir", str(repo))
    (refusal,) = json.loads(out)["refusals"]
    assert code == 2
    said = "more than 1,000 workflow runs created from 2026-08-27T00:00:00Z to 2026-08-28T00:00:00Z"
    assert said in refusal["message"]
    assert "take ci_pass_rate and flaky_reruns out of [trends] series" in refusal["fix"]
