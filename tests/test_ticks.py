"""Spec 015: the schedule `shipmill init` derives from the policy, `init --caller`, and
doctor's schedule check"""

import datetime as dt
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.caller import CALLER
from shipmill.policy import read_settings
from shipmill.policy.schedule import Window
from shipmill.policy.table import CONFIG_PATH
from shipmill.policy.ticks import HOURLY, Tick, Ticks, crons, missing, needed

from .conftest import POLICY, Repo
from .connecting import init_caller, main
from .doctoring import doctor
from .moved_commands import text
from .release_commands import release as released

# a Friday, sixteen days before Europe/Kyiv leaves summer time
TODAY = dt.date(2026, 10, 9)
HEAD = POLICY.split("[lanes.dev]", 1)[0]
GOLDEN = Path(__file__).parent / "golden" / "release.yml"


def _policy(repo: Repo, lanes: str, head: str = HEAD) -> None:
    repo.write(str(CONFIG_PATH), head + lanes)


def _written(repo: Repo) -> str:
    init_caller(repo.root, "ci.yml", force=True, today=TODAY)
    return (repo.root / CALLER).read_text(encoding="utf-8")


def _schedule(repo: Repo) -> list[str]:
    return [f"{c.status} {c.detail}" for c in doctor(repo.root, repo.github, today=TODAY) if c.name == "schedule"]


HOURLY_POLICIES = {
    "milestone on rc": '[lanes.rc]\nschedule = ["Mon-Fri 07:00 UTC"]\nmilestone = true\n',
    "milestone on dev": "[lanes.dev]\nquiet_minutes = 30\nmilestone = true\n",
    "milestone without a schedule": "[lanes.rc]\nmilestone = true\n",
    "a promoting stable lane on quiet_minutes": (
        '[lanes.rc]\nschedule = ["Mon-Fri 07:00 UTC"]\n\n[lanes.stable]\npromote_from = "rc"\nquiet_minutes = 60\n'
    ),
    "a promoting stable lane on quiet_minutes = 0": (
        '[lanes.rc]\nschedule = ["Mon 07:00 UTC"]\n\n[lanes.stable]\npromote_from = "rc"\nquiet_minutes = 0\n'
    ),
}


@pytest.mark.parametrize("lanes", HOURLY_POLICIES.values(), ids=HOURLY_POLICIES.keys())
def test_s015_5_a_trigger_that_needs_polling_gets_the_hourly_tick(repo: Repo, lanes: str) -> None:
    _policy(repo, lanes + "\n[lanes.hotfix]\n")
    text = _written(repo)
    assert crons(text) == ("7 * * * *",)
    # the hourly block is the one init always wrote
    assert (
        '  schedule:\n    - cron: "7 * * * *" # hourly: the policy decides whether a lane\'s window is open\n' in text
    )
    assert needed(repo.policy, TODAY) == Ticks(hourly=True)


def test_s015_7_the_starting_policy_needs_no_tick_so_init_writes_none(repo: Repo) -> None:
    """init derives the schedule from the policy it writes, whose lanes since spec 029 are a
    stable lane on quiet_minutes and the hotfix lane: no schedule, else the file init always wrote"""
    unscheduled = re.sub(r"  schedule:\n    - cron: .*\n", "", GOLDEN.read_text(encoding="utf-8"))
    assert main(["--repo", str(repo.root), "init", "--force"]) == 0
    assert (repo.root / CALLER).read_text(encoding="utf-8") == unscheduled
    assert main(["--repo", str(repo.root), "init", "--caller", "--force"]) == 0
    assert (repo.root / CALLER).read_text(encoding="utf-8") == unscheduled


WINDOWS = [
    (['"Mon-Fri 07:00 UTC"'], ["0 7 * * 1,2,3,4,5"]),
    (['"Mon-Fri 07:00 Europe/Kyiv"'], ["0 4 * * 1,2,3,4,5", "0 5 * * 1,2,3,4,5"]),
    (['"Mon 01:00 Asia/Tokyo"'], ["0 16 * * 0"]),
    # America/New_York's evening falls on the next UTC day
    (['"Fri 21:30 America/New_York"'], ["30 1 * * 6", "30 2 * * 6"]),
    (['"Mon 07:00 UTC"', '"Fri 07:00 UTC"'], ["0 7 * * 1,5"]),
    (['"Mon-Fri 07:00 UTC"', '"Mon 07:00 UTC"'], ["0 7 * * 1,2,3,4,5"]),
    (['"daily 09:30 UTC"', '"Wed 04:00 UTC"'], ["0 4 * * 3", "30 9 * * 0,1,2,3,4,5,6"]),
    (['"Mon 07:15 UTC"', '"Mon 07:00 UTC"'], ["0 7 * * 1", "15 7 * * 1"]),
]


