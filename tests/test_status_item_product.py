"""Spec 104 (#1983): `status --item`'s `blocks:` lists the open issues of the product's other repos
that wait on the item through the `item depends=` pair of the App's body (S-160-23), found by a
capped issue search, on
fixture facts and an injected search, never the network"""

import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from shipmill import item_links
from shipmill.cli import main
from shipmill.errors import ReleaseError
from shipmill.item_links import ItemRead, ProductSearch, Reach, queries, strict_refs
from shipmill.item_status import Ref, explain
from shipmill.model import ItemRef
from shipmill.status import Facts, Issue
from tests import items
from tests.test_status_item import NONE, triage_state
from tests.test_status_picture import REPO, facts, host, repo_with_release
from tests.test_status_records import ChainFake
from tests.test_status_summary import configured

BOT = "shipmill-acme[bot]"
PRODUCT = ("acme/api", "acme/ops")


def issue(
    repo: str,
    number: int,
    body: str,
    title: str = "t",
    association: str = "MEMBER",
    state: str = "open",
    login: str = "amy",
) -> dict[str, object]:
    """One item of the search API's answer, as GitHub's REST search gives it"""
    return {
        "repository_url": f"https://api.github.com/repos/{repo}",
        "number": number,
        "state": state,
        "title": title,
        "body": body,
        "author_association": association,
        "user": {"login": login, "type": "Bot" if login.endswith("[bot]") else "User"},
    }


def waiter(
    repo: str, number: int, *on: str, title: str = "t", state: str = "open", login: str = BOT, association: str = "NONE"
) -> dict[str, object]:
    """An issue of the search's answer whose own body, by the App (or the --bot-login shipmill
    writes as), names on as `depends=` (S-160-23)"""
    body = items.body("The work.", depends=on, repo=repo)
    return issue(repo, number, body, title, association=association, state=state, login=login)


def answer(*items: dict[str, object], total: int | None = None, incomplete: bool = False) -> str:
    return json.dumps(
        {"total_count": len(items) if total is None else total, "incomplete_results": incomplete, "items": list(items)}
    )


class Searched:
    """The injected search: each query's answer is the items whose key term the query names"""

    def __init__(self, answers: dict[str, list[dict[str, object]]], fail: str | None = None) -> None:
        self.answers = answers
        self.fail = fail
        self.asked: list[tuple[str, int]] = []

    def __call__(self, query: str, page: int) -> str:
        self.asked.append((query, page))
        if self.fail is not None and self.fail in query:
            raise ReleaseError("gh: Server Error (HTTP 502)\nmore")
        return answer(*(i for term, items in self.answers.items() if f'"{term}"' in query for i in items))


def lines(search: Callable[[str, int], str], limit: int = item_links.SEARCH_LIMIT) -> list[str]:
    found: Facts = facts(issues=[Issue(4, "TRIAGED", verdict="plan", title="The item")])
    reach = Reach(ItemRead(None, ()), {}, None, ProductSearch(PRODUCT, search, BOT, limit))
    text = explain(found, Ref("4", 4, None), lambda _: NONE, None, reach).text()
    return [line for line in text.splitlines() if line.startswith("  blocks:")]


NOISE = [
    issue("acme/api", 10, items.body(depends=(f"{REPO}#4",), repo="acme/api")),  # a person's pasted pair
    waiter("acme/api", 11, f"{REPO}#4", state="closed"),  # a closed issue's
    issue("acme/api", 12, f"Depends on {REPO}#4"),  # a Depends on line's: no record (S-160-23)
    issue("acme/api", 13, f"Depends on {REPO}#4", login=BOT, association="NONE"),  # the App's line, unsigned
    issue("acme/api", 14, f"Related to {REPO}#4, see the waits"),  # a mere mention's
    waiter("acme/other", 15, f"{REPO}#4"),  # a repo outside the product's
    waiter("acme/api", 16, f"{REPO}#4") | {"pull_request": {"url": "u"}},  # a pull request's
    issue("acme/api", 17, items.body(depends=(f"{REPO}#4",), repo="acme/api"), login="eve", association="NONE"),
]


