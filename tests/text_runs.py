"""The plain text writes of `shipmill gh`, run by a released shipmill and by the branch (spec 171
section 4, slice 23). Each case is gh's words on the GitHub of `github`, with the host's identity, and
`tests/fixtures/replay/gh_texts.json` keeps what the release did: its exit code, what it printed on each
stream, and the writes gh was given.

After a change of a case a developer has the release answer again, which reads no GitHub:
`uv run python -m tests.text_runs`"""

import json
import os
import re
import subprocess
import tempfile
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from shipmill.domain.marks import codec
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.marks.codec import Marker

from .conftest import guarded_home
from .replay import Replay
from .replay_runs import FOLDER, UV
from .write_world import BOT, REPO, World, comment, item, scratch

VERSION = "0.409.0"
KEPT = FOLDER / "gh_texts.json"
CONFIG = '[agents]\nprompt = "/t"\nidentity = "host"\n'
SESSION = "Shipmill-Session: 11111111-2222-4333-8444-555555555555\nShipmill-Origin: steered"


def pair(kind: str, **keys: object) -> str:
    visible, line = codec.render(Marker.of(kind, REPO, **keys))
    return f"{visible}\n{line}"


QUESTION = pair("needs-decision", zone="scope", to="amy") + "\n\nWhich way?\n\n1. Left\n2. Right"
WONT_FIX = pair("verdict", word="wont-fix") + "\n\nTriage: **wont-fix**. Not ours."
IMPLEMENT = pair("verdict", word="implement") + "\n\nTriage: **implement**.\n- Files: `src/`"
DECIDED = pair("decided", zone="scope", until="2026-12-25T14:00:00Z") + "\n\nLeft."
WAIT = pair("waits-on", item="#8") + "\n\nIts fix lands there."
RELAY = pair("relay", by="amy", option=1) + "\n\nRelayed by Claude Code."
SPEC_FOR = pair("item", spec_for="#7") + "\n\nThe spec."
MALFORMED = "<!-- shipmill:verdict word=maybe -->\n\nHm."
FILED = "Filed from a steered session.\n<!-- shipmill:filed origin=steered -->\n\nA bug."

ISSUE, PULL, PERSONS, REFUSED = 7, 8, 9, 10
QUESTIONED, VERDICT, WAITING, SAID, WONT = 101, 102, 103, 104, 105


def github() -> Replay:
    """Issue 7, whose thread holds a question, a verdict, a wait and a person's words; pull request 8;
    a person's issue 9; and issue 10, which triage refused"""
    thread = [
        comment(QUESTIONED, BOT, marked(QUESTION)),
        comment(VERDICT, BOT, marked(pair("verdict", word="clarify") + "\n\nTriage: **clarify**.")),
        comment(WAITING, BOT, marked(WAIT)),
        comment(SAID, "amy", "Left, I think", association="OWNER"),
    ]
    held: dict[int, dict[str, Any]] = {
        ISSUE: {"issue": item(["needs-decision"], body=marked("The bug.")), "comments": thread},
        PULL: {"issue": item(pull=True, body=marked(f"The fix.\n\n{SESSION}")), "comments": []},
        PERSONS: {"issue": item(body="Mine."), "comments": []},
        REFUSED: {"issue": item(body=marked("Odd.")), "comments": [comment(WONT, BOT, marked(WONT_FIX))]},
    }
    for number, one in held.items():
        one["issue"]["number"] = number
    return Replay({"repo": REPO, "typed": True, "viewer": BOT, "items": {str(n): one for n, one in held.items()}})


def _comment(number: int) -> str:
    return f"repos/{REPO}/issues/comments/{number}"


THREAD = f"repos/{REPO}/issues/7/comments"
LONG = "x" * 65_600