@pytest.mark.parametrize(("windows", "lines"), WINDOWS)
def test_s015_6_a_schedule_only_policy_gets_a_cron_per_window_time(
    repo: Repo, windows: list[str], lines: list[str]
) -> None:
    _policy(repo, f"[lanes.rc]\nschedule = [{', '.join(windows)}]\n\n[lanes.hotfix]\n")
    text = _written(repo)
    assert list(crons(text)) == lines
    assert "shipmill derived these from the policy's windows" in text
    assert "init --caller --force" in text


def test_s015_6_two_lanes_whose_windows_share_a_utc_time_give_one_line(repo: Repo) -> None:
    """quiet_minutes on a lane that doesn't promote, and a stable lane that promotes on its
    schedule only, still narrow the schedule to the windows'"""
    _policy(
        repo,
        "[lanes.dev]\nquiet_minutes = 30\n\n"
        '[lanes.rc]\nschedule = ["Mon-Fri 07:00 Europe/Kyiv"]\n\n'
        '[lanes.stable]\npromote_from = "rc"\nschedule = ["Mon 04:00 UTC"]\n\n'
        "[lanes.hotfix]\n",
    )
    assert list(crons(_written(repo))) == ["0 4 * * 1,2,3,4,5", "0 5 * * 1,2,3,4,5"]


def test_s015_6_the_year_from_the_given_date_decides_the_offsets() -> None:
    """Asia/Tokyo has no daylight saving time; Europe/Kyiv yields both of its offsets from
    any day of the year"""
    for day in (TODAY, dt.date(2027, 1, 15), dt.date(2027, 6, 1)):
        policy = read_settings(_raw('[lanes.rc]\nschedule = ["Mon-Fri 07:00 Europe/Kyiv"]\n'), "x")
        assert needed(policy, day).lines() == ("0 4 * * 1,2,3,4,5", "0 5 * * 1,2,3,4,5")
    assert Window.parse("Mon 01:00 Asia/Tokyo").start_on(dt.date(2026, 10, 12)) == dt.datetime(
        2026, 10, 11, 16, tzinfo=dt.UTC
    )
    assert Window.parse("Mon 01:00 Asia/Tokyo").start_on(dt.date(2026, 10, 13)) is None


def test_s015_6_the_days_after_the_given_date_decide_the_offsets_not_those_before() -> None:
    """America/Mexico_City left daylight saving time on 2022-10-30: from 2023-03-01 on, a
    Monday 07:00 there is 13:00 UTC only, though the year before it also gave 12:00"""
    policy = read_settings(_raw('[lanes.rc]\nschedule = ["Mon 07:00 America/Mexico_City"]\n'), "x")
    assert needed(policy, dt.date(2023, 3, 1)).lines() == ("0 13 * * 1",)
    assert needed(policy, dt.date(2022, 3, 1)).lines() == ("0 12 * * 1", "0 13 * * 1")


def _raw(lanes: str) -> dict[str, Any]:
    return tomllib.loads(HEAD + lanes)


NO_TICK = {
    "quiet_minutes only": "[lanes.dev]\nquiet_minutes = 30\n",
    "by hand only": "[lanes.rc]\n",
    "a stable lane on quiet_minutes that doesn't promote": "[lanes.stable]\nquiet_minutes = 30\n",
    "a promoting stable lane without a trigger": '[lanes.rc]\n\n[lanes.stable]\npromote_from = "rc"\n',
}


@pytest.mark.parametrize("lanes", NO_TICK.values(), ids=NO_TICK.keys())
def test_s015_7_a_push_driven_policy_gets_no_schedule_key(repo: Repo, lanes: str) -> None:
    _policy(repo, lanes + "\n[lanes.hotfix]\n", head=HEAD.replace('branch = "main"', 'branch = "trunk"'))
    text = _written(repo)
    assert "schedule" not in text and "cron" not in text
    assert "on:\n  push:\n    branches: [trunk]\n  workflow_dispatch:\n    inputs:\n      lane:\n" in text
    for name in ("lane", "dry-run", "hotfix-prs", "hotfix-from"):
        assert f"      {name}:\n        description:" in text.split("workflow_dispatch:", 1)[1].split("permissions:")[0]
    # apart from the schedule block and the branch, the file is the one init always wrote
    golden = GOLDEN.read_text(encoding="utf-8").replace("branches: [main]", "branches: [trunk]")
    assert text == re.sub(r"  schedule:\n    - cron: .*\n", "", golden)


