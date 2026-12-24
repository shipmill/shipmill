"""The config file, .github/shipmill.toml, and the strict reader every section parser uses:
one file, one section per layer (D-4). `Table`, `loads`, the raw read and the branch-name rule
are `policy`'s since spec 166 section 6 (R-1), and `[trends]` too; each is imported back. The
one-table readers below keep their behaviour for their callers until those move (R-2)"""

import json
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from shipmill import label_registry
from shipmill.errors import ReleaseError
from shipmill.policy.table import _REQUIRED as _REQUIRED
from shipmill.policy.table import CONFIG_PATH as CONFIG_PATH
from shipmill.policy.table import Table as Table
from shipmill.policy.table import _branch_refusal as _branch_refusal
from shipmill.policy.table import branch_name as branch_name
from shipmill.policy.table import loads as loads
from shipmill.policy.table import raw as _parse
from shipmill.policy.trends import BASELINE as BASELINE
from shipmill.policy.trends import BUCKET_DAYS as BUCKET_DAYS
from shipmill.policy.trends import LOG_SIGMA as LOG_SIGMA
from shipmill.policy.trends import REPORT_SIGMA as REPORT_SIGMA
from shipmill.policy.trends import Series as Series
from shipmill.policy.trends import TrendsConfig as TrendsConfig


def config_path(root: Path) -> Path:
    """The file shipmill reads its settings from: .github/shipmill.toml"""
    path = root / CONFIG_PATH
    if not path.is_file():
        raise ReleaseError(f"no release policy at {path}")
    return path


def read(path: Path) -> Mapping[str, Any]:
    """The file's TOML; a syntax error names the file"""
    return loads(path.read_text(encoding="utf-8"), str(path))


def read_unchecked(path: Path) -> Mapping[str, Any]:
    """The file's TOML with no requires check, for a reader of one table that a newer config
    must not stop (S-038-4: the credential helpers read [product] alone); a syntax error still
    names the file"""
    return loads_unchecked(path.read_text(encoding="utf-8"), str(path))


def loads_unchecked(text: str, where: str) -> Mapping[str, Any]:
    """text's TOML with no requires check, as `read_unchecked` reads a file: for another
    repo's config, read for one table (spec 038's doctor); a syntax error names where"""
    return _parse(text, where)


def policy_branch(root: Path) -> str | None:
    """The top-level `branch` the checkout's config sets, the branch releases land on, which
    the landing checks compare against (#694); None without a config or without the key. Read
    alone, with no requires check, as a reader of one key a newer config must not stop"""
    path = root / CONFIG_PATH
    if not path.is_file():
        return None
    return branch_in(path.read_text(encoding="utf-8"), str(path))


def branch_in(text: str, where: str) -> str | None:
    """The top-level `branch` a config's text sets, None without the key; where names the
    file, or the ref it was read at, in a refusal"""
    value = _parse(text, where).get("branch")
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise ReleaseError(f"{where}: branch must be a non-empty string, got {value!r}")
    return branch_name(value, where)


# -- the watch's reader (#3115): the environments, the autonomy levels, [agents], and [product]
# home and repos as shipmill.state.watch reads them, moved here as they were, so a reader such
# as `items show` reads them without importing the watch. Its refusals are Refused, the watch's
# exit 2, as before; watch re-exports every name for its own callers

INCIDENT_LABEL = label_registry.INCIDENT  # the default of [operate] incident_label (S-128-2)
AUTONOMY = ("observe", "propose", "act")


class Refused(SystemExit):
    """Bad input: the message goes to stderr, and the watch exits 2"""

    def __init__(self, message: str) -> None:
        super().__init__(2)
        self.message = message

    def __str__(self) -> str:
        return self.message


@dataclass(frozen=True)
class Environment:
    name: str
    source: str | None  # `from`: promoted from this environment
    bake_minutes: int
    deploy: str = "act"  # [autonomy] deploy.<name>: observe, propose, or act (the default, D-7)


