"""S-169-36: `leaks check` and `leaks push` run from `commands/`, exit 2 on a finding, and print no
found secret, wherever it stands: in the text, in the place a finding names, or in what a check that
couldn't run quotes. Tokens are put together at run time, so no file holds one"""

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from shipmill import commands
from shipmill.commands import leaks_check
from shipmill.commands.leaks_check import Here
from shipmill.ops import Refused
from shipmill.views.leaks_push import VIEWS

from .leak_commands import Gh, failed, found, public, ran
from .moved_commands import Ran
from .test_app_gh import Host, checkout
from .test_leak_push import GITHUB_TOKEN as TOKEN
from .test_leak_push import REPO, TOKEN_VALUE, Box, private
from .test_leak_push import box as box
from .test_leaks import CLEAN, LEAKED, refused, with_term
from .test_leaks import host as host

ENV = f"API_TOKEN={TOKEN_VALUE}\n"
OLD_KEYS = '[agents]\nprompt = "/t"\nidentity = "host"\nnotify = true\nplugin_update = "auto"\n\n[notices]\nissue = 1\n'
"""A config with keys newer releases dropped, which many repos still have"""


def push(box: Box, *args: str, tty: bool = False, gh: Gh = public) -> Ran:
    return ran(["push", "--repo", str(box.root), *args], box.home, box.env(), gh, tty=tty)


def check(box: Box, *args: str, stdin: str = "", tty: bool = False, gh: Gh = public) -> Ran:
    argv = ["check", "--repo", str(box.root), *args]
    return ran(argv, box.home, box.env(), gh, stdin.encode, tty=tty)


def answer(done: Ran) -> dict[str, Any]:
    read: dict[str, Any] = json.loads(done.out)
    return read


def test_s169_36_both_run_from_commands() -> None:
    assert commands.MOVED[("leaks", "check")] == "leaks_check"
    assert commands.MOVED[("leaks", "push")] == "leaks_push"


# -- the answer ----------------------------------------------------------------------------------


def test_s169_36_a_finding_is_ok_true_and_exit_2(box: Box) -> None:
    private(box)
    sha = box.commit({"notes.md": "one\ntwo\nacme rocket\n"})
    done = push(box, "origin", "main")
    assert done.code == 2
    said = answer(done)
    assert (said["ok"], said["command"], said["outcome"]) == (True, "leaks push", "found")
    assert (said["repo"], said["visibility"]) == (REPO, "public")
    where = f"commit {sha[:7]}, notes.md"
    [row] = said["findings"]
    assert row == {
        "detector": "term",
        "where": where,
        "line": 3,
        "said": f'term: {where}, line 3, names the private term "Acme Rocket"',
    }


def test_s169_36_a_clean_answer_is_exit_0_with_no_fix(box: Box) -> None:
    done = check(box, "--to", REPO, stdin="plain\n")
    assert done.code == 0
    said = answer(done)
    assert (said["outcome"], said["findings"], said["warnings"], said["fix"]) == ("clean", [], [], None)
    assert check(box, "--to", REPO, stdin="plain\n", tty=True).out == ""


def test_s169_36_a_check_that_cant_run_is_ok_false_and_exit_2(box: Box) -> None:
    private(box, "terms = [3]\n")
    for done in (push(box, "origin", "main"), check(box, stdin="plain\n")):
        assert "terms must be a list of strings" in failed(done)
        assert "outcome" not in answer(done)


def test_s169_36_a_visibility_gh_cant_read_is_public_and_said(box: Box) -> None:
    """The write is checked as public, as before, and what gh said stays readable, no secret in it"""
    private(box)

    def cant(argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str, str]:
        return 1, "", f"gh: Bad credentials for {TOKEN} (HTTP 401)\n"

    here = Here(box.home, box.env(), cant, lambda: LEAKED.encode())
    said = leaks_check.run(["--repo", str(box.root), "--to", REPO], here)
    assert said.outcome == "found" and said.visibility is None
    assert said.destination == f"{REPO}, checked as public"
    assert said.unread == ("gh: Bad credentials for ghp_… (HTTP 401)",)
    assert said.lines()[0] == said.unread[0]


def test_s169_36_the_views_exit_is_the_outcomes() -> None:
    [view] = VIEWS
    assert view.exits is not None
    assert {outcome.value: code for outcome, code in view.exits.codes.items()} == {"clean": 0, "found": 2}


# -- no found secret -----------------------------------------------------------------------------


@pytest.mark.parametrize("tty", [True, False])
def test_s169_36_a_token_in_a_pushed_path_is_not_printed_whole(box: Box, tty: bool) -> None:
    box.commit({f"keys/{TOKEN}.txt": f"key {TOKEN}\n"})
    done = push(box, "origin", "main", tty=tty)
    assert done.code == 2 and TOKEN[:5] not in done.out
    assert "keys/ghp_" in done.out


