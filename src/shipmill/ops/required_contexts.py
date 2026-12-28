"""The status checks a branch's rulesets and classic protection require (S-080-1), read through a
`RulesReader`, which only reads (S-080-16)"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.branch_rules import Classic
from shipmill.domain.release.required_check import Required

CLASSIC = "classic protection"
STATUS_CHECKS = "required_status_checks"  # the ruleset rule, and classic protection's key


class RulesReader(Protocol):
    """What the landing row reads, with the person's gh; each raises Unreadable on a 403 or a
    404, another ShipmillError when gh fails otherwise"""

    def branch_rules(self, repo: str, branch: str) -> Sequence[Mapping[str, Any]]:
        """GET repos/<repo>/rules/branches/<branch>: every active rule on the branch"""
        ...

    def ruleset(self, repo: str, ruleset_id: int) -> Mapping[str, Any]:
        """GET repos/<repo>/rulesets/<id>: its conditions, rules, and bypass actors"""
        ...

    def rulesets(self, repo: str) -> Sequence[Mapping[str, Any]]:
        """GET repos/<repo>/rulesets: the repository's rulesets, its organization's included"""
        ...

    def protection(self, repo: str, branch: str) -> Classic:
        """GET repos/<repo>/branches/<branch>/protection"""
        ...


@dataclass(frozen=True, slots=True)
class Contexts:
    """The required contexts that were read, and what couldn't be read, each said in a phrase"""

    required: tuple[Required, ...]
    unread: tuple[str, ...]


def _contexts(found: object) -> list[str] | None:
    """The contexts of a `required_status_checks` list of objects with a `context`; None when it
    isn't one"""
    if not isinstance(found, list) or not all(isinstance(c, Mapping) for c in found):
        return None
    contexts = [c.get("context") for c in found]
    return [str(c) for c in contexts] if all(isinstance(c, str) for c in contexts) else None


def required_contexts(reader: RulesReader | None, repo: str | None, branch: str) -> Contexts:
    """The contexts every active ruleset's `required_status_checks` rule and classic protection
    require on the branch, each listed once with its sources; reader None: gh isn't installed,
    repo None: the origin isn't a GitHub repository. A read that fails, or an answer that isn't
    the shape GitHub documents, is unread and the rest is still read"""
    if reader is None:
        return Contexts((), ("can't read the required checks: gh isn't installed",))
    if repo is None:
        return Contexts((), ("can't read the required checks: this checkout's origin isn't a GitHub repository",))
    sources: dict[str, list[str]] = {}
    unread: list[str] = []

    def add(context: str, source: str) -> None:
        listed = sources.setdefault(context, [])
        if source not in listed:
            listed.append(source)

    try:
        rules: Sequence[Mapping[str, Any]] = reader.branch_rules(repo, branch)
    except ShipmillError as exc:
        unread.append(f"can't read {branch}'s rulesets: {exc}")
        rules = []
    names: dict[int, str] = {}
    for rule in rules:
        if rule.get("type") != STATUS_CHECKS:
            continue
        label = _ruleset(reader, repo, rule.get("ruleset_id"), names, unread)
        parameters = rule.get("parameters")
        contexts = _contexts(parameters.get(STATUS_CHECKS) if isinstance(parameters, Mapping) else None)
        if contexts is None:
            unread.append(f"can't read the checks {label} requires: GitHub's answer lists none")
            continue
        for context in contexts:
            add(context, label)
    try:
        classic = reader.protection(repo, branch)
    except ShipmillError as exc:
        unread.append(f"can't read {branch}'s classic protection: {exc}")
        classic = None
    status = classic.body.get(STATUS_CHECKS) if classic is not None and classic.body is not None else None
    if isinstance(status, Mapping):
        listed = status.get("contexts", [])
        checks = _contexts(status.get("checks", []))
        if not isinstance(listed, list) or not all(isinstance(c, str) for c in listed) or checks is None:
            unread.append(f"can't read the checks {CLASSIC} requires: GitHub's answer isn't a list of them")
        else:
            for context in [*listed, *checks]:
                add(context, CLASSIC)
    return Contexts(tuple(Required(c, tuple(s)) for c, s in sources.items()), tuple(unread))


def _ruleset(reader: RulesReader, repo: str, ruleset_id: object, names: dict[int, str], unread: list[str]) -> str:
    """A ruleset as a source, `ruleset "<name>"`, its name read once per run; `ruleset <id>`
    when the name can't be read, which is unread"""
    if not isinstance(ruleset_id, int):
        unread.append("can't tell which ruleset requires a check: GitHub's answer names no ruleset id")
        return "a ruleset"
    if ruleset_id not in names:
        try:
            name = reader.ruleset(repo, ruleset_id).get("name")
        except ShipmillError as exc:
            unread.append(f"can't read the name of ruleset {ruleset_id}: {exc}")
            name = None
        names[ruleset_id] = f'ruleset "{name}"' if isinstance(name, str) else f"ruleset {ruleset_id}"
    return names[ruleset_id]
