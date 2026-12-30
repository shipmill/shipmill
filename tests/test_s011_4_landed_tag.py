"""#2393, S-011-4 as amended: a failed release run whose land already pushed its version tag gets a BOT_FAILED
fix that names what is left of the release, never a rerun land refuses (`<tag> exists on origin already`)"""

import datetime as dt
import json
import subprocess
from collections.abc import Callable, Mapping, Sequence

import pytest

from shipmill.commands import state_watch
from shipmill.domain.gate import watch_tiers
from shipmill.domain.gate.watch_facts import Job, Run, Tag, WatchRefused
from shipmill.domain.gate.watch_row import WatchRow, made
from shipmill.domain.gate.watch_tiers import LandedReads, LandSteps
from shipmill.domain.release.lane import Lane
from shipmill.forge import watch_reads
from shipmill.policy.settings import load

NOW = dt.datetime(2026, 12, 28, 12, 0, tzinfo=dt.UTC)
GRACE = dt.timedelta(minutes=20)
REPO = "o/r"
RERUN = "gh run rerun 60 --failed -R o/r"  # the release run's rerun, which land refuses once its tag landed
STEPS = LandSteps("main", ("app 0.259.0", False), ("publish.yml",), ("move-major-tag.yml",))
PUBLISH = "gh workflow run publish.yml --ref main -f tag=v0.259.0 -R o/r"
AFTER = "once v0.259.0 is published, gh workflow run move-major-tag.yml --ref main -f tag=v0.259.0 -R o/r"
LEAD = "v0.259.0 is on origin already, so land refuses a rerun of run 60; finish the release instead: "
TAIL = "gh run view 60 --log-failed -R o/r shows where land stopped"


def run(status: str, conclusion: str, minutes_ago: int) -> Run:
    return Run(
        status,
        conclusion,
        NOW - dt.timedelta(minutes=minutes_ago),
        f"https://github.com/o/r/actions/runs/{minutes_ago}",
    )


FAILED = run("completed", "failure", 60)
RUNS = [FAILED, run("completed", "success", 300)]
LANDED = Tag("v0.259.0", NOW - dt.timedelta(minutes=30))  # pushed by the failed run's land
OLDER = Tag("v0.258.0", NOW - dt.timedelta(minutes=400))


def reads(
    tags: Sequence[Tag] = (LANDED, OLDER),
    publish: Mapping[str, WatchRow] | None = None,
    jobs: list[Job] | None = None,
    released: bool = True,
    on_tag: Sequence[Run] = (),
    steps: LandSteps | None = STEPS,
    asked: list[str] | None = None,
) -> LandedReads:
    """The reads a landed run's fix takes, each noted in asked when it is made"""
    said = [] if asked is None else asked

    def noted[T](what: str, value: T) -> Callable[[object], T]:
        def read(arg: object) -> T:
            said.append(f"{what} {arg}")
            return value

        return read

    return LandedReads(
        tags,
        {} if publish is None else publish,
        noted("jobs", jobs),
        noted("released", released),
        noted("runs_on", list(on_tag)),
        noted("steps", steps),
    )


def fix(landed: LandedReads | None, runs: list[Run] = RUNS) -> str | None:
    [row] = watch_tiers.bot_rows(runs, None, NOW, GRACE, "release.yml", REPO, landed)
    assert (row.state, row.subject, row.detail) == ("BOT_FAILED", "release.yml", f"failure: {FAILED.url}")
    return row.fix


def missing(tag: str = "v0.259.0") -> WatchRow:
    return made("NOT_PUBLISHED", tag, f"app {tag[1:]} missing from PyPI", f"find the publish run for {tag}")


def test_s011_4_a_failed_release_run_whose_tag_landed_names_what_is_left() -> None:
    """Run 47853791754's shape: land pushed v0.259.0, its publish run failed (PyPI 403), and land exited 2.
    The fix reruns the failed publish run publish_row's lookup finds, then the after_publish workflows"""
    publish_failed = run("completed", "failure", 25)
    asked: list[str] = []
    landed = reads(publish={"v0.259.0": missing()}, on_tag=(publish_failed,), asked=asked)
    assert fix(landed) == LEAD + "; ".join(["gh run rerun 25 --failed -R o/r", AFTER, TAIL])
    assert "jobs 60" in asked and "runs_on v0.259.0" in asked

    # no failed run on the tag (a dispatched run is on the branch, not the tag): start the publish again
    assert fix(reads(publish={"v0.259.0": missing()})) == LEAD + "; ".join([PUBLISH, AFTER, TAIL])
    # the tag outside the publish rows the report read: the same
    assert fix(reads()) == LEAD + "; ".join([PUBLISH, AFTER, TAIL])
    # PyPI lists it: only the after_publish workflows are left
    listed = made("PUBLISHED", "v0.259.0", "app 0.259.0 on PyPI")
    assert fix(reads(publish={"v0.259.0": listed})) == LEAD + "; ".join([AFTER, TAIL])
    # a lane with no workflows: only land's error is left to read
    bare = LandSteps("main", None, (), ())
    assert fix(reads(steps=bare)) == LEAD + TAIL
    # no lane the policy enables cuts the tag: the fix still never reruns the release run
    unknown = fix(reads(steps=None))
    assert unknown is not None and unknown.startswith(LEAD) and RERUN not in unknown