@dataclass(frozen=True)
class Config:
    """What the watch reads from the shipmill config"""

    environments: list[Environment]
    incident_label: str
    upgrade: str = "propose"  # [autonomy] upgrade: observe, propose (the default), or act (spec 014)
    land: str = "propose"  # [autonomy] land, with the legacy reading of [agents] prompt (spec 040)
    revert: str = "observe"  # [autonomy] revert: observe (the default), propose, or act (spec 079)


def config(text: str, policy: Path, incident_label: str | None = None) -> Config:
    """The environments, the incident label, and the upgrade, land, and revert autonomy of the
    config, read as shipmill reads it, with tomllib. A given incident_label (the --incident-label
    flag) takes the place of the config's, which is still checked"""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise Refused(f"error: {policy}: {exc}") from None
    envs, levels = environments_toml(raw, policy), deploy_autonomy_toml(raw, policy)
    label, upgrade = incident_label_toml(raw, policy), upgrade_autonomy_toml(raw, policy)
    land = land_autonomy_toml(raw, policy)
    revert = revert_autonomy_toml(raw, policy)
    deployed = [replace(e, deploy=levels.get(e.name, "act")) for e in envs]
    return Config(deployed, incident_label or label, upgrade, land, revert)


def revert_level(value: object, policy: Path) -> str:
    if not isinstance(value, str) or value not in AUTONOMY:
        raise Refused(f"error: {policy}: [autonomy] revert must be one of {list(AUTONOMY)}, got {value!r}")
    return value


def revert_autonomy_toml(raw: dict[str, object], policy: Path) -> str:
    """[autonomy] revert of the parsed config, or its default, observe (spec 079, D-63)"""
    table = raw.get("autonomy", {})
    if not isinstance(table, dict):
        raise Refused(f"error: {policy}: autonomy is not a table")
    return revert_level(table.get("revert", "observe"), policy)


def autonomy_level(value: object, name: str, policy: Path) -> str:
    if not isinstance(value, str) or value not in AUTONOMY:
        raise Refused(f"error: {policy}: [autonomy] deploy.{name} must be one of {list(AUTONOMY)}, got {value!r}")
    return value


def upgrade_level(value: object, policy: Path) -> str:
    if not isinstance(value, str) or value not in AUTONOMY:
        raise Refused(f"error: {policy}: [autonomy] upgrade must be one of {list(AUTONOMY)}, got {value!r}")
    return value


def upgrade_autonomy_toml(raw: dict[str, object], policy: Path) -> str:
    """[autonomy] upgrade of the parsed config, or its default, propose"""
    table = raw.get("autonomy", {})
    if not isinstance(table, dict):
        raise Refused(f"error: {policy}: autonomy is not a table")
    return upgrade_level(table.get("upgrade", "propose"), policy)


# -- [autonomy] triage, fix, and land (spec 040): how far the gate's sessions go, read as
# shipmill's AutonomyPolicy reads them, since a script can't import shipmill

AGENT_STAGES = ("triage", "fix", "land")  # shipmill's autonomy.AGENT_STAGES
# shipmill's AutonomyPolicy defaults (D-51): a pull request waits for a person to merge it
AGENT_DEFAULTS = {"triage": "act", "fix": "act", "land": "propose"}
# the legacy reading's words (S-040-6): shipmill's autonomy._LANDS
LANDS = re.compile(r"\b(?:merge\s+when\s+green|land)\b", re.IGNORECASE)


@dataclass(frozen=True)
class AgentLevel:
    """One agent stage's row of `shipmill autonomy`: its configured level and where that
    comes from, config, default, or prompt (the legacy reading); the hold is applied on read"""

    stage: str
    configured: str
    source: str

    def effective(self, held: bool) -> str:
        return held_level(self.configured, held)

    def record(self, held: bool) -> dict[str, str]:
        """The row as `shipmill autonomy --json` prints it: a stage the hold lowers reads hold"""
        effective = self.effective(held)
        source = "hold" if effective != self.configured else self.source
        return {"stage": self.stage, "configured": self.configured, "effective": effective, "source": source}

    def text(self, held: bool) -> str:
        """`land propose (hold)`: the effective level and its source"""
        row = self.record(held)
        return f"{self.stage} {row['effective']} ({row['source']})"


