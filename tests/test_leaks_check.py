"""Spec 081: `shipmill leaks check` over a file or stdin (S-081-13). No test reaches the network:
gh's reads are captures. Names are invented: `Acme`, `example` hosts"""

from pathlib import Path

import pytest

from shipmill.domain.leaks import FIX, WARNING

from .leak_commands import failed, found, ran
from .moved_commands import Ran
from .test_app import REPO as ORIGIN
from .test_app_gh import Host, checkout
from .test_leak_push import RANDOM
from .test_leaks import CLEAN, GITHUB_TOKEN, LEAKED, PUBLIC, TERM, Reads, host, private, with_term

__all__ = ["host"]  # pytest's fixtures, imported for this module

OTHER_TERM = "Acme Orbit"  # listed, never in a text: no output names it
VISIBILITY = ["--jq", ".visibility"]


def check(
    host: Host,
    *args: str,
    stdin: str = "",
    capture: Reads | None = None,
    repo: Path | None = None,
) -> Ran:
    """`shipmill leaks check args` on a terminal, its stdin the given text"""
    argv = ["check", "--repo", str(repo or host.home), *args]
    return ran(argv, host.home, host.env(), capture or Reads(), stdin.encode)


def check_refused(
    host: Host, *args: str, stdin: str = "", capture: Reads | None = None, repo: Path | None = None
) -> list[str]:
    """`shipmill leaks check args` refused; its refusal's lines"""
    lines = found(check(host, *args, stdin=stdin, capture=capture, repo=repo))
    assert "\n".join(lines).endswith(FIX)
    return lines


def text_file(tmp_path: Path, text: str, name: str = "body.md") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


# -- S-081-13: leaks check -----------------------------------------------------------------------


def test_s081_13_a_term_in_a_file_for_a_public_repo_exits_2_with_its_findings(tmp_path: Path, host: Host) -> None:
    with_term(host)
    path = text_file(tmp_path, f"First line.\n\nSecond, {LEAKED}.\n")
    capture = Reads()
    lines = check_refused(host, "--to", PUBLIC, str(path), capture=capture)
    assert lines[0] == f"shipmill leaks check: refused, nothing was sent ({PUBLIC} is public)"
    assert f'  term: the file {path}, line 3, names the private term "{TERM}"' in lines
    assert capture.reads == [PUBLIC]  # read once


def test_s081_13_stdin_is_checked_and_field_names_it(host: Host) -> None:
    with_term(host)
    lines = check_refused(host, "--to", PUBLIC, stdin=f"Title on {LEAKED}\n")
    assert f'  term: the text on stdin names the private term "{TERM}"' in lines
    lines = check_refused(host, "--to", PUBLIC, "--field", "pull request body", "-", stdin=f"On {LEAKED}\n")
    assert f'  term: the pull request body names the private term "{TERM}"' in lines


def test_s081_13_a_token_is_refused_in_any_repo_and_never_printed_whole(host: Host) -> None:
    lines = check_refused(host, "--to", PUBLIC, stdin=f"key: {GITHUB_TOKEN}\n", capture=Reads("private"))
    assert "  secret-format: the text on stdin holds a GitHub token (ghp_…)" in lines
    assert all(GITHUB_TOKEN[:5] not in line for line in lines)


def test_s081_13_a_secret_value_names_its_variable_never_its_value(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, None)
    value = "acme-example-0123456789"
    (root / ".env").write_text(f"API_TOKEN={value}\n", encoding="utf-8")
    lines = check_refused(host, "--to", PUBLIC, stdin=f"the key is {value}\n", repo=root)
    assert "  secret-value: the text on stdin holds the value of API_TOKEN from .env" in lines
    assert value[:5] not in "\n".join(lines)


def test_s081_13_no_listed_term_is_printed_beyond_the_ones_found(host: Host) -> None:
    private(host, f'terms = ["{TERM}", "{OTHER_TERM}"]\n')
    said = "\n".join(check_refused(host, "--to", PUBLIC, stdin=f"{LEAKED}\n"))
    assert TERM in said
    assert OTHER_TERM not in said


def test_s081_13_a_clean_text_exits_0_with_its_warnings(tmp_path: Path, host: Host) -> None:
    with_term(host)
    path = text_file(tmp_path, f"{CLEAN}\nchecksum {RANDOM}\n")
    done = check(host, "--to", PUBLIC, str(path))
    assert done.code == 0
    assert done.out.startswith(f"{WARNING} high-entropy: the file {path}, line 2, holds a high-entropy string")
    assert RANDOM not in done.out


def test_s081_13_a_private_repos_text_is_not_checked_for_terms(host: Host) -> None:
    with_term(host)
    capture = Reads("private")
    assert check(host, "--to", PUBLIC, stdin=f"{LEAKED}\n", capture=capture).code == 0
    assert capture.reads == [PUBLIC]


def test_s081_13_without_to_the_checkouts_origin_is_the_repo(tmp_path: Path, host: Host) -> None:
    with_term(host)
    root = checkout(tmp_path, None)
    capture = Reads("private")
    assert check(host, stdin=f"{LEAKED}\n", capture=capture, repo=root).code == 0
    assert capture.reads == [ORIGIN]


def test_s081_13_outside_a_checkout_without_to_the_text_goes_to_no_repo(host: Host) -> None:
    with_term(host)
    capture = Reads("private")
    lines = check_refused(host, stdin=f"{LEAKED}\n", capture=capture)
    assert lines[0] == (
        "shipmill leaks check: refused, nothing was sent (it goes to no repo on github.com, so it is checked as public)"
    )
    assert capture.reads == []


@pytest.mark.parametrize("to", ["acme", "acme/widgets/x", "/widgets", "acme/", "ac me/widgets", "acme/wid;gets"])
def test_s081_13_a_malformed_to_exits_2_before_anything_is_read(host: Host, to: str) -> None:
    with_term(host)
    capture, read = Reads(), list[str]()

    def stdin() -> bytes:
        read.append("stdin")
        return LEAKED.encode()

    argv = ["check", "--repo", str(host.home), "--to", to]
    assert failed(ran(argv, host.home, host.env(), capture, stdin)).startswith("--to needs owner/name")
    assert (read, capture.calls) == ([], [])


@pytest.mark.parametrize("name", ["", " body", "body\nline", "the  body", "body:"])
def test_s081_13_a_malformed_field_exits_2(host: Host, name: str) -> None:
    said = failed(check(host, "--to", PUBLIC, "--field", name, stdin="x\n"))
    assert said.startswith("--field names the text")


def test_s081_13_a_file_that_cant_be_read_exits_2_naming_it(tmp_path: Path, host: Host) -> None:
    missing = tmp_path / "none.md"
    assert failed(check(host, "--to", PUBLIC, str(missing))) == f"{missing} can't be read: No such file or directory"


def test_s081_13_a_malformed_private_file_exits_2(host: Host) -> None:
    private(host, "terms = [1]\n")
    assert "terms must be a list of strings" in failed(check(host, "--to", PUBLIC, stdin="x\n"))