CASES: Mapping[str, list[str]] = {
    # what goes out
    "comment": ["issue", "comment", "7", "--body", "Rebased"],
    "comment, short flags": ["issue", "comment", "7", "-b", "Rebased", "-R", REPO],
    "comment by URL": ["pr", "comment", f"https://github.com/{REPO}/pull/8", "--body", "Rebased"],
    "comment from a file": ["issue", "comment", "7", "--body-file", "{file}"],
    "comment from stdin": ["issue", "comment", "7", "--body-file", "-"],
    "comment by api": ["api", THREAD, "-f", "body=Rebased"],
    "create": ["issue", "create", "--title", "T", "--body", "Why"],
    "create with other flags": ["issue", "new", "-t", "T", "-F", "{file}", "--label", "bug", "--milestone", "v2"],
    "create under an item pair": ["issue", "create", "-t", "T", "-b", pair("item", part_of="#7") + "\n\nB"],
    "create by api": ["api", f"repos/{REPO}/issues", "-f", "title=T", "-f", "body=Why"],
    "close": ["issue", "close", "9"],
    "close with a comment": ["issue", "close", "9", "--comment", "Done", "--reason", "completed"],
    "close a pull request": ["pr", "close", "8", "--comment", "Replaced", "--delete-branch"],
    "close by api": ["api", "-X", "PATCH", f"repos/{REPO}/issues/9", "-f", "state=closed"],
    "reopen": ["issue", "reopen", "9", "-c", "Back"],
    "edit a title": ["issue", "edit", "7", "--title", "New"],
    "edit labels": ["issue", "edit", "7", "--add-label", "bug", "--remove-label", "held"],
    "edit needs-decision as the host": ["issue", "edit", "7", "--remove-label", "Needs-Decision"],
    "edit an agent's body": ["issue", "edit", "7", "--body", "The bug, again."],
    "edit a person's body": ["issue", "edit", "9", "--body", "Mine, again."],
    "edit a pull request's body": ["pr", "edit", "8", "-F", "{file}"],
    "edit a body by api": ["api", "-X", "PATCH", f"repos/{REPO}/issues/7", "-F", "body=@{file}"],
    "edit a comment": ["api", "-X", "PATCH", _comment(SAID), "-f", "body=Right"],
    "edit keeping its pair": ["api", "-X", "PATCH", _comment(WAITING), "-f", f"body={WAIT} Soon."],
    "a review": ["pr", "review", "8", "--comment", "--body", "Fine"],
    "an approval": ["pr", "review", "8", "--approve"],
    "a session's own pair": ["issue", "comment", "7", "--body", pair("verdict", word="clarify") + "\n\nWhich?"],
    # what is refused
    "relay by hand": ["issue", "comment", "7", "--body", RELAY],
    "relay header by hand": ["issue", "comment", "7", "--body", "Decision by @amy, relayed by Claude Code\n\n1"],
    "relay in a close": ["issue", "close", "7", "--comment", RELAY],
    "relay by an edit": ["api", "-X", "PATCH", _comment(SAID), "-f", f"body={RELAY}"],
    "question by hand": ["issue", "comment", "7", "--body", QUESTION],
    "question in an issue": ["issue", "create", "-t", "T", "-b", QUESTION],
    "decided by hand": [
        "issue",
        "comment",
        "7",
        "-b",
        pair("decided", zone="scope", until="2026-12-25T14:00:00Z") + "\n\nLeft.",
    ],
    "implement by hand": ["issue", "comment", "7", "--body", IMPLEMENT],
    "implement in prose": ["api", THREAD, "-f", "body=Triage: **implement**. Go."],
    "plan in prose": ["issue", "comment", "7", "--body", "Proposed plan: go"],
    "implement by an edit": ["api", "-X", "PATCH", _comment(SAID), "-f", f"body={IMPLEMENT}"],
    "wait by hand": ["issue", "comment", "7", "--body", WAIT],
    "wait lower down": ["issue", "comment", "7", "--body", f"So:\n\n{WAIT}"],
    "spec_for by hand": ["issue", "comment", "7", "--body", SPEC_FOR],
    "spec_for by an edit": ["pr", "edit", "8", "--body", SPEC_FOR],
    "status by hand": ["issue", "comment", "7", "--body", "Status.\n<!-- shipmill:status -->\n\nx"],
    "filed by hand": ["issue", "create", "-t", "T", "-b", FILED],
    "status in a review": ["pr", "review", "8", "-c", "-b", "Status.\n<!-- shipmill:status -->\n\nx"],
    "malformed": ["issue", "comment", "7", "--body", MALFORMED],
    "malformed by an edit": ["issue", "edit", "7", "--body", MALFORMED],
    "malformed in a review": ["pr", "review", "8", "--comment", "--body", MALFORMED],
    "comment without a body": ["issue", "comment", "7"],
    "comment in an editor": ["issue", "comment", "7", "--editor"],
    "comment on the web": ["issue", "comment", "7", "--web", "--body", "x"],
    "edit the last comment": ["issue", "comment", "7", "--edit-last", "--body", "x"],
    "two bodies": ["issue", "comment", "7", "--body", "x", "--body-file", "{file}"],
    "a file that isn't there": ["issue", "comment", "7", "--body-file", "/nowhere.md"],
    "too long": ["issue", "comment", "7", "--body", LONG],
    "create by api with input": ["api", THREAD, "--input", "{file}"],
    "edit by api with input": ["api", "-X", "PATCH", _comment(SAID), "--input", "{file}"],
    "a mutation": ["api", "graphql", "-f", "query=mutation { addComment(input: {}) { clientMutationId } }"],
    "edit two bodies at once": ["issue", "edit", "7", "9", "--body", "x"],
    "a token": ["issue", "comment", "7", "--body", "ghp_" + "a1B2" * 9],
    "decided-in on a comment": ["issue", "comment", "7", "--body", "x", "--decided-in", "9"],
    # what the open issues say passes and must not
    "#3310, a question rewritten": ["api", "-X", "PATCH", _comment(QUESTIONED), "-f", f"body={QUESTION} Or not?"],
    "#3229, completed after wont-fix": ["issue", "close", "10", "--reason", "completed"],
    "#3229, no reason after wont-fix": ["issue", "close", "10"],
    "#3229, not planned after wont-fix": ["issue", "close", "10", "--reason", "not planned"],
    "#3316, a verdict dropped": ["api", "-X", "PATCH", _comment(VERDICT), "-f", "body=Which one?"],
    "#3316, a wait dropped": ["api", "-X", "PATCH", _comment(WAITING), "-f", "body=Never mind"],
}