def agent_level(value: object, stage: str, policy: Path) -> str:
    if not isinstance(value, str) or value not in AUTONOMY:
        raise Refused(f"error: {policy}: [autonomy] {stage} must be one of {list(AUTONOMY)}, got {value!r}")
    return value


def agent_levels(found: dict[str, object], sets_stage: bool, prompt: object, policy: Path) -> tuple[AgentLevel, ...]:
    """The agent stages' levels from the keys [autonomy] sets (found), each checked, the rest at
    their default; and S-040-6, with no end date (D-63): a config that sets none of triage, fix,
    and land reads land as act from an [agents] prompt holding "merge when green" or "land" as a
    word"""
    levels = {
        stage: AgentLevel(stage, agent_level(found[stage], stage, policy), "config")
        if stage in found
        else AgentLevel(stage, AGENT_DEFAULTS[stage], "default")
        for stage in AGENT_STAGES
    }
    if not sets_stage and isinstance(prompt, str) and LANDS.search(prompt) is not None:
        levels["land"] = AgentLevel("land", "act", "prompt")
    return tuple(levels[stage] for stage in AGENT_STAGES)


def agent_levels_toml(raw: dict[str, object], policy: Path) -> tuple[AgentLevel, ...]:
    """[autonomy] triage, fix, and land of the parsed config, with the legacy reading of
    [agents] prompt (S-040-6)"""
    table = raw.get("autonomy", {})
    if not isinstance(table, dict):
        raise Refused(f"error: {policy}: autonomy is not a table")
    found = {stage: table[stage] for stage in AGENT_STAGES if stage in table}
    agents = raw.get("agents")
    prompt = agents.get("prompt") if isinstance(agents, dict) else None
    return agent_levels(found, bool(found), prompt, policy)


def land_autonomy_toml(raw: dict[str, object], policy: Path) -> str:
    """[autonomy] land of the parsed config, or its default, propose, with the legacy reading
    of [agents] prompt (S-040-6)"""
    return agent_levels_toml(raw, policy)[-1].configured


def held_level(level: str, held: bool) -> str:
    """The effective level: an open shipmill-hold issue turns act into propose (D-8)"""
    return "propose" if level == "act" and held else level


def held_land(level: str, held: bool) -> str:
    """The effective land level, under the hold as every stage's is"""
    return held_level(level, held)


def deploy_autonomy_toml(raw: dict[str, object], policy: Path) -> dict[str, str]:
    """[autonomy] deploy.<name> of the parsed config, per environment that sets it"""
    table = raw.get("autonomy", {})
    deploy = table.get("deploy", {}) if isinstance(table, dict) else None
    if not isinstance(deploy, dict):
        raise Refused(f"error: {policy}: [autonomy] deploy is a table of environments")
    return {name: autonomy_level(value, name, policy) for name, value in deploy.items()}


def environments_toml(raw: dict[str, object], policy: Path) -> list[Environment]:
    """The [environments] tables of the parsed config, in the order the config declares them"""
    tables = raw.get("environments", {})
    if not isinstance(tables, dict):
        raise Refused(f"error: {policy}: environments is not a table")
    found = []
    for name, table in tables.items():
        if not isinstance(table, dict):
            raise Refused(f"error: {policy}: environments.{name} is not a table")
        source = table.get("from")
        bake = table.get("bake_minutes", 0)
        if not (source is None or isinstance(source, str)) or isinstance(bake, bool) or not isinstance(bake, int):
            raise Refused(f"error: {policy}: environments.{name} has a malformed from or bake_minutes")
        found.append(Environment(name, source or None, bake))
    return found


