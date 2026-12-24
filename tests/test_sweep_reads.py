"""#2494: watch_state.py --sweep runs only the reads its timed rows need (SWEPT_READS), never the
whole report, and gives the same rows the full report gives in those states; run as the gate runs
it, with a fake gh on PATH that logs every call"""

import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill import walk as gate_walk
from shipmill.findings import Finding
from shipmill.forge import watch_reads
from shipmill.gate import parse_findings

from . import configs, watch_out
from .test_watch_feedback import calls, feedback_host
from .test_watch_gate_idle import Host

BOT = "shipmill-app[bot]"
MARKER = configs.upgrade("land-window", "1.2.3")  # its pair, as GhCli posts it
# answers the reads of the open shipmill-upgrade issues (FAKE_UPGRADES), their comments, the
# pull requests of their branches, and the GraphQL read of their openers (FAKE_OPENERS), logs
# every call (one the next fake logs itself, with FAKE_NEXT_LOGS, only there), and hands the rest
# to the next fake (FAKE_NEXT)
UPGRADE_GH = """#!{python}
import json, os, re, subprocess, sys
args = sys.argv[1:]
joined = " ".join(args)
mine = args[:2] == ["issue", "list"] and "shipmill-upgrade" in args
mine = mine or (args[:2] == ["pr", "list"] and "--head" in args)
mine = mine or (args[:2] == ["api", "--paginate"] and "/comments" in joined)
mine = mine or (args[:2] == ["api", "graphql"] and "issue(number:" in joined)
if mine or not os.environ.get("FAKE_NEXT_LOGS"):
    with open(os.environ["FAKE_LOG"], "a") as log:
        log.write(json.dumps(args) + "\\n")
if args[:2] == ["issue", "list"] and "shipmill-upgrade" in args:
    print(os.environ.get("FAKE_UPGRADES", "[]"))
elif args[:2] == ["api", "--paginate"] and "/comments" in joined:
    pass  # no comment
elif args[:2] == ["pr", "list"] and "--head" in args:
    print("[]")
elif args[:2] == ["api", "graphql"] and "issue(number:" in joined:
    openers = json.loads(os.environ["FAKE_OPENERS"])
    repository = {"n" + n: openers[n] for n in re.findall(r"n(\\d+): issue\\(number:", joined)}
    print(json.dumps({"data": {"repository": repository}}))
else:
    sys.exit(subprocess.run([sys.executable, os.environ["FAKE_NEXT"], *args]).returncode)
"""


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return watch_out


def upgrade(number: int) -> dict[str, Any]:
    """One open shipmill-upgrade issue as gh issue list --json prints it"""
    return {
        "number": number,
        "title": "SECRET",
        "body": configs.upgrade("land-window", "1.2.3", "SECRET"),
        "createdAt": "2026-11-18T10:00:00Z",
        "closedAt": None,
        "stateReason": None,
        "author": {"login": "amy"},
        "labels": [{"name": "shipmill-upgrade"}],
        "closedByPullRequestsReferences": [],
    }


def opener(association: str, login: str = "amy", kind: str = "User", body: str = MARKER) -> dict[str, Any]:
    """An upgrade issue's opener as upgrade_untrusted's GraphQL read returns it"""
    labels = {"nodes": [{"name": "shipmill-upgrade"}]}
    return {"authorAssociation": association, "author": {"__typename": kind, "login": login}, "body": body} | {
        "labels": labels
    }


def upgrade_host(tmp_path: Path) -> Host:
    """feedback_host's checkout, intake, and fake (SPEC_DUE #30 and FEEDBACK_DUE #31), with an
    open shipmill-upgrade issue (#50) its OWNER opened"""
    host = feedback_host(tmp_path)
    fakes = host.tmp / "fakes"
    (fakes / "gh-feedback").write_bytes((fakes / "gh").read_bytes())
    (fakes / "gh-feedback").chmod(0o700)
    (fakes / "gh").write_text(UPGRADE_GH.replace("{python}", sys.executable), encoding="utf-8")
    host.env |= {
        "FAKE_NEXT": str(fakes / "gh-feedback"),
        "FAKE_NEXT_LOGS": "1",
        "FAKE_UPGRADES": json.dumps([upgrade(50)]),
        "FAKE_OPENERS": json.dumps({"50": opener("OWNER")}),
    }
    return host


def printed(proc: subprocess.CompletedProcess[str]) -> list[dict[str, Any]]:
    # exit 1 with no row is an uncaught exception, never a report (S-008-11)
    assert proc.returncode == 0 or (proc.returncode == 1 and proc.stdout.strip()), proc.stderr
    return [json.loads(line) for line in proc.stdout.splitlines()]


def fresh_log(host: Host) -> None:
    (host.tmp / "gh.log").write_text("", encoding="utf-8")


# -- the table beside SWEPT -------------------------------------------------------------------


def test_2494_every_swept_state_has_its_one_read(ws: ModuleType) -> None:
    """A state added to SWEPT without its read fails here, and walk.py's SWEPT stays equal"""
    assert set(ws.SWEPT_READS) == set(ws.SWEPT) == gate_walk.SWEPT
    assert set(ws.SWEPT_READS.values()) == set(ws.SWEEP_READERS)
    assert ws.SWEPT_READS["SPEC_DUE"] == ws.SWEPT_READS["FEEDBACK_DUE"] == "intake"  # one intake run