def test_s104_8_a_waiter_of_a_second_repo_and_its_waiter_in_a_third_are_listed() -> None:
    """Neither has a GitHub relation: only their item pairs and the search find them"""
    search = Searched(
        {
            f"{REPO}#4": [waiter("acme/api", 2, f"{REPO}#4", title="Ship the reader")],
            "acme/api#2": [waiter("acme/ops", 3, "acme/api#2", "acme/api#99", title="Deploy it")],
        }
    )
    assert lines(search) == [
        '  blocks:  acme/api#2 "Ship the reader" (parked: waits on this)'
        ' -> acme/ops#3 "Deploy it" (parked: waits on acme/api#2)'  # #99 is no open item seen: no hold
    ]
    # each level searched once, in the product's other repos, naming its items both ways
    assert [q for q, _ in search.asked] == [
        f'is:issue is:open repo:acme/api repo:acme/ops "{REPO}#4" OR "{REPO}/issues/4"',
        'is:issue is:open repo:acme/api repo:acme/ops "acme/api#2" OR "acme/api/issues/2"',
        'is:issue is:open repo:acme/api repo:acme/ops "acme/ops#3" OR "acme/ops/issues/3"',
    ]


def test_s104_8_a_persons_closed_lined_mentioned_or_outside_hit_lists_nothing() -> None:
    for hit in NOISE:
        assert lines(Searched({f"{REPO}#4": [hit]})) == [], hit


def test_s104_8_the_bot_counts_and_this_repo_is_never_searched() -> None:
    bot = waiter("acme/ops", 5, f"{REPO}#4")
    assert lines(Searched({f"{REPO}#4": [bot]})) == ['  blocks:  acme/ops#5 "t" (parked: waits on this)']
    mine = waiter(REPO, 6, f"{REPO}#4")  # this repo's waiters come from its notes
    assert lines(Searched({f"{REPO}#4": [mine]})) == []


def test_s104_8_strict_depends_lines_read_as_triage_state_reads_them() -> None:
    ts = triage_state()
    for name in ("DEPENDS", "STRICT_DEPENDS", "FENCE"):
        assert getattr(item_links, name).pattern == getattr(ts, name).pattern, name
        assert getattr(item_links, name).flags == getattr(ts, name).flags, name
    assert item_links.STRICT_REF == ts.STRICT_REF
    assert item_links.REFERENCE.pattern == ts.DEPENDENCY.pattern
    body = "Depends on #3 and acme/web#4; the note names acme/web#9\n~~~\nDepends on #8\n~~~\nDepends on #5 soon"
    assert [str(r) for r in strict_refs(body, "acme/api")] == ["acme/api#3", "acme/web#4"]


def test_s104_9_a_command_makes_at_most_10_search_requests_across_the_walk() -> None:
    """A chain of waiters one per level: the tenth request is the last, and blocks: keeps what
    it found and says why the rest is unread"""
    chain = {f"acme/api#{k}": [waiter("acme/api", k + 1, f"acme/api#{k}")] for k in range(1, 30)}
    search = Searched({f"{REPO}#4": [waiter("acme/api", 1, f"{REPO}#4")], **chain})
    shown = lines(search)
    assert len(search.asked) == 10
    assert shown[0].startswith('  blocks:  acme/api#1 "t" (parked: waits on this) -> acme/api#2 "t"')
    assert shown[0].endswith('acme/api#10 "t" (parked: waits on #9)')
    assert (
        shown[1] == "  blocks:  other repos unread: the search stopped at its 10 requests a command, before acme/api#10"
    )


def test_s104_9_a_page_past_the_first_counts_as_a_request() -> None:
    pages: list[int] = []

    def search(query: str, page: int) -> str:
        pages.append(page)
        return answer(waiter("acme/api", 1 + page, f"{REPO}#4"), total=250)

    shown = lines(search, limit=2)
    assert pages == [1, 2]
    assert shown == [
        '  blocks:  acme/api#2 "t" (parked: waits on this), acme/api#3 "t" (parked: waits on this)',
        f"  blocks:  other repos unread: the search stopped at its 2 requests a command, before {REPO}#4",
    ]


def test_s104_9_a_failed_or_incomplete_search_keeps_what_it_found() -> None:
    search = Searched({f"{REPO}#4": [waiter("acme/api", 2, f"{REPO}#4")]}, fail="acme/api#2")
    assert lines(search) == [
        '  blocks:  acme/api#2 "t" (parked: waits on this)',
        "  blocks:  other repos unread: the search failed: gh: Server Error (HTTP 502)",
    ]
    partial = answer(waiter("acme/api", 2, f"{REPO}#4"), incomplete=True)
    assert lines(lambda q, p: partial)[1] == "  blocks:  other repos unread: GitHub's search gave incomplete results"
    assert lines(lambda q, p: '{"items": 3}') == [
        "  blocks:  other repos unread: the search failed: gh api search/issues gave no items, total_count, and"
        " incomplete_results"
    ]


