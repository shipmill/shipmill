"""The config keys shipmill refuses (spec 052, D-64): a refused key stops only the feature it
configured. The config still loads, the key is dropped, and every command that loads the
config says so once on stderr. A key no release of shipmill knew stays an error (D-63).

Since spec 166 section 6 this module is also the old reader's wrapper. The settings types and
their strict parsers are `policy`'s, which knows none of the catalogued keys and readings (R-4,
R-6); the old tree's commands keep D-63's and D-64's path through here: the catalogued keys
(`CATALOGUE`) are dropped with their refusals, the deprecated keys ([roadmap], [notices], and
[agents] prs, notify, remind_hours, credit and state_labels) are taken out and read as before,
the rest goes to `policy`'s parsers, and spec 040's reading of [agents] prompt is applied. So a
config that loaded before loads the same, with the same refusals and the same messages
(S-166-20). `Refusal` is `policy.RefusedKey` (O-10). This module goes with the old tree at 4.6"""

import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from shipmill.config import CONFIG_PATH, Table, config_path, read
from shipmill.errors import ReleaseError
from shipmill.lanes import Lane
from shipmill.policy.agents import _MAX_HOURS, AgentsConfig, ProductConfig, credit_of, read_agents
from shipmill.policy.autonomy import Autonomy, AutonomyPolicy, StageKind
from shipmill.policy.refused_key import NOTHING as NOTHING
from shipmill.policy.refused_key import RefusedKey
from shipmill.policy.release import NoticesConfig
from shipmill.policy.roadmap import RoadmapConfig
from shipmill.policy.settings import Settings, read_settings
from shipmill.policy.table import UnknownKeys

Refusal = RefusedKey
"""A refused key, `policy.RefusedKey` (O-10), under the name the old tree imports it by"""

MIN_SOAK_DAYS = Refusal(
    table="[lanes.stable]",
    key="min_soak_days",
    spec="029",
    off="the stable lane",
    fix="delete it, or run shipmill upgrade --apply stable-every-batch",
    lane=Lane.STABLE,
)
PLUGIN_UPDATE = Refusal(
    table="[agents]",
    key="plugin_update",
    spec="031",
    off=f"{NOTHING}: gate sessions load the installed plugin",
    fix="delete it",
)
CATALOGUE = (MIN_SOAK_DAYS, PLUGIN_UPDATE)


def drop(table: Table, header: str) -> tuple[Table, tuple[Refusal, ...]]:
    """The table without the catalogued keys it sets, whatever their values, and the refusals
    of those keys; header names the table as the config writes it, such as [agents]"""
    found = tuple(r for r in CATALOGUE if r.table == header and r.key in table.raw)
    if not found:
        return table, ()
    keys = {r.key for r in found}
    return Table({k: v for k, v in table.raw.items() if k not in keys}, table.where), found


def found(raw: Mapping[str, Any]) -> tuple[Refusal, ...]:
    """The catalogue's keys a config's raw tables set, in the catalogue's order, read without
    parsing the config: a table that isn't one sets none of them"""
    sets = []
    for refusal in CATALOGUE:
        table: object = raw
        for name in refusal.path:
            table = table.get(name) if isinstance(table, Mapping) else None
        if isinstance(table, Mapping) and refusal.key in table:
            sets.append(refusal)
    return tuple(sets)


def in_checkout(root: Path) -> tuple[Refusal, ...]:
    """The refused keys the checkout's config sets; none without a config file"""
    return found(read(config_path(root))) if (root / CONFIG_PATH).is_file() else ()


def records(refusals: Iterable[Refusal]) -> list[dict[str, str]]:
    """A --json object's "refused" list (S-052-11): empty on a config that sets no refused key"""
    return [r.record() for r in refusals]


_said: set[Refusal] = set()  # the refusals this command printed already


def begin() -> None:
    """A new command starts: the refusals it loads are printed again, once each"""
    _said.clear()


def report(refusals: Iterable[Refusal]) -> None:
    """Print each refusal once per command on stderr, however often the command loads the config"""
    for refusal in refusals:
        if refusal not in _said:
            _said.add(refusal)
            print(f"shipmill: refused: {refusal.message}", file=sys.stderr)


# -- the old reader's wrapper (spec 166 section 6) ------------------------------------------------

AGENTS = "[agents]"
DEPRECATED = ("roadmap", "notices")  # D-32, D-69: validated, read by nothing
DEPRECATED_AGENTS = ("prs", "notify", "remind_hours", "credit", "state_labels")  # specs 040, 051, D-154, D-161
_LANDS = re.compile(r"\b(?:merge\s+when\s+green|land)\b", re.IGNORECASE)


def lands(prompt: str) -> bool:
    """The legacy reading's words (spec 040): "merge when green", or "land" as a word, in any
    case. A word match, so "landing", "landed", "lands", and "island" are not "land"; and a
    literal one, so "do not land" holds "land" too"""
    return _LANDS.search(prompt) is not None


def read_prompt(autonomy: AutonomyPolicy, prompt: str) -> AutonomyPolicy:
    """S-040-6, with no end date (D-63): a config that sets none of triage, fix, and land
    reads land as act from a prompt that says "merge when green" or "land"; one that sets
    any of them reads nothing from the prompt"""
    if autonomy.sets_agent_stage() or not lands(prompt):
        return autonomy
    return replace(autonomy, land=Autonomy.ACT, from_prompt=frozenset({StageKind.LAND.value}))


def with_autonomy(agents: AgentsConfig, autonomy: AutonomyPolicy) -> AgentsConfig:
    """The section with the config's [autonomy], read with spec 040's legacy reading of its
    prompt (S-040-6), so the gate's levels are the ones `shipmill autonomy` prints"""
    return replace(agents, autonomy=read_prompt(autonomy, agents.prompt))


