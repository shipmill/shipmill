"""The decisions log script shared by github-issue-triage and github-pr-triage"""

import functools
import re
import subprocess
from pathlib import Path

import pytest

from shipmill.policy.decide import DecisionPolicy, Level, Zone
from shipmill.policy.table import Table, raw
from shipmill.scripts import decisions as decisions_script

from .in_process import script_run

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "github-issue-triage" / "scripts" / "decisions.py"


def decisions(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """The script run in cwd, its main called in this process (#3141); test_script_commands runs it
    as a process"""
    return script_run(SCRIPT.name, functools.partial(decisions_script.main, cwd=cwd), *args)


def add(cwd: Path, title: str, applies: str, *extra: str) -> subprocess.CompletedProcess[str]:
    return decisions(
        cwd,
        "add",
        "--title", title,
        "--rule", f"{title}, always",
        "--why", "the user said so",
        "--applies", applies,
        "--enforced", "review",
        "--source", "romamo/demo#12",
        "--date", "2026-10-03",
        *extra,
    )  # fmt: skip


def test_add_creates_the_log_and_numbers_entries(tmp_path: Path) -> None:
    assert add(tmp_path, "Representation is --format", "src/cli/*, CLI flags").stdout == "D-1\n"
    assert add(tmp_path, "One handler catch", "src/handler.py").stdout == "D-2\n"
    log = (tmp_path / "docs" / "decisions.md").read_text()
    assert "## D-2: One handler catch\n\n- Decided: 2026-10-03, in romamo/demo#12\n" in log
    assert decisions(tmp_path, "check").returncode == 0


def test_supersede_links_both_ways_and_hides_the_old_rule(tmp_path: Path) -> None:
    add(tmp_path, "Old rule", "src/a.py")
    add(tmp_path, "Unrelated", "src/b.py")
    assert add(tmp_path, "New rule", "src/a.py", "--supersedes", "D-1").stdout == "D-3\n"
    log = (tmp_path / "docs" / "decisions.md").read_text()
    assert "- Enforced by: review\n- Superseded by: D-3\n\n## D-2" in log
    assert decisions(tmp_path, "check").returncode == 0
    assert decisions(tmp_path, "find", "src/a.py").stdout.startswith("D-3: New rule")
    assert "D-1" in decisions(tmp_path, "find", "--all", "src/a.py").stdout
    assert add(tmp_path, "Again", "src/a.py", "--supersedes", "D-1").returncode == 2


def test_find_matches_globs_prefixes_and_words(tmp_path: Path) -> None:
    add(tmp_path, "Flags", "src/cli/*, CLI flags")
    add(tmp_path, "Docs", "docs/")
    assert decisions(tmp_path, "find", "src/cli/main.py").stdout.startswith("D-1")
    assert decisions(tmp_path, "find", "docs/guide/intro.md").stdout.startswith("D-2")
    assert decisions(tmp_path, "find", "flags").stdout.startswith("D-1")
    assert decisions(tmp_path, "find", "src/other.py").returncode == 1


def test_check_reports_each_problem(tmp_path: Path) -> None:
    (tmp_path / "DECISIONS.md").write_text(
        "# Decisions\n\n## D-1: First\n\n- Decided: yesterday\n- Rule: r\n- Rule: again\n"
        "- Why: w\n- Applies to: x\n\n## D-3: Gap\n\n- Decided: 2026-10-03, in o/r#1\n- Rule: r\n"
        "- Why: w\n- Applies to: x\n- Enforced by: review\n- Supersedes: D-1\n## Notes\n"
    )
    out = decisions(tmp_path, "check")
    assert out.returncode == 1
    for problem in (
        "repeats 'Rule'",
        "D-1 (line 3): missing 'Enforced by'",
        "Decided must read",
        "expected D-2",
        "lacks 'Superseded by: D-3'",
        "a heading that isn't",
    ):
        assert problem in out.stdout, problem
    assert add(tmp_path, "Blocked", "x").returncode == 2


def test_no_log_is_an_input_error(tmp_path: Path) -> None:
    assert decisions(tmp_path, "check").returncode == 2


# -- zoned decisions (spec 030) -----------------------------------------------------------------


def zoned(cwd: Path, title: str, zone: str, *extra: str) -> subprocess.CompletedProcess[str]:
    return add(cwd, title, "src/a.py", "--zone", zone, "--decided-at", "2026-10-03T14:00:00+02:00", *extra)


def test_s030_17_add_zone_writes_the_zone_line_and_check_accepts_it(tmp_path: Path) -> None:
    out = zoned(tmp_path, "Read S-001-2 as per item", "interpretation")
    assert (out.returncode, out.stdout) == (0, "D-1\n"), out.stderr
    log = (tmp_path / "docs" / "decisions.md").read_text()
    # veto_hours defaults to 24 without a config; the time is in UTC
    assert "- Enforced by: review\n- Zone: interpretation (notify, veto until 2026-10-04T12:00:00Z)\n" in log
    assert decisions(tmp_path, "check").returncode == 0


def test_s030_17_the_veto_window_is_the_configs_veto_hours(tmp_path: Path) -> None:
    (tmp_path / ".github").mkdir()
    config = tmp_path / ".github" / "shipmill.toml"
    config.write_text('[decisions]\nveto_hours = 48\ncontract-addition = "act"\n', encoding="utf-8")
    assert zoned(tmp_path, "A reading", "interpretation").returncode == 0
    assert (
        "- Zone: interpretation (notify, veto until 2026-10-05T12:00:00Z)"
        in (tmp_path / "docs/decisions.md").read_text()
    )
    # a zone the config doesn't keep at notify carries no Zone line
    refused = zoned(tmp_path, "An addition", "contract-addition")
    assert refused.returncode == 2 and "at act" in refused.stderr
    assert zoned(tmp_path, "A scope call", "scope").returncode == 2
    assert zoned(tmp_path, "Nowhere", "release").returncode == 2  # no agent zone
    config.write_text('[decisions]\ndirection = "act"\n', encoding="utf-8")
    below = zoned(tmp_path, "Below the floor", "interpretation")
    assert below.returncode == 2 and "below its floor ask" in below.stderr


def test_s030_17_check_fails_a_zone_that_names_no_zone_id(tmp_path: Path) -> None:
    assert zoned(tmp_path, "A reading", "interpretation").returncode == 0
    log = tmp_path / "docs" / "decisions.md"
    log.write_text(log.read_text().replace("Zone: interpretation", "Zone: interpretations"))
    out = decisions(tmp_path, "check")
    assert out.returncode == 1
    assert "D-1 (line 7): Zone names no zone id 'interpretations'; zone ids: direction," in out.stdout
    log.write_text(log.read_text().replace("Zone: interpretations (notify, ", "Zone: interpretation (ask, "))
    assert "Zone must read" in decisions(tmp_path, "check").stdout


def test_s030_17_the_repos_own_log_passes_check() -> None:
    repo = Path(__file__).resolve().parents[1]
    assert decisions(repo, "check").returncode == 0


def written(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "shipmill.toml"
    path.write_text(text, encoding="utf-8")
    return path


SETS = """\
[agents]
mode = "headless"

[decisions]  # levels
veto_hours = 12
triage-verdict = 'ask'
accepted-spec = "notify"
clean_releases = 2

[decisions.earned]
protected = "act"

[decisions.paths.security]
".github/workflows/**" = "notify"
"""


# proves: S-171-10, S-030-17, S-057-10, S-067-3, S-083-2
def test_s171_10_the_logs_script_reads_decisions_by_the_policys_parser(tmp_path: Path) -> None:
    path = written(tmp_path, SETS)
    found = decisions_script.policy(path)
    assert found == DecisionPolicy.parse(Table(raw(SETS, str(path)), str(path)).table("decisions"))
    assert (int(found.veto_hours), found.level(Zone.TRIAGE_VERDICT)) == (12, Level.ASK)
    assert decisions_script.policy(tmp_path / "none.toml") == DecisionPolicy()


# proves: S-171-10, S-057-10, S-067-3, S-083-2
@pytest.mark.parametrize(
    ("text", "message"),
    [
        ('[decisions.earned]\nsecurity = "act"\n', "is below its floor notify"),
        ("[decisions]\nclean_releases = 0\n", "clean_releases must be in 1..20, got 0"),
        ('[decisions]\naccepted-spec = "act"\n', 'accepted-spec = "act" is below its floor notify'),
        ('[decisions.paths.security]\n"src/**" = "notify"\n', "a security glob starts .github/"),
        ("[decisions\n", "shipmill.toml"),
    ],
)
def test_s171_10_a_malformed_table_is_the_scripts_refusal(tmp_path: Path, text: str, message: str) -> None:
    path = written(tmp_path, text)
    with pytest.raises(decisions_script.LogError, match=re.escape(message)):
        decisions_script.policy(path)
    refused = add(tmp_path, "A reading", "src/a.py", "--zone", "interpretation", "--config", str(path))
    assert refused.returncode == 2 and message in refused.stderr
