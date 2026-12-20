"""The config file, .github/shipmill.toml, and the strict reader every section parser uses:
one file, one section per layer (D-4)"""

import json
import math
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from typing import Any

from shipmill import label_registry, requires
from shipmill.errors import ReleaseError

CONFIG_PATH = Path(requires.FILE)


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


def loads(text: str, where: str) -> Mapping[str, Any]:
    """text's TOML; a syntax error names where it was read from. Its requires is checked
    first (spec 031): a CLI too old for the config says so before any reader of a section
    refuses a key it doesn't know"""
    raw = _parse(text, where)
    requires.check(raw)
    return raw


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


_BRANCH_FORBIDDEN = frozenset("~^:?*[\\ ")


def branch_name(value: str, where: str) -> str:
    """value when git's branch-name rules (`git check-ref-format --branch`) accept it, else a
    ReleaseError naming the key `branch` and where it was read: a configured branch reaches git,
    and one starting with - would read as an option (#889). Checked here, with no git call"""
    if why := _branch_refusal(value):
        raise ReleaseError(f"{where}: branch must be a git branch name, got {value!r}: {why}")
    return value


def _branch_refusal(name: str) -> str | None:
    if not name:
        return "it is empty"
    if name.startswith("-"):
        return "it starts with -"
    if name in {"@", "HEAD"}:
        return f"it is {name}"
    if bad := sorted({c for c in name if c in _BRANCH_FORBIDDEN or ord(c) < 32 or ord(c) == 127}):
        return f"it holds {''.join(bad)!r}"
    for part in ("..", "@{", "//"):
        if part in name:
            return f"it holds {part}"
    if name.startswith("/") or name.endswith("/"):
        return "it starts or ends with /"
    if name.endswith("."):
        return "it ends with ."
    for component in name.split("/"):
        if component.startswith("."):
            return "a component starts with ."
        if component.endswith(".lock"):
            return "a component ends with .lock"
    return None


def _parse(text: str, where: str) -> Mapping[str, Any]:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ReleaseError(f"{where}: {exc}") from None


class Table:
    """A TOML table read strictly: unknown keys and wrong types fail with the key's path"""

    def __init__(self, raw: Mapping[str, Any], where: str) -> None:
        self.raw = raw
        self.where = where

    def keys(self) -> list[str]:
        return list(self.raw)

    def allow(self, *keys: str) -> None:
        """Refuse keys outside these; a StrEnum's members name their plain values (#59)"""
        names = sorted(str(k) for k in keys)
        if unknown := sorted(set(self.raw) - set(names)):
            raise ReleaseError(f"{self.where}: unknown keys {unknown}; allowed: {names}")

    def _get(self, key: str, default: object, kind: type | tuple[type, ...], label: str) -> Any:
        if key not in self.raw:
            if default is _REQUIRED:
                raise ReleaseError(f"{self.where}: {key} is required")
            return default
        value = self.raw[key]
        if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
            raise ReleaseError(f"{self.where}: {key} must be {label}, got {value!r}")
        return value

    def string(self, key: str, default: object = None) -> str:
        value: str = self._get(key, _REQUIRED if default is None else default, str, "a string")
        return value

    def boolean(self, key: str, default: bool) -> bool:
        value: bool = self._get(key, default, bool, "true or false")
        return value

    def integer(self, key: str, default: int | None, low: int, high: int | None) -> int | None:
        """high None: no upper bound"""
        value: int | None = self._get(key, default, int, "an integer")
        if value is not None and high is None and value < low:
            raise ReleaseError(f"{self.where}: {key} must be {low} or more, got {value}")
        if value is not None and high is not None and not low <= value <= high:
            raise ReleaseError(f"{self.where}: {key} must be in {low}..{high}, got {value}")
        return value

    def number(self, key: str, default: float) -> float:
        """A finite integer or float, never true or false, nan, or inf"""
        value = self._get(key, default, (int, float), "a number")
        if isinstance(value, bool) or not math.isfinite(value):
            raise ReleaseError(f"{self.where}: {key} must be a number, got {value!r}")
        return float(value)

    def strings(self, key: str, default: tuple[str, ...] | None = None) -> tuple[str, ...]:
        value = self._get(key, _REQUIRED if default is None else default, (list, tuple), "a list of strings")
        if not all(isinstance(v, str) and v for v in value):
            raise ReleaseError(f"{self.where}: {key} must be a list of non-empty strings")
        return tuple(value)

    def enum[E: StrEnum](self, key: str, kind: type[E], default: E | None = None) -> E:
        """default None: the key is required"""
        value = self.string(key) if default is None else self.string(key, default=default.value)
        try:
            return kind(value)
        except ValueError:
            raise ReleaseError(f"{self.where}: {key} must be one of {[e.value for e in kind]}, got {value!r}") from None

    def enums[E: StrEnum](self, key: str, kind: type[E], default: tuple[E, ...]) -> tuple[E, ...]:
        values = self.strings(key, default=tuple(default))
        try:
            return tuple(kind(v) for v in values)
        except ValueError:
            raise ReleaseError(f"{self.where}: {key} holds values outside {[e.value for e in kind]}") from None

    def table(self, key: str, optional: bool = False) -> Table:
        value = self._get(key, {} if optional else _REQUIRED, dict, "a table")
        return Table(value, f"{self.where} [{key}]")

    def tables(self, key: str) -> list[Table]:
        value = self._get(key, [], list, "an array of tables")
        if not all(isinstance(v, dict) for v in value):
            raise ReleaseError(f"{self.where}: {key} must be an array of tables, [[{key}]]")
        return [Table(v, f"{self.where} [[{key}]][{i}]") for i, v in enumerate(value)]


