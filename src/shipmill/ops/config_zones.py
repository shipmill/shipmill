"""The zones a change of .github/shipmill.toml puts in, its tables compared parsed between the merge base
and the head, so a comment or a reorder doesn't count: decision-policy when [decisions] differs, or
[autonomy] raises a stage's level (D-99); security for any other table, at ask at least when
[agents.sandbox] gains an entry (spec 087, D-110)"""

from collections.abc import Mapping, Sequence
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.pull_change import FileChange, PullChange
from shipmill.ops.change_zones import Found, Pulls
from shipmill.policy.autonomy import AutonomyPolicy, EnvironmentName, Hold
from shipmill.policy.decide import Level, Zone
from shipmill.policy.sandbox import GRANT as GRANT_KEY
from shipmill.policy.sandbox import GRANT_TABLE, LOCAL_PORTS, SandboxConfig
from shipmill.policy.table import CONFIG_PATH, Table, Unparsed
from shipmill.policy.table import raw as raw_config  # R-14: a key strict parsing refuses is still compared

CONFIG = CONFIG_PATH.as_posix()
DECISIONS_TABLE = "decisions"
AUTONOMY_TABLE = "autonomy"
AGENTS_TABLE = "agents"
SANDBOX_TABLE = "sandbox"
SANDBOX = f"[{AGENTS_TABLE}.{SANDBOX_TABLE}]"
SANDBOX_LEVEL = Level.ASK  # a widening of [agents.sandbox] asks whatever [decisions] security sets (D-110)
ENVIRONMENTS_TABLE = "environments"


def config_zones(found: Found, pulls: Pulls, change: PullChange, file: FileChange) -> None:
    """decision-policy when [decisions] differs parsed between the merge base and the head,
    or a stage's [autonomy] level rises (D-99); security when a table other than
    [decisions] differs; a side that doesn't parse counts as both"""
    sides: list[Mapping[str, Any]] = []
    at_base = file.status != "added" and (file.previous or file.path) == CONFIG
    at_head = file.status != "removed" and file.path == CONFIG
    for side, present in ((change.base, at_base), (change.head, at_head)):
        if not present:  # an added config, a removed one, or one renamed to or from another path
            sides.append({})
            continue
        try:
            sides.append(raw_config(pulls.text_at(side, CONFIG), CONFIG))
        except Unparsed as exc:
            reason = f"{CONFIG} at {side[:7]} doesn't parse ({exc.syntax}), so its tables can't be compared"
            found.add(Zone.DECISION_POLICY, reason)
            found.add(Zone.SECURITY, reason, CONFIG)
            found.at_least(Zone.SECURITY, SANDBOX_LEVEL)  # a widening of [agents.sandbox] can't be ruled out
            return
    before, after = sides
    if before.get(DECISIONS_TABLE, {}) != after.get(DECISIONS_TABLE, {}):  # an empty table sets nothing
        found.add(Zone.DECISION_POLICY, f"{CONFIG} changes its [{DECISIONS_TABLE}] table")
    if _rest(before) != _rest(after):
        if at_head:  # a removed config leaves no levels to run by
            _raise(found, change, before, after)
        found.add(Zone.SECURITY, f"{CONFIG} changes outside [{DECISIONS_TABLE}]", CONFIG)
    added = sandbox_added(before, after)
    if added:  # spec 087: whatever [decisions] security sets, a widening waits for the maintainer
        reason = f"{CONFIG} widens {SANDBOX}: adds {', '.join(added)}, which asks whatever security is set to (D-110)"
        found.add(Zone.SECURITY, reason, CONFIG)
        found.at_least(Zone.SECURITY, SANDBOX_LEVEL)