BROKEN = {"comment", "close"}
"""The cases run a second time with GitHub refusing the write"""


def world(folder: Path) -> World:
    root = folder / "checkout"
    scratch(root, CONFIG)
    return World(root, guarded_home(folder / "home"), github())


def words(args: list[str], folder: Path) -> list[str]:
    note = folder / "note.md"
    note.write_text("From a file\n", encoding="utf-8")
    return [arg.replace("{file}", str(note)) for arg in args]


def said(text: str, folder: Path) -> str:
    """What was printed, less this run's folder and the id of a call"""
    return re.sub(r"call id=[0-9a-f]+", "call id=0", text.replace(str(folder), "<folder>"))


def runs() -> list[tuple[str, list[str], bool]]:
    return [(name, args, False) for name, args in CASES.items()] + [
        (f"{name}, refused by GitHub", CASES[name], True) for name in sorted(BROKEN)
    ]


def released(args: list[str], broken: bool) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        here = world(folder)
        if broken:
            here.fail(0)
        bin_ = here.replay.install(folder)
        env = {name: value for name, value in os.environ.items() if not name.startswith(("GH_", "SHIPMILL_"))}
        env |= {"PATH": f"{bin_}:{os.environ['PATH']}", "HOME": str(here.home)}
        env |= {name: str(Path.home() / place) for name, place in UV.items()}
        cmd = ["uvx", f"shipmill=={VERSION}", "--repo", str(here.root), "gh", *words(args, folder)]
        ran = subprocess.run(cmd, capture_output=True, text=True, env=env, input="From stdin\n", check=False)
        here.replay.state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
        return {
            "code": ran.returncode,
            "out": said(ran.stdout, folder),
            "err": said(ran.stderr, folder),
            "writes": here.replay.sent(),
            "unknown": here.replay.state["unknown"],
        }


def main() -> None:
    with ThreadPoolExecutor(2) as pool:
        found = pool.map(lambda run: (run[0], released(run[1], run[2])), runs())
        held = {"version": VERSION, "runs": dict(found)}
    KEPT.write_text(json.dumps(held, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
