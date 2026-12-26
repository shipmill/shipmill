"""What the host's `github_limit` pause reads of GitHub (specs 095, 114 and 155): a bucket's rate, asked with
its own token, and the ledger's record of a bucket at the tick's reserve"""

import datetime as dt
import json
from collections.abc import Callable, Mapping

from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.host_pause import HostHeld, Rate, RateProbe, reserve_held
from shipmill.forge.budget import RESOURCES, Budget, BudgetHold, BudgetRecord, Priority, gh_probe, graphql_probe

type EnvOf = Callable[[Bucket], Mapping[str, str] | None]
"""A bucket's own environment, None when none is had"""


def rate_of(text: str, graphql: Budget | None) -> Rate | None:
    """`gh api rate_limit`'s JSON read for `core`'s `remaining` and `reset` (epoch seconds), and
    graphql, the budget GraphQL's own rateLimit gives (spec 155, S-155-11: REST's `graphql` is
    never read, it can show room while GraphQL answers RATE_LIMITED); None when the text isn't
    that shape or graphql couldn't be read"""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    resources = data.get("resources") if isinstance(data, dict) else None
    found = resources.get("core") if isinstance(resources, dict) else None
    if not isinstance(found, dict) or graphql is None:
        return None
    remaining, reset = found.get("remaining"), found.get("reset")
    if not isinstance(remaining, int) or isinstance(remaining, bool):
        return None
    if not isinstance(reset, int) or isinstance(reset, bool):
        return None
    spent = [graphql.reset] if graphql.remaining <= 0 else []
    if remaining <= 0:
        spent.append(dt.datetime.fromtimestamp(reset, tz=dt.UTC))
    return Rate(not spent, max(spent, default=None))


def rate_probe(env_of: EnvOf, program: str | None, ledger: BudgetRecord | None = None) -> RateProbe:
    """Spec 095 (S-095-5), spec 114 (S-114-8): `gh api rate_limit` and GraphQL's own rateLimit
    (spec 155) with the bucket's own token, env_of's environment for it, the reading saved in
    ledger when given; None when the bucket has no environment, gh is missing, doesn't answer in
    60 s, exits non-zero, or prints no rate"""

    def read(bucket: Bucket) -> Rate | None:
        environ = env_of(bucket)
        if program is None or environ is None:
            return None
        text = gh_probe(program, environ)()
        if text is None:
            return None
        graph = graphql_probe(program, environ)()
        if ledger is not None:
            ledger.refresh(bucket, lambda: text, dt.datetime.now(dt.UTC), lambda: graph)
        return rate_of(text, graph)

    return read


def at_reserve(ledger: BudgetRecord, rate: RateProbe, bucket: Bucket, now: dt.datetime) -> HostHeld | None:
    """Spec 114 (S-114-9), before a tick's first GitHub read, once the bucket's pause holds nothing: the
    ledger's record of bucket at the tick's reserve with its reset ahead, read again with the rate probe
    first when it is stale; None when it isn't, and the tick reads GitHub"""

    def refusal() -> tuple[BudgetHold | None, bool]:
        record = ledger.load(bucket)
        if record is None:
            return None, False
        return record.refusal(RESOURCES, Priority.TICK, now), record.stale(now)

    refused, stale = refusal()
    if refused is not None and stale:  # read again, at no cost to it
        rate(bucket)
        refused, _ = refusal()
    return None if refused is None else reserve_held(bucket, refused.resource, refused.reset)
