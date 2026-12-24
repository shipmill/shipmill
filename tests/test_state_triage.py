"""Spec 169, slice 8 (S-169-19): `shipmill state triage` runs from `commands/`: what its object holds,
how it refuses, and what the old readers take from it"""

import json
import re
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest

from shipmill.cli import main
from shipmill.commands import state_triage
from shipmill.domain.errors import ShipmillError
from shipmill.domain.item_rules import STATE_ROWS
from shipmill.scripts import fleet, gh_call
from shipmill.state import intake, triage, watch
from shipmill.status import read_issues

from . import verdicts
from .in_process import GhFailed, gh_answering, triage_run
from .moved_commands import Ran, ran
from .moved_commands import refusal as refused
from .test_direction_ids_revisit import DIRECTION, run_script
from .test_fleet_queue import FakeGh
from .test_status_picture import Fake as Reads
from .test_status_picture import host, repo_with_release
from .test_triage_state import commit_closed, first_page, hand_closed, open_issue

Execute = Callable[[list[str]], subprocess.CompletedProcess[str]]
AT = "2026-09-01T10:00:00Z"


def answering_page(opened: list[dict[str, Any]], closed: list[dict[str, Any]] | None = None) -> Execute:
    page = json.dumps({"data": {"repository": first_page(opened, closed_nodes=closed)}})
    return gh_answering(lambda args: page)


def run(tmp_path: Path, execute: Execute, *words: str) -> Ran:
    with gh_call.executing(execute):
        return ran("state", "triage", "o/r", "--repo", str(tmp_path), *words)


def triaged(number: int) -> dict[str, Any]:
    comment = {"body": verdicts.verdict("implement"), "createdAt": AT, "authorAssociation": "OWNER"}
    return open_issue(number, [comment])


def test_s169_19_the_answer_is_one_object_with_every_field_of_a_row(tmp_path: Path) -> None:
    done = run(tmp_path, answering_page([triaged(7), open_issue(8)]))
    answer = json.loads(done.out)
    assert done.code == 1  # an action
    assert {k: v for k, v in answer.items() if k != "rows"} == {
        "ok": True,
        "command": "state triage",
        "repo": "o/r",
        "action": True,
        "room": None,
        "notes": [],
    }
    assert [(r["number"], r["state"]) for r in answer["rows"]] == [(8, "NEW"), (7, "NEEDS_PR")]
    for row in answer["rows"]:
        assert set(row) == state_triage.ALWAYS | set(state_triage.OPTIONAL)
        known = STATE_ROWS[row["state"]]
        assert (row["tier"], row["place"], row["holder"], row["step"]) == (
            known.tier,
            known.place,
            known.holder,
            known.step,
        )
        assert (row["closed"], row["assignees"], row["parent"]) == (False, None, None)


def test_s169_19_nothing_to_do_exits_0(tmp_path: Path) -> None:
    done = run(tmp_path, answering_page([]))
    assert (done.code, json.loads(done.out)["rows"], json.loads(done.out)["action"]) == (0, [], False)


def test_s169_19_the_room_is_a_field_of_the_answer(tmp_path: Path) -> None:
    answer = json.loads(run(tmp_path, answering_page([triaged(7), triaged(6)]), "--wip", "2").out)
    assert answer["room"] == {"wip": 2, "in_progress": 0, "room": 2, "ready": [6, 7]}


def test_s169_19_the_text_has_a_line_per_issue(tmp_path: Path) -> None:
    done = run(tmp_path, answering_page([triaged(7)]), "--text")
    assert done.code == 1
    assert any("7" in line and "NEEDS_PR" in line and "issue 7" in line for line in done.out.splitlines())


def test_s169_19_the_old_readers_get_a_line_per_row_without_the_fields_that_dont_apply(tmp_path: Path) -> None:
    """What the old programs parse is what `state triage --json` printed before the move"""
    proc = triage_run(tmp_path, answering_page([triaged(7)]), "o/r", "--wip", "1")
    row, room = map(json.loads, proc.stdout.splitlines())
    assert proc.returncode == 1 and proc.stderr == ""
    assert row == {
        "number": 7,
        "state": "NEEDS_PR",
        "title": "issue 7",
        "note": "",
        "tier": 6,
        "place": STATE_ROWS["NEEDS_PR"].place,
        "holder": "agent",
        "step": "build",
        "start": {"unheld": "NEEDS_PR", "holds": []},
    }
    assert room == {"wip": 1, "in_progress": 0, "room": 1, "ready": [7]}