# -- the sweep's rows are the full report's swept rows ------------------------------------------


@pytest.mark.parametrize("flags", [[], ["--trusted-only", "--bot-login", BOT]], ids=["interactive", "headless"])
def test_2494_a_sweeps_rows_match_the_full_reports_swept_rows(ws: ModuleType, tmp_path: Path, flags: list[str]) -> None:
    host = upgrade_host(tmp_path)
    full = [r for r in printed(host.watch("--no-host", *flags)) if r["state"] in ws.SWEPT]
    swept = printed(host.watch("--sweep", *flags))
    assert {r["state"] for r in swept} == {"UPGRADE_PENDING", "SPEC_DUE", "FEEDBACK_DUE"}
    key = lambda r: json.dumps(r, sort_keys=True)  # noqa: E731
    assert sorted(swept, key=key) == sorted(full, key=key)  # every key and value, so sweep.json keeps its format
    # the gate parses and stores them as it did
    found = parse_findings("\n".join(json.dumps(r, sort_keys=True) for r in swept))
    assert all(isinstance(f, Finding) and f.state in gate_walk.SWEPT for f in found)


def test_2494_tier_5_and_7_read_as_the_sweep_does(ws: ModuleType, tmp_path: Path) -> None:
    host = upgrade_host(tmp_path)
    swept = printed(host.watch("--sweep"))
    for tier in (5, 7):
        fresh_log(host)
        rows = printed(host.watch("--tier", str(tier)))
        assert rows == [r for r in swept if r["state"] in ws.TIERS[tier]]
        assert not any(c[:2] in (["pr", "list"], ["run", "list"]) and "--head" not in c for c in calls(host))


# -- a sweep makes none of the dropped reads --------------------------------------------------


def dropped(call: list[str]) -> bool:
    """A read the sweep never makes (D-58): triage's open-issue read, its declines search, the
    pull requests, the runs, the hold, incident, and milestone reads, base_red.py's, and PyPI"""
    joined = " ".join(call)
    triage = call[:2] == ["api", "graphql"] and ("open:" in joined or "search(" in joined)
    listed = call[:2] in (["pr", "list"], ["run", "list"]) and "--head" not in call
    issues = call[:2] == ["issue", "list"] and "shipmill-upgrade" not in call
    return triage or listed or issues or "/commits/" in joined or "milestones" in joined or call[0] == "uvx"


def test_2494_a_sweep_over_a_repo_with_no_timed_row_makes_none_of_the_dropped_reads(tmp_path: Path) -> None:
    host = Host(tmp_path)  # releases off, no [agents], no direction: no timed row
    (host.tmp / "gh.log").touch()
    fakes = host.tmp / "fakes"
    (fakes / "gh-full").write_bytes((fakes / "gh").read_bytes())
    (fakes / "gh-full").chmod(0o700)
    logging = UPGRADE_GH.replace("{python}", sys.executable)
    (fakes / "gh").write_text(logging, encoding="utf-8")
    host.env |= {"FAKE_LOG": str(host.tmp / "gh.log"), "FAKE_NEXT": str(fakes / "gh-full"), "FAKE_OPENERS": "{}"}
    assert printed(host.watch("--sweep", "--trusted-only", "--bot-login", BOT)) == []
    made = calls(host)
    assert made and not [c for c in made if dropped(c)], made
    assert ["repo", "view", "o/r", "--json", "defaultBranchRef"] in made
    # the full report, by contrast, reads triage's open issues and the pull requests
    fresh_log(host)
    printed(host.watch("--no-host", "--trusted-only", "--bot-login", BOT))
    assert any(dropped(c) for c in calls(host))


# -- the upgrade issues' openers, without a triage read ----------------------------------------


def test_2494_upgrade_untrusted_reads_triages_trust_rule_in_one_query(ws: ModuleType) -> None:
    openers = {
        "1": opener("OWNER"),
        "2": opener("NONE", "drive-by"),
        "3": opener("NONE", BOT.removesuffix("[bot]"), "Bot"),  # the sessions' own App
        "4": opener("NONE", "github-actions", "Bot"),  # the release workflow's upgrade issue (D-30)
        "5": opener("NONE", "github-actions", "Bot", body="no marker"),  # any other workflow issue
        "6": opener("CONTRIBUTOR", "someone"),
    }
    asked: list[list[str]] = []

    def read(cmd: list[str]) -> str:
        asked.append(cmd)
        return json.dumps({"data": {"repository": {f"n{n}": node for n, node in openers.items()}}})

    assert watch_reads.upgrade_untrusted(read, "o/r", [6, 5, 4, 3, 2, 1], BOT) == frozenset({2, 5, 6})
    (cmd,) = asked
    assert cmd[:3] == ["gh", "api", "graphql"] and "owner=o" in cmd and "name=r" in cmd
    assert (
        watch_reads.upgrade_untrusted(read, "o/r", [], BOT) == frozenset() and len(asked) == 1
    )  # no query without one
    with pytest.raises(ws.Refused, match="o/r#7 is no issue"):
        watch_reads.upgrade_untrusted(lambda cmd: json.dumps({"data": {"repository": {"n7": None}}}), "o/r", [7], BOT)