def test_s011_4_a_landed_run_without_its_github_release_names_the_release_first() -> None:
    """Run 50088035507's shape: land pushed v0.339.0, then `gh release create` got HTTP 500, so it never
    started publish.yml: the release from the tag's notes, then the dispatch, then after_publish"""
    tag = Tag("v0.339.0", NOW - dt.timedelta(minutes=30))
    steps = LandSteps("main", ("app 0.339.0", False), ("publish.yml",), ("move-major-tag.yml",))
    asked: list[str] = []
    got = fix(reads(tags=(tag,), released=False, steps=steps, asked=asked))
    notes = "shipmill notes --version 0.339.0 > v0.339.0-notes.md, then gh release create v0.339.0 -R o/r"
    notes += " --verify-tag --title 'app 0.339.0' --notes-file v0.339.0-notes.md"
    assert got == (
        "v0.339.0 is on origin already, so land refuses a rerun of run 60; finish the release instead: "
        + "; ".join(
            [
                notes,
                "gh workflow run publish.yml --ref main -f tag=v0.339.0 -R o/r",
                "once v0.339.0 is published, gh workflow run move-major-tag.yml --ref main -f tag=v0.339.0 -R o/r",
                TAIL,
            ]
        )
    )
    assert "released v0.339.0" in asked
    # a pre-release's GitHub release is marked so, as land makes it
    rc = Tag("v0.340.0rc1", NOW - dt.timedelta(minutes=30))
    pre = LandSteps("main", ("app 0.340.0rc1", True), (), ())
    got = fix(reads(tags=(rc,), released=False, steps=pre))
    assert got is not None and "--notes-file v0.340.0rc1-notes.md --prerelease; " in got
    # a lane that makes no GitHub release never asks for one
    asked.clear()
    fix(reads(released=False, steps=LandSteps("main", None, ("publish.yml",), ()), asked=asked))
    assert not any(a.startswith("released") for a in asked)


def test_s011_4_a_landed_runs_fix_waits_while_its_publish_may_still_run() -> None:
    """Within the publish grace period publish_row reads PUBLISHING: wait for the run, never rerun it"""
    publishing = made("PUBLISHING", "v0.259.0", "tagged 5 min ago")
    got = fix(reads(publish={"v0.259.0": publishing}))
    wait = "wait for its publish.yml run to finish (tagged 5 min ago)"
    assert got == LEAD + "; ".join([wait, AFTER, TAIL])


def test_s011_4_a_landed_run_whose_only_failed_jobs_follow_land_keeps_the_rerun() -> None:
    """land.yml's close-proposal, cleanup, upgrade and milestone jobs each need land, so when only they
    failed the rerun reruns them alone and is safe; when land itself failed it is refused"""
    after = [
        Job("prepare / prepare", "completed", None, "success"),
        Job("land / land", "completed", None, "success"),
        Job("land / upgrade", "completed", None, "failure"),
        Job("land / milestone", "completed", None, "skipped"),
    ]
    asked: list[str] = []
    assert fix(reads(jobs=after, asked=asked)) == RERUN
    assert asked == ["jobs 60"]  # nothing else is read for a rerun

    # land failed, and cleanup (if: always()) with it: the landed fix
    at_land = [
        Job("land / land", "completed", None, "failure"),
        Job("land / cleanup", "completed", None, "failure"),
        Job("land / upgrade", "completed", None, "skipped"),
    ]
    got = fix(reads(jobs=at_land))
    assert got is not None and got.startswith(LEAD)
    # jobs GitHub wouldn't show, or none failed: never a guess that the rerun is safe
    for jobs in (None, [Job("land / land", "completed", None, "success")]):
        got = fix(reads(jobs=jobs))
        assert got is not None and got.startswith(LEAD)


