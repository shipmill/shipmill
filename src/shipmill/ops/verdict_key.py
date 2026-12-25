"""The key a merge gate verdict is kept under and the verdict as kept (spec 159): every input its judgment
read, or no key at all"""

import os
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.merge_verdict import GREEN, VERDICT_NAMES, Check, Gate, GateError, moment
from shipmill.domain.gate.verdict_inputs import Inputs
from shipmill.domain.grammar import TOOL_REQUIREMENT, TOOL_SEPARATORS, TOOL_VERSION
from shipmill.domain.items.item import Rollup
from shipmill.domain.items.verdict import BaseHead, StoredRefusal, StoredVerdict, VerdictKey
from shipmill.domain.reference import ItemRef
from shipmill.ops.gate_lines import lines, refusals

ROLLUPS = {None: "none", Rollup.FAILURE: "failure", Rollup.ERROR: "failure", Rollup.SUCCESS: "success"}
"""A check rollup's state as `checks_class` names the checks it sums up; any other is pending"""


def verdict_args(bot_login: str | None, agent: bool, tool: str | None) -> tuple[str, ...]:
    """S-159-1: the arguments that change a verdict, in one order, --tool in its normal form"""
    normal = key_tool(tool)
    return (
        *(() if bot_login is None else ("--bot-login", bot_login)),
        *(("--agent",) if agent else ()),
        *(() if normal is None else ("--tool", normal)),
    )


def key_tool(tool: str | None) -> str | None:
    """F-7 (#3076): --tool as the verdict key names it, one form for spellings `uvx --from` reads as one tool:
    surrounding space dropped; a URL as typed; a path (a `/`, or a leading `.` or `~`) absolute and
    normalised, as uvx resolves it from this process's folder; a requirement with its name normalised (PEP
    503), its extras and specifier without spaces, and uv's `name@<version>` as `name==<version>`. Anything
    else is kept as typed; the gate runs --tool as typed either way"""
    if tool is None:
        return None
    text = tool.strip()
    if "://" in text:
        return text
    if "/" in text or "\\" in text or text.startswith((".", "~")):
        return os.path.normpath(os.path.abspath(os.path.expanduser(text)))
    found = TOOL_REQUIREMENT.fullmatch(text)
    if found is None:
        return text
    name = TOOL_SEPARATORS.sub("-", found["name"]).lower()
    extras = "".join((found["extras"] or "").split()).lower()
    spec = "".join((found["spec"] or "").split())
    if spec.startswith("@") and TOOL_VERSION.fullmatch(spec[1:]):
        spec = f"=={spec[1:]}"
    return f"{name}{extras}{spec}"


def head_rollup(node: object) -> tuple[bool, Rollup | None]:
    """A commit's check rollup state as GraphQL gives it: (read, its state or None without checks); read is
    False for a shape no state can be named from"""
    if not isinstance(node, dict):
        return False, None
    rollup = node.get("statusCheckRollup")
    if rollup is None:
        return True, None
    state = rollup.get("state") if isinstance(rollup, dict) else None
    return (True, Rollup(state)) if state in {r.value for r in Rollup} else (False, None)


def rollup_class(rollup: Rollup | None) -> str:
    return ROLLUPS.get(rollup, "pending")


def checks_class(checks: Iterable[Check]) -> str:
    """The checks a judgment read, as rollup_class names a rollup: failure when one finished not green, else
    pending while one runs, else success, and none without checks"""
    found = list(checks)
    if not found:
        return "none"
    if any(c.done and c.conclusion not in GREEN for c in found):
        return "failure"
    return "pending" if any(not c.done for c in found) else "success"


def stamp_of(text: object) -> datetime | None:
    """A GitHub timestamp, or None for anything else"""
    try:
        return moment(text, "a timestamp")
    except GateError:
        return None


@dataclass(frozen=True, slots=True)
class Rules:
    """What one run judges by: the policy's commit is each base's, the rest the run's own. rules is None when
    this shipmill or the one it runs can't be named, and nothing is kept"""

    rules: tuple[str, ...] | None
    args: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class BaseTip:
    """The base branch's head the base checks read, None where they read none, and every check of it, a
    release job left out of them included (#3076 N-1)"""

    sha: str | None = None
    checks: tuple[Check, ...] = ()


def verdict_key(
    number: int,
    data: dict[str, Any],
    thread: dict[str, Any] | None,
    inputs: Inputs,
    policy: str | None,
    by: Rules,
    tip: BaseTip,
    checks: Iterable[Check],
) -> VerdictKey | None:
    """S-159-1, S-159-3: the key of a pull request's judgment, from what it read. None, and nothing is kept,
    when it read an input no key names, or a part can't be named: no thread (a draft, a closed pull request),
    a read without the part, or two reads that disagree. No part is read later than the input it stands for:
    the thread's updatedAt is `gh pr view`'s, and its head and base rollups agree with the checks the judgment
    read (#3009 review F-1, F-2)"""
    if thread is None or inputs.unkeyed or by.rules is None or tip.sha is None:
        return None
    repository = thread.get("repository")
    repo = repository.get("nameWithOwner") if isinstance(repository, dict) else None
    head = data.get("headRefOid")
    if not isinstance(repo, str) or not isinstance(head, str) or thread.get("headRefOid") != head:
        return None
    commits = thread.get("commits")
    nodes = commits.get("nodes") if isinstance(commits, dict) else None
    last = nodes[-1].get("commit") if isinstance(nodes, list) and nodes and isinstance(nodes[-1], dict) else None
    known, rollup = head_rollup(last)
    base_ref = thread.get("baseRef")
    target = base_ref.get("target") if isinstance(base_ref, dict) else None
    seen, base_rollup = head_rollup(target)
    updated = stamp_of(thread.get("updatedAt"))
    if not known or not seen or not isinstance(target, dict) or target.get("oid") != tip.sha or updated is None:
        return None
    if stamp_of(data.get("updatedAt")) != updated:
        return None  # a push, comment or edit between the two reads: the judgment read the older
    if rollup_class(rollup) != checks_class(checks) or rollup_class(base_rollup) != checks_class(tip.checks):
        return None  # a check finished or started between the reads
    threads = [(ItemRef(repo, n), stamp_of(at)) for n, at in sorted(inputs.threads.items())]
    stamped = tuple((ref, at) for ref, at in threads if at is not None)
    if len(stamped) != len(threads):
        return None
    try:
        base = BaseHead(str(data["baseRefName"]), tip.sha, base_rollup)
        return VerdictKey(ItemRef(repo, number), head, rollup, updated, stamped, base, policy, by.rules, by.args)
    except ShipmillError:
        return None


def stored_verdict(
    gate: Gate, held: tuple[str, ...], last: datetime | None, judged_at: datetime, cli: str
) -> StoredVerdict:
    """S-159-4, S-159-8: a verdict as kept: its word, lines and refusals before the window's step, the held
    labels and the window's last held merge it read, and when its reads began"""
    refused = tuple(StoredRefusal(r.code.value, r.source, r.message, r.fix, r.next.value) for r in refusals(gate, cli))
    return StoredVerdict(VERDICT_NAMES[gate.verdict], lines(gate), refused, held, last, judged_at)
