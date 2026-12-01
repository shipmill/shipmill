"""Spec 104 (#1982): each `blocks:` entry of `status --item` carries its waiter's title, from the
reads already made, and `queue --json` carries the same title with no new read"""

import json
from pathlib import Path

import pytest

from shipmill.cli import main
from shipmill.errors import ReleaseError
from shipmill.item_links import TITLE_LIMIT, chain_holds, title_of
from shipmill.status import Issue, parse_issues
from tests.test_status_item import blocks
from tests.test_status_picture import REPO, facts, host, repo_with_release
from tests.test_status_records import ChainFake
from tests.test_status_summary import configured

LONG = "Deploy the ledger reader " + "and its migration " * 6  # past TITLE_LIMIT


def titled(ref: str, state: str, title: str | None, *holds: str) -> dict[str, object]:
    """chains.py show's row, with its title (None for an UNTRUSTED or UNREADABLE row's)"""
    return {"ref": ref, "state": state, "title": title, "holds": list(holds)}


def test_s104_7_a_title_is_cut_at_80_characters_with_its_control_characters_dropped() -> None:
    assert title_of("Ship the \x1b[31mreader\x9b0m\x07 now") == "Ship the [31mreader 0m now"
    assert TITLE_LIMIT == 80 and title_of("x" * 81) == "x" * 79 + "…"
    assert title_of(LONG) == LONG[: TITLE_LIMIT - 1].rstrip() + "…"  # no space before the ellipsis
    assert title_of("x" * 80) == "x" * 80  # 80 characters, not bytes: kept whole
    assert title_of("é" * 80) == "é" * 80
    assert title_of(None) is None and title_of(" \x1b\n ") is None


def test_s104_7_each_blocks_entry_prints_its_title_after_its_reference() -> None:
    """This repo's waiter from triage_state.py's row, another repo's from chains.py show's row,
    and one with no title read"""
    found = facts(
        issues=[
            Issue(4, "TRIAGED", verdict="plan", title="The item"),
            Issue(6, "BLOCKED", f"{REPO}#4:open", title="Ship the \x1b]0;pwned\x07reader"),
        ]
    )
    chain = [
        titled(f"{REPO}#4", "READY", "The item"),
        titled("acme/rest#9", "BLOCKED", LONG, f"{REPO}#6"),
        titled("acme/rest#10", "BLOCKED", None, "acme/rest#9"),
    ]
    cut = title_of(LONG)
    assert blocks(found, 4, chain) == [
        f'  blocks:  {REPO}#6 "Ship the ]0;pwned reader" (parked: waits on this)'
        f' -> acme/rest#9 "{cut}" (parked: waits on acme/web#6)'
        " -> acme/rest#10 (parked: waits on #9)"
    ]
    assert "\x1b" not in blocks(found, 4, chain)[0]


def test_s104_7_a_title_of_another_type_fails_the_read() -> None:
    with pytest.raises(ReleaseError, match="title"):
        chain_holds(json.dumps({"rows": [titled("acme/rest#9", "BLOCKED", None, f"{REPO}#4") | {"title": 9}]}))
    line = {"number": 4, "state": "NEW", "title": ["t"], "note": ""}
    with pytest.raises(ReleaseError, match="title"):
        parse_issues(json.dumps(line))
    assert parse_issues(json.dumps(line | {"title": "t"}))[0].title == "t"


WEB: list[dict[str, object]] = [
    {"number": 4, "state": "TRIAGED", "title": "The item", "note": "", "verdict": "opportunity"},
    {"number": 5, "state": "BLOCKED", "title": "Ship the reader", "note": f"waits on {REPO}#4:open"},
    {"number": 6, "state": "BLOCKED", "title": "Deploy \x1b[2Jit", "note": f"waits on {REPO}#5:open"},
]


def test_s104_7_the_item_prints_the_titles_of_its_waiters(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = configured(repo_with_release(tmp_path / "repo"))
    fake = ChainFake({REPO: WEB})
    fake.chain = [titled(f"{REPO}#4", "READY", "The item"), titled("acme/rest#9", "BLOCKED", "Read it", f"{REPO}#4")]
    assert main(["--repo", str(root), "status", "--item", "4"], state=fake, login=host) == 0
    shown = [line for line in capsys.readouterr().out.splitlines() if line.startswith("  blocks:")]
    assert shown == [
        '  blocks:  acme/rest#9 "Read it" (parked: waits on this),'
        f' {REPO}#5 "Ship the reader" (parked: waits on this),'
        f' {REPO}#6 "Deploy [2Jit" (parked: waits on #5)'
    ]


def test_s104_11_queue_carries_the_items_titles_with_no_new_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = configured(repo_with_release(tmp_path / "repo"))
    fake = ChainFake({REPO: WEB})
    assert main(["--repo", str(root), "queue", "--json"], state=fake, login=host) == 0
    queued = {i["number"]: i for i in json.loads(capsys.readouterr().out)["items"]}
    assert queued[4]["blocks"] == [
        {"ref": f"{REPO}#5", "bucket": "parked", "waits_on": [f"{REPO}#4"], "title": "Ship the reader"},
        {"ref": f"{REPO}#6", "bucket": "parked", "waits_on": [f"{REPO}#5"], "title": "Deploy [2Jit"},
    ]
    # no new read: no search, no pull request's or issue's own read, no walk
    gh = [c for c in fake.seen if c[0] == "gh"]
    assert not any(c[1:3] in (["pr", "view"], ["issue", "view"]) or "search" in " ".join(c) for c in gh)
    assert not any(c[1:3] == ["api", "graphql"] and "issueOrPullRequest" in c[4] for c in gh)
    assert not any(c[1].endswith("chains.py") for c in fake.seen)
    # the walk reads the same title of #5 as triage_state.py's row: the same title on both
    walked = ChainFake({REPO: WEB})
    walked.chain = [titled(f"{REPO}#4", "READY", "The item"), titled(f"{REPO}#5", "BLOCKED", "Ship the reader")]
    assert main(["--repo", str(root), "status", "--item", "4", "--json"], state=walked, login=host) == 0
    item = json.loads(capsys.readouterr().out)
    assert item["blocks"] == queued[4]["blocks"]