def _ours(path: Path) -> bool:
    """A file of the checkout, outside .git"""
    return path.is_file() and ".git" not in path.parts


def test_s015_8_init_caller_writes_only_the_release_workflow_from_the_policy(repo: Repo) -> None:
    _policy(repo, '[lanes.rc]\nschedule = ["Mon-Fri 07:00 UTC"]\n\n[lanes.hotfix]\n')
    before = {p.relative_to(repo.root): p.read_bytes() for p in repo.root.rglob("*") if _ours(p)}
    argv = ["--repo", str(repo.root), "init", "--caller", "--ci", "checks.yml", "--runs-on", "self-hosted"]
    assert main(argv) == 0
    after = {p.relative_to(repo.root): p.read_bytes() for p in repo.root.rglob("*") if _ours(p)}
    assert after.keys() - before.keys() == {CALLER}
    assert {path: after[path] for path in before} == before
    text = repo.read(str(CALLER))
    assert "uses: ./.github/workflows/checks.yml" in text
    assert text.count("      runs-on: self-hosted\n") == 2
    assert crons(text) == ("0 7 * * 1,2,3,4,5",)


def test_s015_8_init_caller_refuses_an_existing_release_workflow_without_force(repo: Repo) -> None:
    repo.write(str(CALLER), "hand-written\n")
    with pytest.raises(ShipmillError, match=re.escape(f"{CALLER} exists; pass --force to overwrite")):
        main(["--repo", str(repo.root), "init", "--caller"])
    assert repo.read(str(CALLER)) == "hand-written\n"
    assert main(["--repo", str(repo.root), "init", "--caller", "--force"]) == 0
    assert repo.read(str(CALLER)).startswith("name: Release\n")


def test_s015_8_init_caller_exits_2_without_a_policy(repo: Repo) -> None:
    (repo.root / CONFIG_PATH).unlink()
    argv = [sys.executable, "-m", "shipmill", "--repo", str(repo.root), "init", "--caller"]
    out = subprocess.run(argv, capture_output=True, text=True, check=False)
    assert out.returncode == 2
    assert "no settings at" in out.stdout
    assert not (repo.root / CALLER).exists() and not (repo.root / CONFIG_PATH).exists()


def test_s015_8_init_caller_refuses_a_policy_that_does_not_load_with_its_error(repo: Repo) -> None:
    _policy(repo, '[lanes.rc]\nschedule = ["Mon-Fri 7am UTC"]\n')
    with pytest.raises(ShipmillError, match="a window is '<days> HH:MM <zone>'"):
        main(["--repo", str(repo.root), "init", "--caller"])
    assert not (repo.root / CALLER).exists()


@pytest.mark.parametrize("flag", ["--operate", "--no-fragments"])
def test_s015_8_init_caller_exits_2_with_operate_or_no_fragments(repo: Repo, flag: str) -> None:
    argv = [sys.executable, "-m", "shipmill", "--repo", str(repo.root), "init", "--caller", flag]
    out = subprocess.run(argv, capture_output=True, text=True, check=False)
    assert out.returncode == 2
    assert f"drop {flag}" in out.stdout
    assert sorted(p.name for p in (repo.root / ".github").iterdir()) == ["shipmill.toml"]


def _release(*lines: str) -> str:
    schedule = "".join(f'    - cron: "{line}"\n' for line in lines)
    golden = GOLDEN.read_text(encoding="utf-8")
    return re.sub(r"  schedule:\n    - cron: .*\n", f"  schedule:\n{schedule}" if lines else "", golden)


def test_s015_9_doctor_warns_naming_each_missing_cron_and_the_fix(repo: Repo) -> None:
    _policy(repo, '[lanes.rc]\nschedule = ["Mon-Fri 07:00 Europe/Kyiv", "Sat 12:00 UTC"]\n\n[lanes.hotfix]\n')
    repo.write(str(CALLER), _release("0 5 * * 1,2,3,4,5"))
    [check] = _schedule(repo)
    assert check.startswith("WARN ")
    assert '"0 4 * * 1,2,3,4,5", "0 12 * * 6"' in check
    assert '"0 5 * * 1,2,3,4,5"' not in check
    assert "init --caller --force" in check