def incident_label_toml(raw: dict[str, object], policy: Path) -> str:
    """[operate] incident_label of the parsed config, or the default"""
    table = raw.get("operate", {})
    label = table.get("incident_label", INCIDENT_LABEL) if isinstance(table, dict) else None
    if not isinstance(label, str) or not label:
        raise Refused(f"error: {policy}: [operate] incident_label must be a non-empty string")
    return label


def agents_table(text: str, policy: Path) -> dict[str, str] | None:
    """[agents] of the config, each value as TOML writes it; None without the table"""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise Refused(f"error: {policy}: {exc}") from None
    return agents_table_toml(raw, policy)


def agents_table_toml(raw: dict[str, object], policy: Path) -> dict[str, str] | None:
    table = raw.get("agents")
    if table is None:
        return None
    if not isinstance(table, dict):
        raise Refused(f"error: {policy}: agents is not a table")
    return {k: json.dumps(v) if isinstance(v, (str, bool)) else str(v) for k, v in table.items()}


def product_home(text: str, policy: Path) -> str | None:
    """[product] home of the config, the product's home repo as owner/name (spec 038); None
    without the table or the key, or for `standalone = true` (spec 043). The other key, repos,
    is the home repo's own and not read here. A home that isn't owner/name by triage_state.py's
    rule is refused, and so is standalone set to anything but true or beside another key"""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise Refused(f"error: {policy}: {exc}") from None
    return product_home_toml(raw, policy)


def triage_home(text: str, policy: Path, repo: str) -> str | None:
    """The --home triage_state.py reads with: the config's [product] home in a component, the
    repo itself in the home repo (its config has [product] repos), whose coordinator routes
    its own upstream reports (upstream_state.py's ROUTE_DUE, #1487), else None. triage_state.py
    reads no product holds and adds no hold note with --home naming the repo itself"""
    home = product_home(text, policy)
    if home is None and product_repos(text, policy) is not None:
        return repo
    return home


def _home_repo(text: str) -> bool:
    """The item rules' owner/name rule (`item_rules.home_repo`, #3114), imported when a [product]
    repo is read, so the rest of this module never imports the rules"""
    from shipmill import item_rules

    return item_rules.home_repo(text)


def checked_home(home: object, policy: Path) -> str | None:
    """A [product] home as read, refused unless it is owner/name by triage_state.py's rule"""
    if home is None:
        return None
    if isinstance(home, str) and _home_repo(home):
        return home
    raise Refused(f"error: {policy}: [product] home must be owner/name, such as acme/product; got {home!r}")


def product_home_toml(raw: dict[str, object], policy: Path) -> str | None:
    table = raw.get("product")
    if table is None:
        return None
    if not isinstance(table, dict):
        raise Refused(f"error: {policy}: product is not a table")
    if standalone_toml(table, policy):
        return None
    return checked_home(table.get("home"), policy)


def standalone_toml(table: dict[str, object], policy: Path) -> bool:
    """True for a [product] table that is `standalone = true` alone, a repo that stands alone
    (spec 043), which reads as no table; False without the key. standalone with any other
    value, or beside another key, is refused naming the key, as shipmill's ProductConfig does"""
    if "standalone" not in table:
        return False
    others = sorted(set(table) - {"standalone"})
    if others:
        raise Refused(
            f"error: {policy}: [product] standalone can't be set beside {others[0]}; a repo that stands alone"
            " sets standalone = true alone, a product's repo sets home or repos instead"
        )
    if table["standalone"] is not True:
        raise Refused(f"error: {policy}: [product] standalone takes only true; got {table['standalone']!r}")
    return True


PRODUCT_KEYS = ("home", "repos", "standalone")