@pytest.mark.parametrize("tty", [True, False])
def test_s169_36_an_env_value_in_a_pushed_path_is_not_printed(box: Box, tty: bool) -> None:
    private(box)
    (box.root / ".env").write_text(ENV, encoding="utf-8")
    box.commit({f"{TOKEN_VALUE}/notes.md": "acme rocket\n"})
    done = push(box, "origin", "main", tty=tty)
    assert done.code == 2 and TOKEN_VALUE not in done.out


@pytest.mark.parametrize("ref", [TOKEN, TOKEN_VALUE])
def test_s169_36_a_secret_as_a_missing_ref_is_not_printed(box: Box, ref: str) -> None:
    (box.root / ".env").write_text(ENV, encoding="utf-8")
    done = push(box, "origin", ref)
    assert "doesn't exist in this checkout yet" in failed(done)
    assert ref not in done.out


@pytest.mark.parametrize("name", [TOKEN, TOKEN_VALUE])
@pytest.mark.parametrize("tty", [True, False])
def test_s169_36_a_secret_as_the_field_is_not_printed(box: Box, name: str, tty: bool) -> None:
    (box.root / ".env").write_text(ENV, encoding="utf-8")
    done = check(box, "--to", REPO, "--field", name, stdin=f"{TOKEN}\n", tty=tty)
    assert done.code == 2 and name not in done.out and TOKEN not in done.out


@pytest.mark.parametrize("name", [TOKEN, TOKEN_VALUE])
@pytest.mark.parametrize("made", [True, False])
def test_s169_36_a_secret_in_the_files_name_is_not_printed(box: Box, tmp_path: Path, name: str, made: bool) -> None:
    (box.root / ".env").write_text(ENV, encoding="utf-8")
    path = tmp_path / f"{name}.md"
    if made:
        path.write_text(f"{TOKEN}\n", encoding="utf-8")
    done = check(box, "--to", REPO, str(path))
    assert done.code == 2 and name not in done.out and TOKEN not in done.out
    assert answer(done)["ok"] is made


@pytest.mark.parametrize("args", [("--to", f"{TOKEN}/x/y"), ("--field", f"{TOKEN}:"), (f"--{TOKEN}",)])
def test_s169_36_a_refused_option_is_not_printed_whole(box: Box, args: tuple[str, ...]) -> None:
    done = check(box, *args, stdin="plain\n")
    failed(done)
    assert TOKEN not in done.out


def test_s169_36_a_token_as_the_repos_owner_is_not_printed_whole(box: Box) -> None:
    done = check(box, "--to", f"{TOKEN}/x", stdin=f"{TOKEN}\n")
    assert done.code == 2 and TOKEN not in done.out


def test_s169_36_a_refusal_raised_in_process_holds_no_secret_either(box: Box) -> None:
    here = Here(box.home, box.env(), lambda argv, env: (0, "public\n", ""), bytes)
    with pytest.raises(Refused) as caught:
        leaks_check.run(["--repo", str(box.root), f"/none/{TOKEN}"], here)
    assert TOKEN not in str(caught.value)


# -- a repo's config decides nothing -------------------------------------------------------------


@pytest.mark.parametrize("config", [OLD_KEYS, "not toml [", '[agents]\nunknown = "x"\n'])
def test_s169_36_no_config_makes_a_check_pass_or_fail(box: Box, config: str) -> None:
    """D-94, S-081-16: neither command reads the repo's config, so a key a newer release dropped, such
    as `[agents] notify`, or a config that isn't TOML changes no answer"""
    private(box)
    (box.root / ".github").mkdir()
    (box.root / ".github" / "shipmill.toml").write_text(config, encoding="utf-8")
    assert check(box, "--to", REPO, stdin="plain\n").code == 0
    found(check(box, "--to", REPO, stdin=f"{LEAKED}\n", tty=True))
    assert push(box, "origin", "main").code == 0
    box.commit({"notes.md": "acme rocket\n"})
    found(push(box, "origin", "main", tty=True))


def test_s169_36_shipmill_gh_still_refuses_a_leak_with_old_config_keys(tmp_path: Path, host: Host) -> None:
    """The shared check of a write reads only whether the config has [agents] (S-081-19)"""
    with_term(host)
    root = checkout(tmp_path, OLD_KEYS)
    args = ["issue", "comment", "250", "--body"]
    assert "names the private term" in refused(root, [*args, LEAKED], host)
    (host.home / ".config" / "shipmill" / "private.toml").unlink()
    assert "private-file:" in refused(root, [*args, CLEAN], host)