def test_s015_9_doctor_warns_when_the_hourly_tick_is_needed_and_missing(repo: Repo) -> None:
    _policy(repo, '[lanes.rc]\nschedule = ["Mon 07:00 UTC"]\nmilestone = true\n')
    repo.write(str(CALLER), _release("0 7 * * 1"))
    [check] = _schedule(repo)
    assert check.startswith("WARN ") and f'"{HOURLY}"' in check and "init --caller --force" in check
    repo.write(str(CALLER), _release())
    [check] = _schedule(repo)
    assert check.startswith("WARN ") and f'"{HOURLY}"' in check


@pytest.mark.parametrize(
    ("lines", "milestone"),
    [
        (["13 * * * *"], False),  # any minute counts as the hourly tick
        (["13 * * * *"], True),
        (["7 * * * *", "0 3 * * 2"], False),
        (["7 * * * *", "0 3 * * 2"], True),
        (["0 4 * * 1,2,3,4,5", "0 5 * * 1,2,3,4,5", "0 12 * * 6", "30 22 * * 0"], False),  # extras included
        (["0 4 * * 1-5", "0 5 * * 1,2,3", "0 5 * * 4,5", "0 12 * * *"], False),  # the same days in other forms
    ],
)
def test_s015_9_doctor_gives_no_warn_for_an_hourly_tick_or_every_needed_line(
    repo: Repo, lines: list[str], milestone: bool
) -> None:
    flag = "milestone = true\n" if milestone else ""
    _policy(repo, f'[lanes.rc]\nschedule = ["Mon-Fri 07:00 Europe/Kyiv", "Sat 12:00 UTC"]\n{flag}\n[lanes.hotfix]\n')
    repo.write(str(CALLER), _release(*lines))
    [check] = _schedule(repo)
    assert check.startswith("PASS "), check


def test_s015_9_doctor_gives_no_warn_for_a_tick_a_push_driven_policy_does_not_need(repo: Repo) -> None:
    """D-9: an extra tick costs minutes, not releases"""
    _policy(repo, "[lanes.dev]\nquiet_minutes = 30\n")
    for lines in ((), ("7 * * * *",), ("0 4 * * 1",)):
        repo.write(str(CALLER), _release(*lines))
        assert _schedule(repo) == ["PASS the policy needs no scheduled tick: a push or a person starts each run"]


def test_s015_9_init_caller_writes_what_doctor_passes(repo: Repo) -> None:
    for lanes in (*HOURLY_POLICIES.values(), '[lanes.rc]\nschedule = ["Mon-Fri 07:00 Europe/Kyiv"]\n'):
        _policy(repo, lanes)
        _written(repo)
        [check] = _schedule(repo)
        assert check.startswith("PASS "), check


def test_doctor_leaves_a_missing_release_workflow_to_the_workflow_check(repo: Repo) -> None:
    checks = doctor(repo.root, repo.github, today=TODAY)
    assert [c.status for c in checks if c.name == "workflow"] == ["FAIL"]
    assert not [c for c in checks if c.name == "schedule"]


def test_852_doctor_needs_no_release_workflow_with_releases_off(repo: Repo) -> None:
    _policy(repo, "[lanes.dev]\nquiet_minutes = 30\n", HEAD.replace('mode = "release"', 'mode = "off"'))
    checks = doctor(repo.root, repo.github, today=TODAY)
    workflow = [(c.status, c.detail) for c in checks if c.name == "workflow"]
    assert workflow == [("PASS", f'releases off (mode = "off"): no {CALLER} needed')]
    # a release.yml that exists is checked as before under mode = "off"
    repo.write(str(CALLER), "on: push\n")
    checks = doctor(repo.root, repo.github, today=TODAY)
    assert [c.status for c in checks if c.name == "workflow"] == ["FAIL"]


AGENTS_ONLY = (
    'name = "demo"\nmode = "off"\n\n[agents]\nprompt = "/github-issue-triage"\nmode = "headless"\napp_id = 1\n'
)