def product_repos(text: str, policy: Path) -> tuple[str, ...] | None:
    """[product] repos of the config, the home repo's component repos (spec 038); None without
    the table, in a component's (home set), or for `standalone = true` (spec 043). Checked as
    shipmill's ProductConfig checks them: only home, repos, or standalone in the table, one of
    them and never two, and repos a non-empty list of owner/name with no repo twice (case
    ignored); anything else is refused naming the key.
    That repos needs [agents] app_id is the caller's to check, as it is the writer's"""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise Refused(f"error: {policy}: {exc}") from None
    table = raw.get("product")
    if table is None:
        return None
    if not isinstance(table, dict):
        raise Refused(f"error: {policy}: product is not a table")
    unknown = sorted(set(table) - set(PRODUCT_KEYS))
    if unknown:
        raise Refused(
            f"error: {policy}: [product] has an unknown key {unknown[0]!r}; it holds home, repos, or standalone"
        )
    if standalone_toml(table, policy):
        return None
    repos = table.get("repos")
    if repos is not None and not (isinstance(repos, list) and all(isinstance(r, str) for r in repos)):
        raise Refused(f"error: {policy}: [product] repos must be a list of owner/name strings; got {repos!r}")
    return checked_repos("home" in table, repos, policy)


def checked_repos(has_home: bool, repos: list[str] | None, policy: Path) -> tuple[str, ...] | None:
    """[product] repos as read, refused unless it is a non-empty list of owner/name by
    triage_state.py's rule with no repo twice, in a table without home"""
    if repos is None:
        if not has_home:
            raise Refused(f"error: {policy}: [product] sets neither home (in a component) nor repos (in the home repo)")
        return None
    if has_home:
        raise Refused(f"error: {policy}: [product] home and repos can't both be set; a repo is the home or a component")
    if not repos:
        raise Refused(f"error: {policy}: [product] repos must list at least one repo")
    seen: set[str] = set()
    for repo in repos:
        if not _home_repo(repo):
            raise Refused(f"error: {policy}: [product] repos holds {repo!r}; each repo is owner/name")
        if repo.lower() in seen:
            raise Refused(f"error: {policy}: [product] repos lists {repo} twice")
        seen.add(repo.lower())
    return tuple(repos)


# -- the Python 3.10 fallback: no tomllib, so the plain forms are read with regexes, and any other form
# is refused rather than misread. Moved here from the watch (spec 169 section 7, R-10) for the two that
# still read the config through it, shipmill.state.setup and pr_gate.py, until 4.5 and 4.2


TOML_HEADER = re.compile(r"^\s*(\[\[?)\s*([^\[\]]+?)\s*\]\]?\s*(?:#.*)?$")  # a [table] or [[array]] header


def toml_tables(text: str) -> dict[str, str]:
    """Each [table] header of a TOML file, its dotted parts unquoted, mapped to its body; the
    keys before the first header are under "". Arrays of tables ([[x]]) are skipped"""
    tables: dict[str, str] = {}
    name: str | None = ""
    body: list[str] = []
    for line in [*text.splitlines(), "[[end]]"]:
        header = TOML_HEADER.match(line)
        if header is None:
            body.append(line)
            continue
        if name is not None:
            tables[name] = "\n".join(body)
        body = []
        parts = [p.strip().strip("\"'") for p in header.group(2).split(".")]
        name = None if header.group(1) == "[[" else ".".join(parts)
    return tables


def toml_string(body: str, key: str) -> str | None:
    found = re.search(rf"^\s*[\"']?{re.escape(key)}[\"']?\s*=\s*(?:\"([^\"]*)\"|'([^']*)')", body, re.MULTILINE)
    return None if found is None else found.group(1) if found.group(1) is not None else found.group(2)


def blank(body: str) -> bool:
    """Only whitespace and comments"""
    return all(not line.strip() or line.strip().startswith("#") for line in body.splitlines())


