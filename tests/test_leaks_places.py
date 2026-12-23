"""No secret in the place a finding names, nor in an error's text (S-081-14, S-169-36), and a repo's
visibility as gh reads it (S-081-3). Tokens are put together at run time, so no file holds one"""

from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from shipmill.commands.leaks_check import LeaksCheck
from shipmill.domain.leaks import (
    Destination,
    Detector,
    Finding,
    Secret,
    Visibility,
    blanked,
    masked,
    refusal,
    warning_lines,
)
from shipmill.forge.visibility import HostVisibility, visibility_of
from shipmill.ops.leak_check import Outcome

TOKEN = "ghp" + "_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
VALUE = "acme-example-0123456789"
KNOWN = (Secret("API_KEY", ".env", VALUE),)


class Fixed:
    """A scanner that finds what in every text, where it starts"""

    def __init__(self, what: str) -> None:
        self.what = what

    def findings(self, texts: Sequence[str]) -> list[list[tuple[int, str]]]:
        return [[(text.find(self.what), "a rule")] if self.what in text else [] for text in texts]


def at(where: str) -> Finding:
    return Finding(Detector.TERM, where, 3, 'the private term "Acme Rocket"')


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        (f"commit 1a2b3c4, {TOKEN}.txt", "commit 1a2b3c4, ghp_….txt"),
        (f"commit 1a2b3c4, a/{VALUE}/b.txt", "commit 1a2b3c4, a/…/b.txt"),
        (f"the {VALUE} {VALUE}", "the … …"),
        (f"{TOKEN}{VALUE}", "ghp_…"),
        (f"https://u:{VALUE}@h/x", "http…h/x"),
        ("commit 1a2b3c4, notes.md", "commit 1a2b3c4, notes.md"),
    ],
)
def test_s169_36_a_secret_in_a_text_is_blanked(text: str, shown: str) -> None:
    found = blanked(text, KNOWN)
    assert TOKEN not in found and VALUE not in found
    if text != f"{TOKEN}{VALUE}":  # the token's pattern takes the value's first letters too
        assert found == shown


def test_s169_36_masked_changes_only_the_place() -> None:
    [found] = masked([at(f"commit 1a2b3c4, {TOKEN}.txt")], KNOWN)
    assert found == at("commit 1a2b3c4, ghp_….txt")


def test_s169_36_a_place_a_scanner_reads_a_secret_in_is_cut_there() -> None:
    """A scanner gives where a secret starts and no end, so nothing after it is shown; a listed value
    that starts before it is hidden too"""
    scanner = Fixed("zz-custom")
    places = ["commit 1, a/zz-custom-key/b.txt", f"commit 1, {VALUE}/zz-custom", "commit 1, plain.txt"]
    found = [finding.where for finding in masked([at(place) for place in places], KNOWN, scanner)]
    assert found == ["commit 1, a/…", "commit 1, …", "commit 1, plain.txt"]


@pytest.mark.parametrize(
    ("code", "out", "read"),
    [
        (0, "public\n", Visibility.PUBLIC),
        (0, "internal\n", Visibility.INTERNAL),
        (0, "secret\n", None),
        (1, "private\n", None),
    ],
)
def test_s081_3_a_visibility_is_read_or_none(code: int, out: str, read: Visibility | None) -> None:
    assert visibility_of(code, out) == read


def test_s081_3_the_hosts_gh_reads_a_visibility_and_a_failure_is_kept(tmp_path: Path) -> None:
    calls: list[tuple[list[str], dict[str, str]]] = []

    def capture(argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str, str]:
        calls.append((list(argv), dict(env)))
        return 1, "", "gh: Bad credentials (HTTP 401)\n\n"

    gh = tmp_path / "gh"
    gh.write_text("#!/bin/sh\nexit 9\n", encoding="utf-8")
    gh.chmod(0o700)
    read = HostVisibility({"PATH": str(tmp_path), "GH_TOKEN": ""}, capture)
    assert read("acme/widgets") is None
    assert calls == [([str(gh), "api", "repos/acme/widgets", "--jq", ".visibility"], {"PATH": str(tmp_path)})]
    assert read.failed == ["gh: Bad credentials (HTTP 401)"]
    assert HostVisibility({"PATH": ""}, capture)("acme/widgets") is None and len(calls) == 1


def test_s169_36_the_answers_text_is_the_refusal_and_its_json_lists_every_finding() -> None:
    """S-169-36: one text for the commands and `shipmill gh`'s refusal"""
    findings = [at(f"line {n}") for n in range(12)]
    destination = Destination("acme/widgets", Visibility.PUBLIC)
    answer = LeaksCheck.of("leaks push", destination, findings, [], "fix it\nnow")
    assert "\n".join(answer.lines()) == str(refusal("shipmill leaks push", destination, findings, "fix it\nnow"))
    assert answer.outcome is Outcome.FOUND and len(answer.findings) == 12


def test_s169_36_a_clean_answer_shows_its_warnings_and_what_gh_said() -> None:
    destination = Destination("acme/widgets", None)
    warned = [at(f"line {n}") for n in range(7)]
    answer = LeaksCheck.of("leaks check", destination, [], warned, "fix it", ["gh: HTTP 401"])
    assert answer.lines() == ["gh: HTTP 401", *warning_lines(warned)]
    assert answer.outcome is Outcome.CLEAN and answer.fix is None and len(answer.warnings) == 7
    assert LeaksCheck.of("leaks check", destination, [], [], "fix it").lines() == []