@pytest.mark.parametrize("code", [0, 1, 2])
@pytest.mark.parametrize("out", ["", "not json", "[]", '{"ok": false, "refusals": []}'])
def test_s169_19_a_run_with_no_answer_is_no_empty_read_for_an_old_reader(code: int, out: str) -> None:
    """Exit 0 or 1 with no result would read as a repo with nothing open (Q-1)"""
    proc = triage.answered(subprocess.CompletedProcess(["x"], code, out, ""))
    assert (proc.returncode, proc.stdout) == (2, "") and proc.stderr.strip()


def test_s169_19_a_commit_that_names_the_issue_only_mid_line_still_reads_suspect_close(tmp_path: Path) -> None:
    closed = {**commit_closed(), "comments": {"nodes": []}}
    done = run(tmp_path, answering_page([], [closed, hand_closed("incident")]))
    (row,) = json.loads(done.out)["rows"]
    assert done.code == 1
    assert (row["number"], row["state"]) == (424, "SUSPECT_CLOSE")
    assert row["note"] == "commit b3e999f names #424 only mid-line"


def test_s169_19_a_failed_gh_call_is_a_refusal_with_ghs_words(tmp_path: Path) -> None:
    def fail(args: list[str]) -> str:
        raise GhFailed("gh: Bad credentials (HTTP 401)")

    done = run(tmp_path, gh_answering(fail))
    answer = json.loads(done.out)
    assert (done.code, answer["ok"]) == (2, False)
    assert "Bad credentials" in answer["refusals"][0]["message"]


