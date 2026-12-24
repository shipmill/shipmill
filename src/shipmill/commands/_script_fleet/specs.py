"""SPEC_TO_MERGE (S-069-4): an open spec pull request nothing lands by itself, read as the merge gate reads
one, whose readers the command hands in"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from shipmill.commands._script_fleet.steps import GRAPHQL, StepFailed
from shipmill.commands._script_fleet.waiting import ITEM_KEYS, Item, Kind, nodes, repository, trusted_item
from shipmill.domain.items import item_marks, item_text, readings
from shipmill.domain.marks import question_family
from shipmill.domain.marks.codec import Marker
from shipmill.domain.measures import thread_answers

type Thread = list[dict[str, Any]]


@dataclass(frozen=True, slots=True)
class GateReaders:
    """`script pr-gate`'s own readers, so the queue and the gate judge a spec pull request alike: the issue
    its body or its reading names, a thread's comments, its newest question, the files that edit the
    direction, and the zone an accepted spec is decided in"""

    spec_refs: Callable[[str, Marker | None], Sequence[object]]
    comments: Callable[[dict[str, Any], str], Thread]
    newest_question: Callable[[Thread, frozenset[str]], int | None]
    direction_edits: Callable[[Iterable[str]], Sequence[str]]
    accepted_spec: str


def pulls_page(text: str, repo: str) -> tuple[list[dict[str, Any]], str | None]:
    """One page of the repo's open pull requests, and the next one's cursor, None on the last"""
    where = f"{GRAPHQL} for {repo}'s pull requests"
    found = repository(text, where)
    listed = nodes(found, "pullRequests", where)
    page = found["pullRequests"].get("pageInfo")
    if not isinstance(page, dict) or not isinstance(page.get("hasNextPage"), bool):
        raise StepFailed(GRAPHQL, f"error: {where}: no pageInfo")
    return listed, str(page["endCursor"]) if page["hasNextPage"] else None


def lands_itself(
    comments: Thread, bot_login: str | None, maintainers: frozenset[str], gate: GateReaders
) -> bool | None:
    """Whether the spec pull request's thread lands it without the maintainer (D-49, D-88): the newest
    trusted answer to its newest needs-decision question takes the recommended option (a relay the
    --bot-login posts counts only naming a maintainer, and not one refused), or the --bot-login's newest
    decided comment names the zone accepted-spec. None while its newest question has no trusted answer: a
    question holds it"""
    bots = frozenset({bot_login}) if bot_login else frozenset[str]()
    asked = gate.newest_question(comments, bots)
    if asked is not None:
        later = comments[asked + 1 :]
        read = thread_answers.readings_of(comments, bots)
        answer = thread_answers.newest_answer_at(later, bots, maintainers, read=read)
        if answer is None:
            return None
        refused = thread_answers.relay_refused(later[answer[0]], bots) is not None
        if not refused and thread_answers.takes(answer[1]):
            return True
    if not bot_login:
        return False  # with no --bot-login, no decided comment counts
    by_bot = [c for c in comments if bot_login.lower() in thread_answers.login_names(c.get("author"))]
    zones = [d.zone for c in by_bot if (d := question_family.decided(str(c["body"]))) is not None]
    return bool(zones) and zones[-1] == gate.accepted_spec


def spec_item(
    repo: str, node: dict[str, Any], bot_login: str | None, maintainers: frozenset[str], gate: GateReaders
) -> Item | None:
    """The SPEC_TO_MERGE row of one open pull request, or None (S-069-4): a draft, not a spec pull request,
    untrusted (S-069-9), a question holding it, or one that lands by itself, save one that edits
    docs/product.md or docs/product/, which only the maintainer merges (D-34). It has waited since its newest
    ready-for-review event, else its opening"""
    where = f"{GRAPHQL} for {repo}#{node.get('number')}"
    missing = [k for k in (*ITEM_KEYS, "isDraft") if k != "labels" and k not in node]
    if missing or node.get("__typename") != "PullRequest":
        raise StepFailed(GRAPHQL, f"error: {where}: not a pull request with {missing or ITEM_KEYS}")
    if node["state"] != "OPEN" or node["isDraft"]:
        return None
    reading = readings.node_reading(node, item_marks.HOME, bot_login)
    if not gate.spec_refs(str(node.get("body") or ""), reading) or not trusted_item(node, bot_login):
        return None
    lands = lands_itself(gate.comments(node, where), bot_login, maintainers, gate)
    if lands is None:
        return None
    paths = [str(f.get("path")) for f in nodes(node, "files", where)]
    page = node["files"].get("pageInfo")
    # past the first 100 files a direction edit can't be ruled out, so the maintainer merges it
    cut_off = not isinstance(page, Mapping) or page.get("hasNextPage") is not False
    if lands and not cut_off and not gate.direction_edits(paths):
        return None
    events = nodes(node, "timelineItems", where)
    ready = [item_text.timestamp(str(e["createdAt"])) for e in events if e.get("createdAt")]
    since = max(ready, default=None) or item_text.timestamp(str(node["createdAt"]))
    return Item(repo, Kind.SPEC_TO_MERGE, int(node["number"]), str(node["url"]), str(node["title"]), since)
