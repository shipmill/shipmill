"""S-171-22: `marker render` runs from `commands/` and prints its pair bare on a terminal and off one"""

import json
from pathlib import Path

from shipmill.host.git import Git

from .moved_commands import ran, refusal

PAIR = "Triage verdict: postponed.\n<!-- shipmill:verdict word=postponed -->\n"
ASKED = ("marker", "render", "verdict", "word=postponed")


def test_s171_22_the_pair_is_bare_on_a_terminal_and_off_one() -> None:
    for tty in (False, True):
        done = ran(*ASKED, "-R", "o/r", tty=tty)
        assert (done.code, done.out, done.err) == (0, PAIR, "")
    found = json.loads(ran(*ASKED, "-R", "o/r", "--json").out)
    assert found == {"ok": True, "command": "marker render", "pair": PAIR.rstrip("\n")}


def test_s171_22_the_refs_are_read_against_the_checkouts_origin(tmp_path: Path) -> None:
    where = ("--repo", str(tmp_path))
    Git(tmp_path).run("init", "-q")
    assert "has no GitHub origin" in refusal(*ASKED, *where)
    Git(tmp_path).run("remote", "add", "origin", "git@github.com:o/r.git")
    (tmp_path / "docs").mkdir()
    for folder in (tmp_path, tmp_path / "docs"):
        done = ran(*ASKED, "grouped=o/r#12", "--repo", str(folder))
        assert done.code == 0 and "grouped=#12" in done.out


def test_s171_22_a_refusal_is_the_object_of_every_command() -> None:
    done = ran("marker", "render", "verdict", "bogus=1", "word", "-R", "o/r")
    (found,) = json.loads(done.out)["refusals"]
    assert (done.code, found["code"], found["rule"]) == (2, "BAD_ARGUMENTS", "S-160-3")
    assert "bogus is no key of verdict" in found["message"] and "'word' is no key=value" in found["message"]
