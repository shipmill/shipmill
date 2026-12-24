"""Spec 078: a repo's CI and review series against their own recent past, each bucket's value from
the runs `forge.run_reads` read or the times `domain.measures.measured` and `domain.measures.weekly` give"""

import datetime as dt
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain.errors import ShipmillError
from shipmill.domain.measures.measured import Node, Window, span, timestamp


class Series(StrEnum):
    """A series the drift report compares with its own recent past"""

    CI_PASS_RATE = "ci_pass_rate"
    FLAKY_RERUNS = "flaky_reruns"
    REVIEW_TIME = "review_time"
    LEAD_TIME = "lead_time"


RUN_SERIES = frozenset({Series.CI_PASS_RATE, Series.FLAKY_RERUNS})
"""The series counted from workflow runs; the others are pull requests' times"""


class Tier(StrEnum):
    """How far a series' newest bucket is from its baseline, in the worse direction"""

    NO_DATA = "no data"
    OK = "ok"
    LOG = "log"
    REPORT = "report"


MIN_BASELINE = 4
"""The baseline buckets with a value a comparison needs"""
SHOWN = 3
"""The workflows or pull requests a diagnosis names"""
FAILED = frozenset({"failure", "timed_out"})
COUNTED = frozenset({"success", *FAILED})
OTHER = "(other workflow)"
"""A workflow whose file is not on the default branch: no name an outsider wrote is printed (D-16)"""


@dataclass(frozen=True, slots=True)
class Bucket:
    """A window's value, and what it counted, for the diagnosis: the failed or rerun-green runs, or
    each pull request's number and hours"""

    window: Window
    value: float | None
    runs: tuple[Node, ...] = ()
    pulls: tuple[tuple[int, float], ...] = ()


@dataclass(frozen=True, slots=True)
class WorkflowRuns:
    """A workflow's failed or rerun-green runs in the newest bucket, and the newest one's URL"""

    workflow: str
    count: int
    url: str | None


@dataclass(frozen=True, slots=True)
class SlowPull:
    number: int
    hours: float


@dataclass(frozen=True, slots=True)
class BucketValue:
    start: dt.datetime
    end: dt.datetime
    value: float | None


@dataclass(frozen=True, slots=True)
class Drift:
    """A series' newest bucket against the mean and sample standard deviation of its baseline
    buckets that have a value: `deviation` is its distance in the worse direction, in σ, null for no
    data and for a flat baseline the newest bucket is worse than; `text` says it in one line"""

    series: Series
    tier: Tier
    text: str
    newest: float | None
    mean: float | None
    sigma: float | None
    deviation: float | None
    flat_baseline: bool
    baseline_buckets: int
    buckets: tuple[BucketValue, ...]
    diagnosis: tuple[WorkflowRuns | SlowPull, ...]


def windows(end: dt.datetime, bucket_days: int, baseline: int) -> tuple[Window, ...]:
    """The baseline buckets, oldest first, then the newest one, which ends at end"""
    size = dt.timedelta(days=bucket_days)
    return tuple(Window(end - size * (back + 1), end - size * back) for back in range(baseline, -1, -1))


def default_run(run: Node, repo: str, branch: str) -> bool:
    head = (run.get("head_repository") or {}).get("full_name") or ""
    return run.get("head_branch") == branch and head.lower() == repo.lower()


def ci_pass_rate(runs: Sequence[Node], window: Window, repo: str, branch: str) -> Bucket:
    """The default branch's runs created in the window that concluded success, of those that
    concluded success, failure or timed_out"""
    counted = [
        r
        for r in runs
        if timestamp(r["created_at"]) in window
        and default_run(r, repo, branch)
        and r.get("status") == "completed"
        and r.get("conclusion") in COUNTED
    ]
    failed = tuple(r for r in counted if r["conclusion"] in FAILED)
    return Bucket(window, (len(counted) - len(failed)) / len(counted) if counted else None, runs=failed)


def flaky_reruns(runs: Sequence[Node], window: Window) -> Bucket:
    """The runs created in the window, on any branch, that were green only on a rerun"""
    mine = [r for r in runs if timestamp(r["created_at"]) in window]
    flaky = tuple(r for r in mine if (r.get("run_attempt") or 1) > 1 and r.get("conclusion") == "success")
    return Bucket(window, float(len(flaky)) if mine else None, runs=flaky)


def median_bucket(window: Window, found: Sequence[tuple[int, float]]) -> Bucket:
    return Bucket(window, statistics.median(h for _, h in found) if found else None, pulls=tuple(found))


