"""Comparing the current deployment's answers with the previous release's, probe by probe (spec 084). It writes
nothing: `ops.compare_incident` writes what it found"""

import urllib.parse
from collections.abc import Sequence

from shipmill.domain.release.answers import Difference, Verdict, changes_answers, judged
from shipmill.domain.release.deployment import (
    COMPARE_PREFIX,
    DESCRIPTION_LIMIT,
    DeploymentState,
    address,
    is_compare,
)
from shipmill.domain.release.health import HEALTH_TIMEOUT, Http, HttpResponse, Unreachable
from shipmill.domain.release.tag import Tag
from shipmill.domain.release.version import Version
from shipmill.ops.compare_incident import Compared
from shipmill.ops.incident import shown_url
from shipmill.ops.observed import Observed, earlier, previous_release
from shipmill.ops.operate_hub import OperateHub, ReleaseGit
from shipmill.policy.environments import Probe as DeclaredProbe

PROBE_BODY_LIMIT = 1024 * 1024  # bytes of a probe's answer read


def _send(http: Http, url: str) -> HttpResponse | None:
    """A probe's GET: None when no HTTP answer comes back"""
    try:
        return http.get(url, HEALTH_TIMEOUT, PROBE_BODY_LIMIT)
    except Unreachable:
        return None


def _probe_url(address: str, probe: DeclaredProbe) -> str:
    return address.rstrip("/") + probe.path


def _compare_probe(http: Http, probe: DeclaredProbe, before: str, after: str) -> tuple[Verdict, Difference | None]:
    """Send the probe twice to the previous release's address and once to the new one's; a
    difference is sent once more to both, and counts only when it holds"""
    old, new = _probe_url(before, probe), _probe_url(after, probe)
    first, second = _send(http, old), _send(http, old)
    answer = _send(http, new)
    if first is None or second is None:
        return Verdict.UNCHECKED, None
    verdict, _ = judged((first, second), answer, probe.ignore)
    if verdict is not Verdict.DIFFERENT:
        return verdict, None
    third = _send(http, old)
    again = _send(http, new)
    if third is None:
        return Verdict.UNCHECKED, None
    return judged((third, first, second), again, probe.ignore)


def _explained(
    git: ReleaseGit, github: OperateHub, previous: Version, new: Version, differ: Sequence[str]
) -> dict[str, int]:
    """The pull request that explains each differing probe its body's `Changes answers:` line
    names: those merged between the two tags, read newest first until every probe is named"""
    left = set(differ)
    by: dict[str, int] = {}
    for number in git.merged_pulls(previous.tag, new.tag):
        if not left:
            break
        named = changes_answers(github.pull_body(number)) & left
        by.update(dict.fromkeys(named, number))
        left -= named
    return by


def _status_description(text: str) -> str:
    return f"{COMPARE_PREFIX} {text}"[:DESCRIPTION_LIMIT]


def _web(address: str) -> bool:
    return urllib.parse.urlsplit(address).scheme in ("http", "https")


def compare(
    git: ReleaseGit, github: OperateHub, http: Http, seen: Observed, tags: Sequence[Tag]
) -> Compared | str | None:
    """Compare the current deployment's answers with the previous release's, once per
    deployment (spec 084), writing nothing: the status to write, a report of why none is, or
    None when this run doesn't compare. A failed read of a pull request's body raises"""
    env = seen.env
    if not env.probes or seen.current is None or seen.tag is None:
        return None  # an environment without probes makes no request beyond its health check (D-63)
    if env.health is not None and (seen.probe is None or not seen.probe.healthy):
        return None
    if any(is_compare(s) for s in seen.statuses):
        return None
    replaced = next(earlier(github, seen, tags), None)
    if replaced is not None and replaced.tag >= seen.tag:  # a rollback: never compared with what it replaced
        return None
    previous = previous_release(github, seen, tags)
    if previous is None:
        return "not compared: no previous release"
    if previous.tag >= seen.tag:
        return None
    addresses = []
    for tag, statuses in ((seen.tag, seen.statuses), (previous.tag, previous.statuses)):
        found = address(statuses)
        if found is None:
            return f"not compared: {tag.tag} has no environment_url"
        if not _web(found):
            return f"not compared: {tag.tag}'s environment_url {shown_url(found)} is not an http(s) URL"
        addresses.append(found)
    after, before = addresses
    results = {p.name: (p, *_compare_probe(http, p, before, after)) for p in env.probes}

    def named(verdict: Verdict) -> list[str]:
        return [name for name, (_, v, _) in results.items() if v is verdict]

    unchecked, unstable = named(Verdict.UNCHECKED), named(Verdict.UNSTABLE)
    if len(unchecked) == len(results):
        return f"not compared: {previous.tag.tag} at {shown_url(before)} unreachable"
    notes = "".join(
        f" ({label}: {', '.join(names)})"
        for label, names in (("unstable", unstable), ("unchecked", unchecked))
        if names
    )
    was = previous.tag.tag
    if differ := named(Verdict.DIFFERENT):
        # the pull requests' bodies are read only now, when a difference holds
        by = _explained(git, github, previous.tag, seen.tag, differ)
        explained = [name for name in differ if name in by]
        unexplained = [name for name in differ if name not in by]
        pulls = ", ".join(f"#{n}" for n in sorted(set(by.values())))
        if not unexplained:
            names = ", ".join(explained)
            return Compared(
                previous.tag,
                DeploymentState.SUCCESS,
                _status_description(f"differs from {was} on {names}, explained by {pulls}"),
                f"compared with {was}: differs on {names}, explained by {pulls}{notes}",
            )
        names = ", ".join(unexplained)
        also = f" (explained by {pulls}: {', '.join(explained)})" if explained else ""
        differences = []
        for name in unexplained:
            probe, _, difference = results[name]
            assert difference is not None  # a difference that holds says how
            differences.append((probe, difference))
        return Compared(
            previous.tag,
            DeploymentState.FAILURE,
            _status_description(f"answers differ from {was} on {names}"),
            f"compared with {was}: differs on {names}{also}{notes}",
            tuple(differences),
        )
    same = named(Verdict.SAME)
    if not same:
        return f"not compared: no probe answered steadily on {was}{notes}"
    return Compared(
        previous.tag,
        DeploymentState.SUCCESS,
        _status_description(f"same answers as {was} on {len(same)} probes"),
        f"compared with {was}: same on {len(same)} probes{notes}",
    )