@pytest.mark.parametrize(
    ("words", "said"),
    [
        ((), "the repo owner/name is required"),
        (("o/r", "--states"), "--states takes no repo"),
        (("nope",), "nope"),
        (("o/r", "--wip", "0"), "--wip must be at least 1"),
        (("o/r", "--stable-tag-regex", "("), "--stable-tag-regex: "),
        (("o/r", "--home", "x"), "--home must be owner/name"),
        (("o/r", "--self-found-since", "2026-1-2"), "must be a date, YYYY-MM-DD"),
        (("o/r", "--patch", "x", "--label", "y"), "--patch goes without --label"),
    ],
)
def test_s169_19_a_bad_argument_is_refused_before_any_read(words: tuple[str, ...], said: str) -> None:
    def never(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        raise AssertionError(cmd)

    with gh_call.executing(never):
        assert said in refused("state", "triage", *words)


def test_s169_19_settings_it_cant_read_refuse_the_read(tmp_path: Path) -> None:
    """D-224: a command reads the checkout's settings strictly, before any call; `--states` reads none"""
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "shipmill.toml").write_text('name = "demo"\nmode = "off"\nnope = 1\n', encoding="utf-8")

    def never(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        raise AssertionError(cmd)

    done = run(tmp_path, never)
    assert done.code == 2 and "unknown keys ['nope']" in json.loads(done.out)["refusals"][0]["message"]
    assert ran("state", "triage", "--repo", str(tmp_path), "--states").code == 0


OLD_LINE = json.dumps({"number": 7, "state": "NEW", "title": "t", "note": ""}) + "\n"
UNREADABLE = {
    "nothing": "",
    "no JSON": "not json",
    "the lines printed before the move": OLD_LINE + OLD_LINE.replace("7", "8"),
    "one such line": OLD_LINE,
    "no rows": '{"ok": true, "command": "state triage"}',
    "rows without a state": '{"ok": true, "rows": [{"number": 7}], "room": null, "notes": []}',
    "no room": '{"ok": true, "rows": [], "notes": []}',
}


def printing(out: str) -> Callable[..., subprocess.CompletedProcess[str]]:
    return lambda cmd, *rest, **how: subprocess.CompletedProcess(list(cmd), 0, out, "")


@pytest.mark.parametrize("out", UNREADABLE.values(), ids=UNREADABLE)
def test_s169_19_the_watch_stops_on_an_answer_it_cant_read(out: str, capsys: pytest.CaptureFixture[str]) -> None:
    ended = watch.triage_in_process(
        ["py", "triage_state.py", "o/r"], lambda words, here: triage.answered(printing(out)(words))
    )
    with pytest.raises(SystemExit) as stopped:
        watch.triage_result(ended)
    assert stopped.value.code == 2
    assert capsys.readouterr().err.startswith("error: triage_state.py: ")


@pytest.mark.parametrize("out", UNREADABLE.values(), ids=UNREADABLE)
def test_s169_19_status_refuses_an_answer_it_cant_read(out: str) -> None:
    with pytest.raises(ShipmillError, match=r"triage_state\.py failed"):
        read_issues("o/r", printing(out), None)


@pytest.mark.parametrize("out", UNREADABLE.values(), ids=UNREADABLE)
def test_s169_19_the_fleet_queue_reads_an_answer_it_cant_read_as_the_repos_error(out: str, tmp_path: Path) -> None:
    fake = FakeGh()

    def runner(cmd: Sequence[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        return printing(out)(cmd) if "triage" in cmd else fake(cmd, cwd)

    found = fleet.queue_repo(fleet.Entry("o/r", "incident"), runner, tmp_path, None, "maint")
    assert isinstance(found, fleet.RepoError) and found.step == "triage_state.py"


@pytest.mark.parametrize("out", UNREADABLE.values(), ids=UNREADABLE)
def test_s169_19_intake_stops_on_a_room_it_cant_read(out: str, tmp_path: Path) -> None:
    stub = tmp_path / "stub.py"
    stub.write_text(f"print({out!r}, end='')\n", encoding="utf-8")
    with pytest.raises(SystemExit) as stopped:
        intake.triage_room("o/r", None, (sys.executable, str(stub)))(3)
    assert stopped.value.code == 2


def test_s169_19_no_other_module_runs_the_command() -> None:
    """The readers above are all there are: retro, shipped, chains and pr_gate import the item rules and
    run no triage read"""
    package = Path(state_triage.__file__).parents[1]
    runs = re.compile(r'child\(STATE, "triage"\)|/ "triage_state\.py"|"state", "triage"')
    found = {str(p.relative_to(package)) for p in package.rglob("*.py") if runs.search(p.read_text(encoding="utf-8"))}
    assert found - {"commands/__init__.py"} == {
        "scripts/fleet.py",
        "state/intake.py",
        "state/triage.py",
        "state/watch.py",
        "status.py",
    }


CLEAN = 'name = "demo"\nmode = "off"\n'
STALE = f'{CLEAN}[agents]\nprompt = "/t"\nnotify = true\n'


def two_configs(tmp_path: Path, own: str, given: str) -> tuple[Path, Path]:
    """A checkout with its own config, and the other one its caller read, such as the gate's copy"""
    root, other = tmp_path / "checkout", tmp_path / "state" / "config.toml"
    for path, text in ((root / ".github" / "shipmill.toml", own), (other, given)):
        path.parent.mkdir(parents=True)
        path.write_text(text, encoding="utf-8")
    return root, other


@pytest.mark.parametrize("tier", ["4", "6"])
def test_s169_19_the_watch_has_the_triage_read_its_own_config_never_the_checkouts(tier: str, tmp_path: Path) -> None:
    """The gate reads the config once at the landing branch and hands it on (#2502): a checkout behind it
    refuses no read"""
    root, given = two_configs(tmp_path, STALE, CLEAN)
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    (fakes / "gh").write_text("#!/bin/sh\necho 'gh was asked' >&2\nexit 1\n", encoding="utf-8")
    (fakes / "gh").chmod(0o700)
    env = {"PATH": f"{fakes}:/usr/bin:/bin", "HOME": str(tmp_path), "XDG_STATE_HOME": str(tmp_path / "host")}
    cmd = [sys.executable, "-m", "shipmill", "state", "watch", "o/r", "--repo-dir", ".", "--tier", tier]
    done = subprocess.run(
        [*cmd, "--config", str(given)], capture_output=True, text=True, check=False, env=env, cwd=root
    )
    assert "gh was asked" in done.stderr, done.stderr
    assert "notify" not in done.stderr


def test_s169_19_the_config_given_is_read_in_the_checkouts_place(tmp_path: Path) -> None:
    root, given = two_configs(tmp_path, STALE, CLEAN)
    assert run(root, answering_page([]), "--config", str(given)).code == 0
    assert run(root, answering_page([])).code == 2


def test_s169_19_a_config_given_that_cant_be_read_is_refused(tmp_path: Path) -> None:
    root, given = two_configs(tmp_path, CLEAN, STALE)
    stale = run(root, answering_page([]), "--config", str(given))
    assert stale.code == 2 and str(given) in stale.out and "notify" in stale.out
    missing = run(root, answering_page([]), "--config", str(tmp_path / "none.toml"))
    assert missing.code == 2 and "none.toml" in missing.out


def test_s169_19_the_direction_and_its_product_stay_the_checkouts(tmp_path: Path) -> None:
    """As before the move: docs/product.md is the working tree's, and its serves lines are placed by the
    [product] beside it, whatever config the caller gave"""
    root, given = two_configs(tmp_path, f'{STALE}[product]\nhome = "o/home"\n', CLEAN)
    (root / "docs").mkdir()
    served = DIRECTION.replace("in a day\n", "in a day\n  serves: G-2\n")
    (root / "docs" / "product.md").write_text(served, encoding="utf-8")
    proc, _ = run_script(tmp_path, root, "--config", str(given))
    assert proc.returncode == 1, proc.stderr
    notes = [json.loads(line)["note"] for line in proc.stdout.splitlines()]
    assert "serves G-9, which the direction no longer lists" in notes


def test_s169_19_intake_hands_its_config_to_the_room_read(tmp_path: Path) -> None:
    stub, given = tmp_path / "stub.py", tmp_path / "given.toml"
    room = {"ok": True, "rows": [], "room": {"room": 2}, "notes": []}
    asks = f"import sys\nassert sys.argv[-2:] == ['--config', {str(given)!r}], sys.argv\nprint({json.dumps(room)!r})\n"
    stub.write_text(asks, encoding="utf-8")
    assert intake.triage_room("o/r", None, (sys.executable, str(stub)), config=given)(3) == 2


def test_s169_19_the_fleet_queue_hands_the_clones_config_to_the_triage_read(tmp_path: Path) -> None:
    """The read runs in the host's folder, whose own config says nothing of the clone's repo"""
    fake = FakeGh(configs={"o/r": CLEAN})
    found = fleet.queue_repo(fleet.Entry("o/r", "incident"), fake, tmp_path, None, "maint")
    assert not isinstance(found, fleet.RepoError), found
    (cmd,) = [c for c in fake.calls if "triage" in c]
    given = Path(cmd[cmd.index("--config") + 1])
    assert given.is_relative_to(tmp_path) and given.parts[-2:] == (".github", "shipmill.toml")


def test_s169_19_status_has_the_triage_read_the_config_of_the_repo_it_was_given(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`shipmill --repo X status` run in Y: the read runs in Y, whose own config says nothing of X"""
    folder, _ = two_configs(tmp_path, STALE, CLEAN)
    root = repo_with_release(tmp_path / "repo")
    (root / ".github").mkdir()
    (root / ".github" / "shipmill.toml").write_text(CLEAN, encoding="utf-8")
    fake = Reads(0)

    def runner(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if not cmd[1].endswith("triage_state.py"):
            return fake(cmd)
        with gh_call.executing(answering_page([open_issue(4)])):
            done = ran("state", "triage", "--repo", str(folder), *cmd[2:])
        return subprocess.CompletedProcess(cmd, done.code, done.out, done.err)

    assert main(["--repo", str(root), "status"], state=runner, login=host) in (0, 1)
    assert "to triage      #4" in capsys.readouterr().out


@pytest.mark.parametrize("row", ['{"number": "x", "state": "NEW"}', '{"number": true, "state": "NEW"}', "7"])
def test_s169_19_a_row_whose_number_is_none_is_refused(row: str) -> None:
    out = f'{{"ok": true, "rows": [{row}], "room": null, "notes": []}}'
    with pytest.raises(ShipmillError, match=r"triage_state\.py failed"):
        read_issues("o/r", printing(out), None)


@pytest.mark.parametrize("refusals", ['["no"]', '"no"', '[{"code": "X"}]'])
def test_s169_19_refusals_of_another_shape_are_still_a_refusal(refusals: str) -> None:
    ended = subprocess.CompletedProcess(["x"], 2, f'{{"ok": false, "refusals": {refusals}}}', "")
    assert triage.answered(ended).returncode == 2