def test_s104_9_a_query_is_split_at_githubs_operator_limit() -> None:
    items = [ItemRef("acme/web", n) for n in range(1, 5)]
    found = queries(items, ("acme/api",))
    assert [len(named) for _, named in found] == [3, 1]  # six terms, five ORs, a query
    assert all(q.count(" OR ") <= 5 for q, _ in found)


HOME_CONFIG = '[agents]\nprompt = "/t"\napp_id = 7\n\n[product]\nrepos = ["acme/web", "acme/api"]\n'


class ProductFake(ChainFake):
    """ChainFake's picture, the home's config, and the search, each read kept"""

    def __init__(self, home: str | None = HOME_CONFIG, search: str | None = None, code: int = 0) -> None:
        super().__init__()
        self.home = home
        self.search = (
            search
            if search is not None
            else answer(
                waiter("acme/api", 2, f"{REPO}#4", title="Read", login=host(), association="OWNER")  # as the host
            )
        )
        self.code = code

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["gh", "api"] and "contents/.github/shipmill.toml" in cmd[2]:
            self.seen.append(cmd)
            if self.home is None:
                return subprocess.CompletedProcess(cmd, 1, "", "gh: Not Found (HTTP 404)\n")
            return subprocess.CompletedProcess(cmd, 0, self.home, "")
        if cmd[:5] == ["gh", "api", "-X", "GET", "search/issues"]:
            self.seen.append(cmd)
            return subprocess.CompletedProcess(cmd, self.code, self.search, "gh: Forbidden (HTTP 403)\n")
        return super().__call__(cmd)

    def searches(self) -> list[list[str]]:
        return [c for c in self.seen if c[:5] == ["gh", "api", "-X", "GET", "search/issues"]]

    def home_reads(self) -> list[list[str]]:
        return [c for c in self.seen if c[:2] == ["gh", "api"] and "contents/" in c[2]]


def component(root: Path, home: str = "acme/home") -> Path:
    config = root / ".github" / "shipmill.toml"
    config.write_text(config.read_text(encoding="utf-8") + f'\n[product]\nhome = "{home}"\n', encoding="utf-8")
    return root


def blocks_of(root: Path, fake: ProductFake, capsys: pytest.CaptureFixture[str]) -> list[str]:
    assert main(["--repo", str(root), "status", "--item", "4"], state=fake, login=host) == 0
    return [line for line in capsys.readouterr().out.splitlines() if line.startswith("  blocks:")]


def test_s104_9_a_repo_with_no_product_makes_no_search(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    fake = ProductFake()
    blocks_of(configured(repo_with_release(tmp_path / "repo")), fake, capsys)
    assert fake.searches() == [] and fake.home_reads() == []


def test_s104_9_a_component_reads_its_homes_config_once_and_searches_its_repos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = component(configured(repo_with_release(tmp_path / "repo")))
    fake = ProductFake()
    shown = blocks_of(root, fake, capsys)
    assert shown[0].startswith('  blocks:  acme/api#2 "Read" (parked: waits on this)')
    assert len(fake.home_reads()) == 1
    assert fake.home_reads()[0][2] == "repos/acme/home/contents/.github/shipmill.toml"
    query = fake.searches()[0][fake.searches()[0].index("-f") + 1]
    assert re.fullmatch(r"q=is:issue is:open repo:acme/home repo:acme/api .*", query)  # never acme/web


def test_s104_9_a_failed_search_or_an_unread_home_says_so_and_exits_0(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = component(configured(repo_with_release(tmp_path / "repo")))
    failed = blocks_of(root, ProductFake(code=1), capsys)
    assert failed[-1] == "  blocks:  other repos unread: the search failed: gh: Forbidden (HTTP 403)"
    missing = ProductFake(home=None)
    assert blocks_of(root, missing, capsys)[-1] == (
        "  blocks:  other repos unread: GitHub has no acme/home:.github/shipmill.toml on its default branch"
    )
    assert len(missing.home_reads()) == 1
    assert missing.searches() == []
    unlisted = ProductFake(home=HOME_CONFIG.replace('"acme/web", ', ""))
    assert blocks_of(root, unlisted, capsys)[-1].endswith(
        "doesn't list acme/web, so the product's repos aren't read (D-84)"
    )
    assert unlisted.searches() == []