def sandbox_added(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[str]:
    """Each entry [agents.sandbox] or its grant holds at the head and not at the merge base, as
    `<key> <entry>` (`grant.<key> <entry>` for the grant's), compared raw, so an entry a malformed
    key would drop still counts, as does a key shipmill doesn't know; a sandbox or a grant that
    isn't a table is one entry of its own. `local_ports = false` is no entry: it opens nothing,
    so only setting it true widens (S-087-11). The merge base holds only the entries its
    sessions ran with: none of a key it refused, so fixing a malformed key widens, nor any when
    its table fails the load. A key dropped only off macOS (S-087-26) still counts as held, as
    the merge base's sessions on a macOS gate ran with it"""
    was, now = _sandbox_held(before), _sandbox_entries(after)
    return [f"{key} {entry!r}" for key, entries in now.items() for entry in entries if entry not in was.get(key, [])]


def _sandbox_held(raw: Mapping[str, Any]) -> dict[str, list[object]]:
    """The merge base's entries, less each key SandboxConfig.parse refuses there (D-64)"""
    agents = raw.get(AGENTS_TABLE)
    sandbox = agents.get(SANDBOX_TABLE) if isinstance(agents, Mapping) else None
    if not isinstance(sandbox, dict):  # none, or one refused whole
        return {}
    try:
        _, refused = SandboxConfig.parse(sandbox, f"[{AGENTS_TABLE}]")
    except ShipmillError:  # a key shipmill doesn't know fails the load (D-63): no session ran with any
        return {}
    dropped = {_held_key(r.table, r.key) for r in refused}
    entries = _sandbox_entries(raw)
    if GRANT_KEY in dropped:  # a grant that isn't a table: none of its entries was ever granted
        dropped |= {key for key in entries if key.startswith(f"{GRANT_KEY}.")}
    return {key: found for key, found in entries.items() if key not in dropped}


def _held_key(table: str, key: str) -> str:
    """A refusal's key as _sandbox_entries names it: a grant's as grant.<key>"""
    return f"{GRANT_KEY}.{key}" if table == GRANT_TABLE else key


def _sandbox_entries(raw: Mapping[str, Any]) -> dict[str, list[object]]:
    agents = raw.get(AGENTS_TABLE)
    sandbox = agents.get(SANDBOX_TABLE) if isinstance(agents, Mapping) else None
    if sandbox is None:
        return {}
    if not isinstance(sandbox, Mapping):
        return {SANDBOX: [sandbox]}
    found = _table_entries(sandbox, "")
    grant = sandbox.get(GRANT_KEY)
    if isinstance(grant, Mapping):
        found.pop(GRANT_KEY)
        found |= _table_entries(grant, f"{GRANT_KEY}.")
    return found


def _table_entries(table: Mapping[str, Any], prefix: str) -> dict[str, list[object]]:
    """Each key's entries, raw: a list's items, or the value as one; local_ports = false none"""
    found: dict[str, list[object]] = {}
    for key, value in table.items():
        if key == LOCAL_PORTS and value is False:
            continue
        found[f"{prefix}{key}"] = list(value) if isinstance(value, list) else [value]
    return found


def _raise(found: Found, change: PullChange, before: Mapping[str, Any], after: Mapping[str, Any]) -> None:
    """decision-policy when a stage's [autonomy] level rises from the merge base to the head
    (D-99); a side whose levels can't be read counts, as a raise can't be ruled out"""
    sides: list[tuple[AutonomyPolicy, tuple[EnvironmentName, ...]]] = []
    for sha, raw in ((change.base, before), (change.head, after)):
        try:
            sides.append(stage_policy(raw, f"{CONFIG} at {sha[:7]}"))
        except ShipmillError as exc:
            reason = f"{CONFIG}'s [{AUTONOMY_TABLE}] levels can't be read at {sha[:7]} ({exc})"
            found.add(Zone.DECISION_POLICY, f"{reason}, so a raise can't be ruled out")
            return
    rises = raised(sides[0][0], *sides[1])
    if rises:
        found.add(Zone.DECISION_POLICY, f"{CONFIG} raises [{AUTONOMY_TABLE}] levels: {', '.join(rises)} (D-99)")


def stage_policy(raw: Mapping[str, Any], where: str) -> tuple[AutonomyPolicy, tuple[EnvironmentName, ...]]:
    """The config's [autonomy] as `shipmill autonomy` resolves it: its defaults, and the
    environments [environments] names"""
    top = Table(raw, where)
    policy = AutonomyPolicy.parse(top.table(AUTONOMY_TABLE, optional=True))
    return policy, tuple(EnvironmentName(name) for name in top.table(ENVIRONMENTS_TABLE, optional=True).raw)


def raised(base: AutonomyPolicy, head: AutonomyPolicy, environments: Sequence[EnvironmentName]) -> list[str]:
    """Each stage whose level, the hold left out, rises from the base to the head, as
    `<stage> <base level> -> <head level>`; a stage the base lacks, such as a new
    deploy.<env>, is read at the base's default for it"""
    hold = Hold()
    was = {row.stage: row.configured for row in base.levels(hold, {*head.deploy, *environments})}
    return [
        f"{row.stage} {was[row.stage]} -> {row.configured}"
        for row in head.levels(hold, environments)
        if row.configured.rank > was[row.stage].rank
    ]


def _rest(raw: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in raw.items() if k != DECISIONS_TABLE}