def drift(
    series: Series,
    found: Sequence[Bucket],
    *,
    bucket_days: int,
    log_sigma: float,
    report_sigma: float,
    files: frozenset[str] = frozenset(),
) -> Drift:
    """The last bucket found against the ones before it. files are the default branch's workflow
    files, the ones a diagnosis names"""
    values = [b.value for b in found[:-1] if b.value is not None]
    newest = found[-1].value
    mean = sigma = deviation = None
    flat = False
    tier = Tier.NO_DATA
    if len(values) >= MIN_BASELINE:
        mean, sigma = statistics.mean(values), statistics.stdev(values)
        if newest is not None:
            worse_by = mean - newest if series is Series.CI_PASS_RATE else newest - mean
            flat = sigma == 0 and worse_by > 0
            if flat:
                tier = Tier.REPORT
            else:
                deviation = max(worse_by, 0.0) / sigma if sigma else 0.0
                tier = Tier.REPORT if deviation >= report_sigma else Tier.LOG if deviation >= log_sigma else Tier.OK
    diagnosis = diagnose(series, found[-1], files) if tier in (Tier.LOG, Tier.REPORT) else ()
    away = "flat baseline" if flat else "none" if deviation is None else f"{deviation:.1f}σ"
    text = (
        f"newest {shown(series, newest)}, mean {shown(series, mean)}, σ {shown(series, sigma)},"
        f" deviation {away} over {len(values)} buckets of {bucket_days}d"
    )
    if diagnosis:
        text += f": {diagnosis_text(series, diagnosis)}"
    buckets = tuple(BucketValue(b.window.start, b.window.end, b.value) for b in found)
    return Drift(series, tier, text, newest, mean, sigma, deviation, flat, len(values), buckets, diagnosis)


def workflow_name(run: Node, files: frozenset[str]) -> str:
    path = str(run.get("path") or "").split("@", 1)[0]
    return path if path in files else OTHER


def diagnose(series: Series, newest: Bucket, files: frozenset[str]) -> tuple[WorkflowRuns | SlowPull, ...]:
    """The newest bucket's up to 3 workflows by count, or pull requests by hours"""
    if series not in RUN_SERIES:
        longest = sorted(newest.pulls, key=lambda p: (-p[1], p[0]))[:SHOWN]
        return tuple(SlowPull(n, round(h, 1)) for n, h in longest)
    groups: dict[str, list[Node]] = {}
    for r in newest.runs:
        groups.setdefault(workflow_name(r, files), []).append(r)
    latest = {
        name: max(runs, key=lambda r: (timestamp(r["created_at"]), r.get("id") or 0)) for name, runs in groups.items()
    }
    ranked = sorted(groups, key=lambda n: (-len(groups[n]), -timestamp(latest[n]["created_at"]).timestamp(), n))
    return tuple(WorkflowRuns(n, len(groups[n]), latest[n].get("html_url")) for n in ranked[:SHOWN])


def shown(series: Series, value: float | None) -> str:
    """A series' value as a person reads it: a percent, a count, or a time"""
    if value is None:
        return "none"
    if series is Series.CI_PASS_RATE:
        return f"{value * 100:.1f}%"
    return f"{value:.1f}" if series is Series.FLAKY_RERUNS else span(value)


def diagnosis_text(series: Series, found: Sequence[WorkflowRuns | SlowPull]) -> str:
    what = "failed" if series is Series.CI_PASS_RATE else "green on a rerun"
    named = [
        f"#{d.number} {d.hours:.1f} h" if isinstance(d, SlowPull) else f"{d.workflow} {d.count} {what}, newest {d.url}"
        for d in found
    ]
    return ("; " if series in RUN_SERIES else ", ").join(named)


def reported(one: Drift, bucket_days: int) -> str:
    """What the watch's DRIFT row says of a series at the report tier (spec 078): the newest value
    against the mean, the deviation, and the diagnosis; nothing an issue's or a pull request's author
    wrote (D-16)"""
    if one.newest is None or one.mean is None or (one.deviation is None and not one.flat_baseline):
        raise ShipmillError(f"trends.py gave {one.series} at the report tier without its values")
    away = "flat baseline" if one.flat_baseline else f"{one.deviation:.1f}σ"
    text = (
        f"{shown(one.series, one.newest)} against mean {shown(one.series, one.mean)},"
        f" {away} over {one.baseline_buckets} buckets of {bucket_days}d"
    )
    return f"{text}: {diagnosis_text(one.series, one.diagnosis)}" if one.diagnosis else text
