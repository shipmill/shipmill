"""`shipmill script trends` (spec 078): a repo's CI and review series compared with their own recent
past, as the `[trends]` section of its checkout's config sets them. It writes nothing"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.domain.measures import drift
from shipmill.domain.measures.drift import RUN_SERIES, Bucket, Drift, Series
from shipmill.domain.measures.measured import Window, ending, lead_times
from shipmill.domain.measures.weekly import review_times
from shipmill.forge.graphql_pages import Runner, gh_graphql
from shipmill.forge.measure_reads import fetch
from shipmill.forge.run_reads import Command, bucket_runs, default_branch, run_command
from shipmill.policy import requires
from shipmill.policy.trends import TrendsConfig
from shipmill.store import checkout

NAME = "script trends"
HELP = "a repo's CI and review series against their own recent past, as its config's [trends] sets them"

FIX = (
    f"add a [trends] section with its series to {requires.FILE} on the default branch"
    f" (series = [{', '.join(f'"{s}"' for s in Series)}], spec 078)"
)


@dataclass(frozen=True, slots=True)
class Trends(ops.Result):
    """The newest bucket's end, the config's sizes and bands, and each series it names"""

    repo: str
    until: dt.datetime
    bucket_days: int
    baseline: int
    log_sigma: float
    report_sigma: float
    series: tuple[Drift, ...]


def read(
    repo: RepoName,
    config: TrendsConfig,
    end: dt.datetime,
    command: Command = run_command,
    graphql: Runner = gh_graphql,
) -> Trends:
    """Each series the config names, its newest bucket ending at end"""
    windows = drift.windows(end, config.bucket_days, config.baseline)
    found: dict[Series, list[Bucket]] = {}
    files: frozenset[str] = frozenset()
    if RUN_SERIES & set(config.series):
        branch = default_branch(graphql, repo)
        files = branch.workflows
        runs = [(bucket_runs(command, repo, w), w) for w in windows]
        found[Series.CI_PASS_RATE] = [drift.ci_pass_rate(r, w, repo.value, branch.name) for r, w in runs]
        found[Series.FLAKY_RERUNS] = [drift.flaky_reruns(r, w) for r, w in runs]
    if set(config.series) - RUN_SERIES:
        # one read over the whole span, split by bucket with the measures' own functions
        data = fetch(repo, Window(windows[0].start, end), frozenset(), "incident", "release-blocker", run=graphql)
        found[Series.REVIEW_TIME] = [drift.median_bucket(w, review_times(data, w)) for w in windows]
        found[Series.LEAD_TIME] = [drift.median_bucket(w, lead_times(data, w)) for w in windows]
    series = tuple(
        drift.drift(
            one,
            found[one],
            bucket_days=config.bucket_days,
            log_sigma=config.log_sigma,
            report_sigma=config.report_sigma,
            files=files,
        )
        for one in config.series
    )
    return Trends(
        NAME, repo.value, end, config.bucket_days, config.baseline, config.log_sigma, config.report_sigma, series
    )


def configured(root: Path) -> TrendsConfig:
    """`[trends]` of the checkout's config at origin/HEAD, read whole and strictly"""
    settings, where = checkout.landed_settings(root), f"{requires.FILE} at {checkout.ORIGIN_HEAD}"
    if settings is None:
        raise ShipmillError(f"no {where} in {root}", FIX)
    if settings.trends is None:
        raise ShipmillError(f"{where} has no [trends] section", FIX)
    return settings.trends


def run(argv: Sequence[str]) -> Trends:
    parser = arguments(NAME, f"Print {HELP}.")
    parser.add_argument("compared", metavar="owner/name", help="the repo to compare")
    parser.add_argument("--repo-dir", type=Path, dest="repo", help="the same as --repo, on the default branch")
    parser.add_argument("--until", help="the newest bucket's end: a date or a time with its offset (default now)")
    args = parser.parse_args(argv)
    try:
        repo = RepoName(args.compared)
        end = ending(args.until, dt.datetime.now(dt.UTC))
    except ShipmillError as exc:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, str(exc)) from exc
    return read(repo, configured(checkout.top(args.repo)), end)
