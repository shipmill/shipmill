"""Spec 099, #1699: `specs.py split` runs contradictions on the spec at --base first, since the
code may have moved since the spec merged, and prints no build issue on a finding"""

import json
from pathlib import Path

from .test_specs import commit, git, on_main, repo, spec, specs

SPEC = "docs/specs/007-dry-run.md"


def moved(tmp_path: Path) -> Path:
    """A repo whose origin/main holds the spec and the code it names, and whose branch
    `moved` deleted src/tool/run.py since"""
    root = on_main(repo(tmp_path, **{"007-dry-run.md": spec("007", issues="")}))
    git(root, "switch", "-q", "-c", "moved")
    (root / "src" / "tool" / "run.py").unlink()
    commit(root)
    git(root, "switch", "-q", "main")
    return root


def line_of(root: Path, text: str) -> int:
    lines = (root / SPEC).read_text().splitlines()
    return next(n for n, line in enumerate(lines, 1) if text in line)


def test_s099_10_a_finding_at_base_exits_1_with_no_build_issue(tmp_path: Path) -> None:
    root = moved(tmp_path)
    finding = f"{SPEC}:{line_of(root, 'run.py')}: missing path: src/tool/run.py: not in moved"
    for args in ((), ("--group", "1", "--group", "2")):
        done = specs(root, "split", "--base", "moved", *args, "7")
        why = "S-007 names what moved or the decisions log lacks; settle each before it is split"
        assert (done.returncode, done.stdout.splitlines()) == (1, [finding, why]), args
    done = specs(root, "split", "--base", "moved", "--json", "7")
    told = json.loads(done.stdout)
    assert (done.returncode, told["outcome"], told["problems"], told["issues"]) == (1, "contradicted", [finding], [])


def test_s099_14_split_reports_a_finding_the_copy_at_base_also_yields(tmp_path: Path) -> None:
    root = moved(tmp_path)  # the spec is on `moved` as in the working tree, so --new-only drops its finding
    done = specs(root, "contradictions", "--new-only", "--base", "moved", SPEC)
    assert (done.returncode, done.stdout) == (0, "no contradictions found\n"), done.stdout
    done = specs(root, "split", "--base", "moved", "7")
    assert done.returncode == 1
    assert (
        done.stdout.splitlines()[0] == f"{SPEC}:{line_of(root, 'run.py')}: missing path: src/tool/run.py: not in moved"
    )


def test_s099_10_with_no_finding_it_splits_as_before(tmp_path: Path) -> None:
    root = moved(tmp_path)
    for base in ((), ("--base", "origin/main"), ("--base", "main")):
        done = specs(root, "split", *base, "7")
        assert (done.returncode, done.stderr) == (0, ""), (base, done.stderr)
        assert "=== B1 (depends on nothing)\ntitle: Dry run (S-007-1, S-007-2)\n" in done.stdout
        assert done.stdout.endswith("filed:\n\n- #{B1}: S-007-1, S-007-2\n")
    graph = json.loads(specs(root, "split", "--json", "7").stdout)
    assert [i["criteria"] for i in graph["issues"]] == [["S-007-1", "S-007-2"]]


def test_s099_10_a_decision_the_log_marks_superseded_is_a_finding(tmp_path: Path) -> None:
    behaviour = "Adds `src/tool/run.py` and the `--dry-run` flag, as D-1 says."
    root = on_main(repo(tmp_path, **{"007-dry-run.md": spec("007", behaviour=behaviour, issues="")}))
    done = specs(root, "split", "7")
    assert done.returncode == 1
    assert f"{SPEC}:{line_of(root, 'D-1')}: superseded decision: D-1: docs/decisions.md:10" in done.stdout


def test_s099_10_a_base_git_cant_read_exits_2(tmp_path: Path) -> None:
    root = on_main(repo(tmp_path / "repo", **{"007-dry-run.md": spec("007", issues="")}))
    done = specs(root, "split", "--base", "no-such-ref", "7")
    assert (done.returncode, done.stdout) == (2, "")
    assert "no-such-ref" in done.stderr
    outside = repo(tmp_path / "plain", **{"007-dry-run.md": spec("007", issues="")})  # no git repo at all
    done = specs(outside, "split", "7")
    assert (done.returncode, done.stdout) == (2, ""), done.stderr