def autonomy_string_310(text: str, policy: Path, name: str) -> str | None:
    """[autonomy] <name> on Python 3.10, a plain string key of a plain [autonomy] table, or
    None without it; any other form is refused rather than misread"""
    tables = toml_tables(text)
    if re.search(r"^\s*[\"']?autonomy[\"']?\s*[.=]", tables.get("", ""), re.MULTILINE):
        raise Refused(f"error: {policy}: can't read [autonomy] on Python 3.10: use 3.11+ or a plain [autonomy] table")
    found = None
    for line in tables.get("autonomy", "").splitlines():
        if not re.match(rf"^\s*[\"']?{name}[\"']?\s*=", line):
            continue
        key = re.match(rf"^\s*[\"']?{name}[\"']?\s*=\s*(?:\"([^\"]*)\"|'([^']*)')\s*(?:#.*)?$", line)
        if key is None or found is not None:
            raise Refused(f"error: {policy}: can't read [autonomy] {name} on Python 3.10: use 3.11+")
        found = key.group(1) if key.group(1) is not None else key.group(2)
    return found


def environments_310(text: str, policy: Path) -> list[Environment]:
    """The [environments.<name>] tables of the config, in order; an empty list without any"""
    unreadable = Refused(
        f"error: {policy}: can't read [environments] on Python 3.10: use 3.11+ or plain [environments.<name>] tables"
    )
    tables = toml_tables(text)
    if not blank(tables.get("environments", "")) or re.search(
        r"^\s*[\"']?environments[\"']?\s*[.=]", tables.get("", ""), re.MULTILINE
    ):
        raise unreadable
    found = []
    for name, body in tables.items():
        parts = name.split(".")
        if parts[0] != "environments" or len(parts) == 1:
            continue
        if len(parts) != 2:
            raise unreadable
        bake = re.search(r"^\s*[\"']?bake_minutes[\"']?\s*=\s*(\d+)\s*(?:#.*)?$", body, re.MULTILINE)
        if bake is None and re.search(r"^\s*[\"']?bake_minutes[\"']?\s*=", body, re.MULTILINE):
            raise unreadable
        found.append(Environment(parts[1], toml_string(body, "from") or None, int(bake.group(1)) if bake else 0))
    return found


def incident_label_310(text: str, policy: Path) -> str:
    """[operate] incident_label, or the default"""
    tables = toml_tables(text)
    if re.search(r"^\s*[\"']?operate[\"']?\s*[.=]", tables.get("", ""), re.MULTILINE):
        raise Refused(f"error: {policy}: can't read [operate] on Python 3.10: use 3.11+ or a plain [operate] table")
    body = tables.get("operate", "")
    label = toml_string(body, "incident_label")
    if label is None and re.search(r"^\s*[\"']?incident_label[\"']?\s*=", body, re.MULTILINE):
        raise Refused(f"error: {policy}: can't read [operate] incident_label on Python 3.10: use 3.11+")
    if label == "":
        raise Refused(f"error: {policy}: [operate] incident_label must be a non-empty string")
    return label or INCIDENT_LABEL


PRODUCT_HEADER = re.compile(r"^\s*\[+\s*[\"']?product\b")  # a line that opens a [product] header, well formed or not


def product_table_310(text: str, policy: Path) -> str | None:
    """The body of a plain [product] table on Python 3.10; None without one. Any other form
    of the table (an array of tables, a dotted key, a malformed header) is refused"""
    for line in text.splitlines():
        header = TOML_HEADER.match(line)
        if PRODUCT_HEADER.match(line) and (header is None or header.group(1) == "[["):
            # toml_tables skips an array of tables, which tomllib reads as no table: refused
            raise Refused(f"error: {policy}: can't read [product] on Python 3.10: a malformed header {line.strip()!r}")
    tables = toml_tables(text)
    if re.search(r"^\s*[\"']?product[\"']?\s*[.=]", tables.get("", ""), re.MULTILINE) or any(
        name.startswith("product.") for name in tables
    ):
        raise Refused(f"error: {policy}: can't read [product] on Python 3.10: use 3.11+ or a plain [product] table")
    return tables.get("product")