def test_s011_4_a_run_that_failed_before_its_tag_reached_origin_keeps_the_rerun() -> None:
    """No tag of the failed run's own: the rerun, as before, and none of the landed reads is made"""
    asked: list[str] = []
    assert fix(reads(tags=(OLDER,), asked=asked)) == RERUN
    assert asked == []
    # a tag whose release commit was made on another run's head is that run's, not the failed one's
    other = [Job("land / land", "completed", None, "failure", "b" * 40)]
    assert fix(reads(tags=(Tag("v0.259.0", LANDED.created, "a" * 40),), jobs=other, asked=asked)) == RERUN
    assert asked == ["jobs 60"]
    asked.clear()
    # without the landed reads (the sweep, which reads no tag) the rerun
    assert fix(None) == RERUN
    # OPERATE_FAILED keeps its rerun whatever the release tags say
    [row] = watch_tiers.operate_rows(RUNS, "ops.yml", REPO)
    assert row.fix == RERUN
    # a landed run whose URL names no run is refused, never guessed
    nameless = Run("completed", "failure", FAILED.created, "run-5")
    with pytest.raises(WatchRefused):
        watch_tiers.bot_rows([nameless], None, NOW, GRACE, "release.yml", REPO, reads())


POLICY = """name = "app"
mode = "release"
version_files = "none"

[changelog]
style = "keep-a-changelog"

[bump]
from = "headings"
major = ["Breaking"]
minor = ["Added"]
patch = ["Fixed"]

[lanes.stable]
quiet_minutes = 30
github_release = true
dispatch = ["publish.yml"]
after_publish = ["move-major-tag.yml"]

[lanes.hotfix]
github_release = true
dispatch = ["publish.yml", "notify.yml"]

[lanes.rc]
schedule = ["Mon 07:00 UTC"]
dispatch = ["publish.yml"]
"""


def test_s011_4_the_landed_steps_come_from_the_policy_lanes_that_cut_the_tag() -> None:
    """The release workflow's names are the policy's, never hardcoded: a stable version is the stable
    lane's or a hotfix, each workflow once; a pre-release the rc lane's; a .devN the dev lane's"""
    assert watch_tiers.tag_lanes("v1.2.0") == (Lane.STABLE, Lane.HOTFIX)
    assert watch_tiers.tag_lanes("v1.2.0rc1") == (Lane.RC,)
    assert watch_tiers.tag_lanes("v1.2.0rc1.dev4") == (Lane.DEV,)
    settings = load(POLICY, "x")
    assert state_watch.land_steps(settings, "v1.2.0") == LandSteps(
        "main", ("app 1.2.0", False), ("publish.yml", "notify.yml"), ("move-major-tag.yml",)
    )
    assert state_watch.land_steps(settings, "v1.3.0rc2") == LandSteps("main", None, ("publish.yml",), ())
    assert state_watch.land_steps(settings, "v1.3.0.dev7") is None  # no dev lane
    assert state_watch.land_steps(None, "v1.2.0") is None


def answered(code: int, out: str = "", err: str = "") -> Callable[[list[str]], subprocess.CompletedProcess[str]]:
    def answer(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, code, out, err)

    return answer


def checked(cmd: Sequence[str], proc: subprocess.CompletedProcess[str]) -> str:
    if proc.returncode != 0:
        raise WatchRefused(f"{' '.join(cmd)}: {proc.stderr}")
    return proc.stdout


def test_s011_4_the_landed_reads_go_through_the_forge() -> None:
    """A tag's GitHub release, GitHub's 404 being none, and a failed run's jobs with their conclusions"""
    assert watch_reads.release_exists(answered(0, "v1.2.0\n"), checked, REPO, "v1.2.0") is True
    gone = answered(1, err="gh: Not Found (HTTP 404)")
    assert watch_reads.release_exists(gone, checked, REPO, "v1.2.0") is False
    with pytest.raises(WatchRefused):  # any other failure stops the watch
        watch_reads.release_exists(answered(1, err="gh: Server Error (HTTP 502)"), checked, REPO, "v1.2.0")
    lines = [
        {"name": "land / land", "status": "completed", "conclusion": "failure", "started_at": "2026-12-28T11:00:00Z"},
        {"name": "land / upgrade", "status": "completed", "conclusion": None, "started_at": None},
    ]
    out = "\n".join(json.dumps(line) for line in lines)
    assert watch_reads.fetch_jobs(answered(0, out), checked, REPO, 60) == [
        Job("land / land", "completed", dt.datetime(2026, 12, 28, 11, 0, tzinfo=dt.UTC), "failure"),
        Job("land / upgrade", "completed", None, ""),
    ]