_REQUIRED = object()


class Series(StrEnum):
    """A series the drift report reads (spec 078)"""

    CI_PASS_RATE = "ci_pass_rate"
    FLAKY_RERUNS = "flaky_reruns"
    REVIEW_TIME = "review_time"
    LEAD_TIME = "lead_time"


# [trends]'s defaults (spec 078)
BUCKET_DAYS = 7
BASELINE = 8
LOG_SIGMA = 1.0
REPORT_SIGMA = 2.0


@dataclass(frozen=True, slots=True)
class TrendsConfig:
    """The [trends] section: the series trends.py compares, the bucket and baseline sizes, and
    the bands in sample standard deviations (spec 078). Off without the section"""

    series: tuple[Series, ...]
    bucket_days: int = BUCKET_DAYS
    baseline: int = BASELINE  # the buckets before the newest one
    log_sigma: float = LOG_SIGMA
    report_sigma: float = REPORT_SIGMA

    @classmethod
    def parse(cls, t: Table) -> TrendsConfig:
        t.allow("series", "bucket_days", "baseline", "log_sigma", "report_sigma")
        names = t.strings("series")
        allowed = [s.value for s in Series]
        if not names:
            raise ReleaseError(f"{t.where}: series must name at least one of {allowed}")
        if unknown := sorted(set(names) - set(allowed)):
            raise ReleaseError(f"{t.where}: series holds {unknown}, outside {allowed}")
        if len(set(names)) != len(names):
            raise ReleaseError(f"{t.where}: series names a series twice")
        bucket_days = t.integer("bucket_days", default=BUCKET_DAYS, low=1, high=None)
        baseline = t.integer("baseline", default=BASELINE, low=4, high=None)
        assert bucket_days is not None and baseline is not None  # defaults were given
        log_sigma = t.number("log_sigma", default=LOG_SIGMA)
        if log_sigma <= 0:
            raise ReleaseError(f"{t.where}: log_sigma must be above 0, got {log_sigma}")
        report_sigma = t.number("report_sigma", default=REPORT_SIGMA)
        if report_sigma < log_sigma:
            raise ReleaseError(f"{t.where}: report_sigma must be at least log_sigma ({log_sigma}), got {report_sigma}")
        return cls(tuple(Series(n) for n in names), bucket_days, baseline, log_sigma, report_sigma)

    def __str__(self) -> str:
        days = "1 day" if self.bucket_days == 1 else f"{self.bucket_days} days"
        return (
            f"series {', '.join(self.series)}; buckets of {days} against the {self.baseline} before;"
            f" log at {self.log_sigma:g}σ, report at {self.report_sigma:g}σ"
        )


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