def test_856_doctor_passes_an_agents_only_config_with_a_note_for_each_release_table(repo: Repo) -> None:
    repo.write(str(CONFIG_PATH), AGENTS_ONLY)
    checks = doctor(repo.root, repo.github, today=TODAY)
    found = {c.name: (c.status, c.detail) for c in checks}
    assert not [c for c in checks if "changelog-fragments" in c.detail]  # an upgrade that has no [changelog] to add to
    assert found["policy"] == ("PASS", ".github/shipmill.toml, mode off, lanes none")
    assert found["changelog"] == ("PASS", 'releases off (mode = "off"): no [changelog]')
    assert found["version"] == ("PASS", 'releases off (mode = "off"): no version_files')
    assert found["workflow"] == ("PASS", f'releases off (mode = "off"): no {CALLER} needed')
    assert "bump" not in found


def test_856_doctor_checks_a_changelog_that_is_there_with_releases_off(repo: Repo) -> None:
    _policy(repo, "[lanes.dev]\nquiet_minutes = 30\n", HEAD.replace('mode = "release"', 'mode = "off"'))
    (repo.root / "CHANGELOG.md").unlink()
    found = [(c.status, c.detail) for c in doctor(repo.root, repo.github, today=TODAY) if c.name == "changelog"]
    assert found == [("FAIL", "no CHANGELOG.md")]


def test_856_a_release_command_refuses_naming_the_table_releases_off_leaves_out(repo: Repo) -> None:
    repo.write(str(CONFIG_PATH), AGENTS_ONLY)
    repo.git.run("commit", "-qam", "agents only")
    refusal = 'shipmill: releases off (mode = "off"): the config has no [changelog], which this command reads'
    prepare = ["prepare", "--lane", "dev", "--version", "1.0.1.dev1", "--base", "HEAD"]
    for command in (["notes", "--version", "1.0.0"], prepare):
        argv = [sys.executable, "-m", "shipmill", "--repo", str(repo.root), *command]
        out = subprocess.run(argv, capture_output=True, text=True, check=False)
        assert (out.returncode, out.stderr) == (2, refusal + "; add [changelog] to release\n")
    # settle-minutes, run as the workflow does (gh links the default changelog), prints 0, and plan skips
    argv = [sys.executable, "-m", "shipmill", "--repo", str(repo.root), "settle-minutes"]
    out = subprocess.run(argv, capture_output=True, text=True, check=False)
    assert (out.returncode, out.stdout) == (0, "0\n"), out.stderr
    assert json.loads(text(released(repo, "plan", "--event", "push")))["action"] == "skip"


def test_crons_reads_quoted_and_bare_lines_with_comments() -> None:
    text = "on:\n  schedule:\n    - cron: \"7 * * * *\" # hourly\n    - cron: '0  4 * * 1'\n    - cron: 30 2 * * 6\n"
    assert crons(text) == ("7 * * * *", "0 4 * * 1", "30 2 * * 6")


def test_a_cron_of_another_form_covers_no_window() -> None:
    needs = Ticks(hourly=False, windows=(Tick(0, 7, (1,)),))
    assert missing(needs, ["0 7 1 * 1", "0 7 * * MON", "*/5 7 * * 1", "0 7 * * 2"]) == ("0 7 * * 1",)
    assert missing(needs, ["0 7 * * 7-7", "0 8 * * 1"]) == ("0 7 * * 1",)
    assert missing(needs, ["0 7 * * 0-1"]) == ()
    assert missing(needs, ["*/10 * * * *"]) == ()


def test_a_cron_off_the_clock_covers_no_tick_but_the_last_minute_of_the_day_does() -> None:
    """A workflow's cron at minute 60 or hour 24 is no time of day: it covers nothing, not
    even a tick written the same, and doctor still names the line the policy needs"""
    seven = Ticks(hourly=False, windows=(Tick(0, 7, (1,)),))
    assert missing(seven, ["60 7 * * *", "0 24 * * *"]) == ("0 7 * * 1",)
    same = Ticks(hourly=False, windows=(Tick(60, 7, (1,)), Tick(0, 24, (1,)), Tick(59, 23, (1,))))
    assert missing(same, ["60 7 * * *", "0 24 * * *", "59 23 * * *"]) == ("60 7 * * 1", "0 24 * * 1")


@pytest.mark.parametrize("weekdays", ["1-7", "0-7", "5-7", "5,6,7"])
def test_a_weekday_7_in_a_cron_reads_as_sunday(weekdays: str) -> None:
    needs = Ticks(hourly=False, windows=(Tick(0, 7, (0, 5, 6)),))
    assert missing(needs, [f"0 7 * * {weekdays}"]) == ()