def _split(raw: Mapping[str, Any], keys: Sequence[str]) -> tuple[dict[str, Any], dict[str, Any]]:
    """The table without keys, and the keys it sets"""
    return {k: v for k, v in raw.items() if k not in keys}, {k: v for k, v in raw.items() if k in keys}


def _widened(exc: UnknownKeys, deprecated: Mapping[str, Sequence[str]]) -> UnknownKeys:
    """The unknown-keys refusal as the old reader words it: the table's deprecated keys among the
    allowed, since it reads them"""
    keys = deprecated.get(exc.where)
    return exc if keys is None else UnknownKeys(exc.where, exc.unknown, (*exc.allowed, *keys))


def _deprecated_agents(agents: AgentsConfig, old: Table, refusals: tuple[Refusal, ...]) -> AgentsConfig:
    """The section with its deprecated keys read and checked as before, each None without its key,
    and the catalogued keys' refusals before the sandbox's"""
    return replace(
        agents,
        prs=old.boolean("prs", default=False) if "prs" in old.raw else None,
        notify=old.boolean("notify", default=True) if "notify" in old.raw else None,
        remind_hours=old.integer("remind_hours", default=None, low=1, high=_MAX_HOURS),  # deprecated, still checked
        credit=credit_of(old),
        # S-131-10: deprecated, still checked: a value that isn't a boolean is refused
        state_labels=old.boolean("state_labels", default=False) if "state_labels" in old.raw else None,
        refused=(*refusals, *agents.refused),
    )


def agents(table: Table, platform: str = sys.platform) -> AgentsConfig:
    """`AgentsConfig.parse`: a refused key, whatever its value, is dropped before the
    unknown-keys check (S-052-3); the deprecated keys are read as before, and the rest strictly"""
    table, refusals = drop(table, AGENTS)
    rest, old = _split(table.raw, DEPRECATED_AGENTS)
    try:
        found = read_agents(Table(rest, table.where), platform)
    except UnknownKeys as exc:
        raise _widened(exc, {table.where: DEPRECATED_AGENTS}) from None
    return _deprecated_agents(found, Table(old, table.where), refusals)


def policy(raw: Mapping[str, Any], where: str, platform: str = sys.platform) -> Settings:
    """`Settings.parse`: the config with its catalogued keys dropped and their refusals kept
    (S-052-2), its deprecated keys and readings read, the rest read strictly"""
    rest, old = _split(raw, DEPRECATED)
    lane_refusals: list[Refusal] = []
    lanes = rest.get("lanes")
    if isinstance(lanes, dict):
        kept: dict[str, Any] = {}
        for name, lane in lanes.items():
            if isinstance(lane, dict):
                lane_table, dropped_keys = drop(Table(lane, where), f"[lanes.{name}]")
                lane_refusals += dropped_keys
                kept[name] = lane_table.raw
            else:
                kept[name] = lane
        rest["lanes"] = kept
    agents_old: dict[str, Any] = {}
    agent_refusals: tuple[Refusal, ...] = ()
    if isinstance(rest.get("agents"), dict):
        dropped, agent_refusals = drop(Table(rest["agents"], where), AGENTS)
        rest["agents"], agents_old = _split(dropped.raw, DEPRECATED_AGENTS)
    try:
        settings = read_settings(rest, where, platform)
    except UnknownKeys as exc:
        raise _widened(exc, {where: DEPRECATED, f"{where} [agents]": DEPRECATED_AGENTS}) from None
    top = Table(raw, where)
    autonomy, found_agents = settings.autonomy, settings.agents
    if found_agents is not None:  # spec 040's legacy reading; a config without [agents] has no prompt
        found_agents = _deprecated_agents(found_agents, Table(agents_old, f"{where} [agents]"), agent_refusals)
        found_agents = with_autonomy(found_agents, autonomy)
        autonomy = found_agents.autonomy
    return replace(
        settings,
        autonomy=autonomy,
        agents=found_agents,
        roadmap=RoadmapConfig.parse(top.table("roadmap")) if "roadmap" in old else None,
        notices=NoticesConfig.parse(top.table("notices")) if "notices" in old else None,
        refused=(*lane_refusals, *(found_agents.refused if found_agents is not None else ())),
    )


def policy_load(path: Path, platform: str = sys.platform) -> Settings:
    """`Settings.load`: the file's settings, its refusals said once per command on stderr (S-052-5)"""
    if not path.is_file():
        raise ReleaseError(f"no release policy at {path}")
    settings = policy(read(path), path.name, platform)
    report(settings.refused)
    return settings


def agents_load(root: Path, repo: str | None = None, platform: str = sys.platform) -> AgentsConfig:
    """`AgentsConfig.load`: the [agents] section alone: a repo may use the gate without the
    release keys. repo, the gate's, must not be named in its own [product] (S-038-3); platform,
    the host's, as parse reads it"""
    if not (root / CONFIG_PATH).is_file():
        raise ReleaseError(f"no {CONFIG_PATH} in {root}; add an [agents] section with a prompt to use the gate")
    path = config_path(root)
    raw = read(path)
    if "agents" not in raw:
        raise ReleaseError(f"{path} has no [agents] section; add one with a prompt to use the gate")
    top = Table(raw, path.name)
    found = agents(top.table("agents"), platform)
    report(found.refused)
    product = ProductConfig.read(top, found.app_id)  # the gate refuses a bad [product] too
    if product is not None:
        product.refuse_self(repo)
        product.refuse_outcomes(found.outcomes)
        product.refuse_projects(found.projects)
    return with_autonomy(found, AutonomyPolicy.parse(top.table("autonomy", optional=True)))
