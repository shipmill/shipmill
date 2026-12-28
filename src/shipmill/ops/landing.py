"""doctor's `landing` row (spec 054): whether the rules on the default branch, and on
release/<series> with a hotfix lane, refuse the pushes land makes, read with the person's gh"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.branch_rules import ref_matches
from shipmill.domain.release.caller import BOT_LAND, ENVIRONMENT, OWNER, SECRET, other_owner
from shipmill.domain.release.land_job import LOCAL_LAND, REFRESH
from shipmill.ops.required_contexts import RulesReader

ROW = "landing"
ACTIONS_ID = 15368  # the GitHub Actions integration, the workflow token's App
ACTIONS_BOT = "github-actions[bot]"
INTEGRATION = "Integration"  # a ruleset bypass actor that is an App
ALWAYS = "always"  # the bypass_mode that lets a push past the rules
# a ruleset's rule types that refuse land's push of an existing branch; `creation` refuses a new one
REFUSING = ("pull_request", "required_status_checks", "required_signatures", "required_deployments", "update")
CREATION = "creation"

ReadRuleset = Callable[[int], Mapping[str, Any]]  # a ruleset by id, each read once per run


@dataclass(frozen=True, slots=True)
class Identity:
    """Who pushes land's branches: the App under the opt-in, github-actions[bot] without it"""

    app_id: int
    name: str
    opted_in: bool


def across_owners(owner: str) -> str:
    """Why the App's key can't reach shipmill's land.yml from a repository of owner (#1967)"""
    return (
        f"this repository's owner {owner} isn't {OWNER}, and GitHub passes secrets: inherit only to a reusable"
        f" workflow in the caller's own organization or enterprise, so {SECRET} can't reach {BOT_LAND} and land"
        f" would push nothing; a repository of another owner lands as the App through the local land job,"
        f" {LOCAL_LAND}, which `{cli_command()} {REFRESH}` writes"
    )


def _bypasses(actors: Sequence[Mapping[str, Any]], app_id: int) -> str | None:
    """The bypass_mode the list gives the App, or None when it doesn't list it"""
    for actor in actors:
        if actor.get("actor_type") == INTEGRATION and actor.get("actor_id") == app_id:
            return str(actor.get("bypass_mode"))
    return None


def _apps(allowances: object) -> set[int]:
    """The App ids a classic protection's bypass allowances or push restrictions name"""
    if not isinstance(allowances, Mapping):
        return set()
    apps = allowances.get("apps")
    if not isinstance(apps, list):
        return set()
    return {a["id"] for a in apps if isinstance(a, Mapping) and isinstance(a.get("id"), int)}


def classic_apps(body: Mapping[str, Any]) -> set[int]:
    """The Apps a classic protection lets past its reviews or its push restrictions"""
    reviews = body.get("required_pull_request_reviews")
    allowed = reviews.get("bypass_pull_request_allowances") if isinstance(reviews, Mapping) else None
    return _apps(allowed) | _apps(body.get("restrictions"))


def classic_refusals(body: Mapping[str, Any], app_id: int) -> list[str]:
    """The parts of a classic protection that refuse a push by the App app_id: required reviews
    unless its pull request bypass allowances name it, required status checks, required
    signatures, and push restrictions unless they name it"""
    refusing = []
    reviews = body.get("required_pull_request_reviews")
    if isinstance(reviews, Mapping) and app_id not in _apps(reviews.get("bypass_pull_request_allowances")):
        refusing.append("required reviews")
    if isinstance(body.get("required_status_checks"), Mapping):
        refusing.append("required status checks")
    signatures = body.get("required_signatures")
    if isinstance(signatures, Mapping) and signatures.get("enabled") is True:
        refusing.append("required signatures")
    restrictions = body.get("restrictions")
    if isinstance(restrictions, Mapping) and app_id not in _apps(restrictions):
        refusing.append("push restrictions")
    return refusing


@dataclass(frozen=True, slots=True)
class Branch:
    name: str
    release: bool  # release/<series>, whose first hotfix creates it


@dataclass(frozen=True, slots=True)
class Landing:
    """What the row checks: the branches land pushes, the next release tag's ref, and the
    release workflow's opt-in with the App the config lands as, [release] app_id or [agents]
    app_id (spec 172)"""

    repo: str | None
    default_branch: str
    branches: tuple[Branch, ...]
    next_tag: str
    environment: str | None  # the release workflow's land-environment, the opt-in
    app_id: int | None
    bot_land: bool  # the opt-in is on a job that calls shipmill's own land.yml, not a local copy
    # the land job calls the local land job: land_job.copy_check's (status, detail) (spec 121)
    copy: tuple[str, str] | None = None
    release_app: bool = False  # app_id is [release] app_id
    # [agents] app_id when [release] app_id is set and another: the App whose bypass is left over
    agents_app: int | None = None

    @property
    def setting(self) -> str:
        """The key a fix names for the App to land as"""
        return "[release] app_id" if self.release_app else "[agents] app_id"


def _fix(landing: Landing, who: Identity, ruleset: str | None) -> str:
    ruleset_cmd = f"`{cli_command()} ruleset`"
    if who.opted_in:
        if ruleset is None:
            return (
                f"fix: replace the classic protection with a ruleset that lists the App {who.app_id} as a bypass"
                f" actor; {ruleset_cmd} prints one"
            )
        return (
            f"fix: add the App {who.app_id} to {ruleset}'s bypass list as an {INTEGRATION} actor with"
            f" bypass_mode {ALWAYS}"
        )
    if other_owner(landing.repo) is not None:  # S-121-9: the local land job is its way to the App
        return (
            f"fix: land as the App: install an App, set {landing.setting} in .github/shipmill.toml, run"
            f" `{cli_command()} {REFRESH}`, which writes the local land job {LOCAL_LAND} and the land job calling"
            f" it, create the environment {ENVIRONMENT} limited to {landing.default_branch} with the App's private"
            f" key as its secret {SECRET}, and add the App to the bypass list; {ruleset_cmd} prints the ruleset"
        )
    return (
        f"fix: land as the App: install an App, set {landing.setting} in .github/shipmill.toml, create the environment"
        f" {ENVIRONMENT} limited to {landing.default_branch} with the App's private key as its secret {SECRET},"
        f" add `land-environment: {ENVIRONMENT}` to the land job in .github/workflows/release.yml, and add the App"
        f" to the bypass list; {ruleset_cmd} prints the ruleset"
    )


def landing_checks(landing: Landing, reader: RulesReader | None) -> list[tuple[str, str]]:
    """The row's (status, detail) pairs (spec 054): per branch, a PASS when no rule refuses
    land's push or the landing identity bypasses each, a FAIL per ruleset or classic
    protection that refuses it, a WARN per read that failed; a WARN for an active tag ruleset
    matching the next release tag that doesn't bypass github-actions[bot]; a WARN per ruleset or
    classic protection that still names the agents' App beside a release App (S-172-10). A FAIL
    alone when the release workflow opts in and the config names no App to land as, or when it opts in on a job
    calling shipmill's land.yml from a repository of another owner (#1967). reader None: no gh"""
    if landing.environment is not None and landing.app_id is None:
        detail = (
            f"the land job in .github/workflows/release.yml sets land-environment: {landing.environment}, so land"
            " pushes as the App, but the config sets no [agents] app_id and no [release] app_id: set one in"
            " .github/shipmill.toml to the App's id, or drop land-environment"
        )
        return [("FAIL", detail)]
    owner = other_owner(landing.repo)
    if landing.environment is not None and landing.bot_land and owner is not None:
        detail = (
            f"the land job in .github/workflows/release.yml sets land-environment: {landing.environment} and calls"
            f" {BOT_LAND}, but {across_owners(owner)}: run that command, which also points the land job at the local"
            " land job, or drop land-environment and secrets: inherit from that job, so"
            " land pushes with the workflow token"
        )
        return [("FAIL", detail)]
    # S-121-7, S-121-8: the local land job's copy before the branch rules; a FAIL stops the row
    head = [] if landing.copy is None else [landing.copy]
    if landing.copy is not None and landing.copy[0] == "FAIL":
        return head
    unread = "landing may be refused"
    if reader is None:
        return [*head, ("WARN", f"can't read the branch rules and their bypass lists: gh isn't installed; {unread}")]
    if landing.repo is None:
        return [*head, ("WARN", f"can't read the branch rules: this checkout's origin isn't a GitHub repo; {unread}")]
    repo = landing.repo
    if landing.environment is not None and landing.app_id is not None:
        who = Identity(landing.app_id, f"the App {landing.app_id}", True)
    else:
        who = Identity(ACTIONS_ID, ACTIONS_BOT, False)
    rows: list[tuple[str, str]] = list(head)
    rulesets: dict[int, Mapping[str, Any]] = {}

    def ruleset(ruleset_id: int) -> Mapping[str, Any]:
        if ruleset_id not in rulesets:
            rulesets[ruleset_id] = reader.ruleset(repo, ruleset_id)
        return rulesets[ruleset_id]

    still: dict[str, list[str]] = {}  # what names the agents' App -> the branches it covers
    for branch in landing.branches:
        rows.extend(_branch(landing, branch, who, reader, ruleset, still))
    rows.extend(_left_over(landing, still))
    rows.extend(_tags(landing, reader, ruleset))
    return rows


def _left_over(landing: Landing, still: Mapping[str, Sequence[str]]) -> list[tuple[str, str]]:
    """S-172-10: a WARN per ruleset or classic protection that lets the agents' App past, though
    releases land as an App of their own"""
    return [
        (
            "WARN",
            f"{', '.join(branches)}: {label} still lets the agents' App {landing.agents_app} past, though"
            f" [release] app_id names the App {landing.app_id} for releases; fix: once a release has"
            f" landed as the App {landing.app_id}, take the App {landing.agents_app} off that list",
        )
        for label, branches in still.items()
    ]


def _branch(
    landing: Landing,
    branch: Branch,
    who: Identity,
    reader: RulesReader,
    ruleset: ReadRuleset,
    still: dict[str, list[str]],
) -> list[tuple[str, str]]:
    """The branch's rows; what names the agents' App beside a release App goes to still"""
    repo, name = landing.repo or "", branch.name
    unread = "landing may be refused there"
    warns: list[tuple[str, str]] = []
    fails: list[tuple[str, str]] = []
    passed: list[str] = []
    try:
        classic = reader.protection(repo, name)
    except ShipmillError as exc:
        warns.append(("WARN", f"can't read {name}'s classic protection: {exc}; {unread}"))
        classic = None
    try:
        rules = reader.branch_rules(repo, name)
    except ShipmillError as exc:
        warns.append(("WARN", f"can't read {name}'s rules: {exc}; {unread}"))
        rules = []
    refusing = REFUSING + ((CREATION,) if branch.release and classic is not None and not classic.exists else ())
    by_ruleset: dict[int, list[str]] = {}
    for rule in rules:
        kind, ruleset_id = rule.get("type"), rule.get("ruleset_id")
        if kind in refusing and isinstance(ruleset_id, int) and kind not in by_ruleset.setdefault(ruleset_id, []):
            by_ruleset[ruleset_id].append(str(kind))
    for ruleset_id, kinds in sorted(by_ruleset.items()):
        try:
            found = ruleset(ruleset_id)
        except ShipmillError as exc:
            warns.append(("WARN", f"can't read the bypass list of ruleset {ruleset_id} on {name}: {exc}; {unread}"))
            continue
        label = f"ruleset {found.get('name', ruleset_id)!r} ({ruleset_id})"
        actors = found.get("bypass_actors")
        if not isinstance(actors, list):
            detail = (
                f"can't read {label}'s bypass list on {name}: GitHub's answer has none (a login without admin);"
                f" {unread}"
            )
            warns.append(("WARN", detail))
            continue
        if landing.agents_app is not None and _bypasses(actors, landing.agents_app) is not None:
            still.setdefault(label, []).append(name)
        mode = _bypasses(actors, who.app_id)
        if mode == ALWAYS:
            passed.append(label)
            continue
        listed = "" if mode is None else f" (it lists {who.name} with bypass_mode {mode})"
        detail = (
            f"{name}: {label} has the rules {', '.join(kinds)}, and its bypass list doesn't name {who.name} with"
            f" bypass_mode {ALWAYS}{listed}, so land's push is refused; {_fix(landing, who, label)}"
        )
        fails.append(("FAIL", detail))
    if classic is not None and classic.body is not None:
        if landing.agents_app is not None and landing.agents_app in classic_apps(classic.body):
            still.setdefault("classic branch protection", []).append(name)
        parts = classic_refusals(classic.body, who.app_id)
        if parts:
            detail = (
                f"{name}: classic branch protection has {', '.join(parts)}, which refuse {who.name}'s push;"
                f" {_fix(landing, who, None)}"
            )
            fails.append(("FAIL", detail))
        elif any(isinstance(classic.body.get(k), Mapping) for k in ("required_pull_request_reviews", "restrictions")):
            passed.append("classic branch protection")  # its allowances name the identity
    if fails or warns:
        return fails + warns
    if not passed:
        return [("PASS", f"{name} has no rule that refuses landing's push")]
    return [("PASS", f"{name}: {who.name} bypasses every rule that refuses landing's push, in {', '.join(passed)}")]


def _tags(landing: Landing, reader: RulesReader, ruleset: ReadRuleset) -> list[tuple[str, str]]:
    """S-054-16: a WARN per active tag ruleset whose include matches the next release tag and
    whose bypass list doesn't name the GitHub Actions integration with bypass_mode always"""
    repo, ref = landing.repo or "", f"refs/tags/{landing.next_tag}"
    try:
        listed = reader.rulesets(repo)
    except ShipmillError as exc:
        return [("WARN", f"can't read the tag rulesets: {exc}; the tag push may be refused")]
    rows = []
    for item in listed:
        ruleset_id = item.get("id")
        if item.get("target") != "tag" or item.get("enforcement") != "active" or not isinstance(ruleset_id, int):
            continue
        try:
            found = ruleset(ruleset_id)
        except ShipmillError as exc:
            rows.append(("WARN", f"can't read tag ruleset {ruleset_id}: {exc}; the tag push may be refused"))
            continue
        label = f"tag ruleset {found.get('name', ruleset_id)!r} ({ruleset_id})"
        conditions = found.get("conditions")
        names = conditions.get("ref_name") if isinstance(conditions, Mapping) else None
        include = names.get("include", []) if isinstance(names, Mapping) else []
        exclude = names.get("exclude", []) if isinstance(names, Mapping) else []
        if not any(ref_matches(str(p), ref) for p in include) or any(ref_matches(str(p), ref) for p in exclude):
            continue
        actors = found.get("bypass_actors")
        if not isinstance(actors, list):
            detail = (
                f"can't read {label}'s bypass list: GitHub's answer has none (a login without admin), and it"
                f" matches {ref}, so the tag push may be refused"
            )
            rows.append(("WARN", detail))
            continue
        if _bypasses(actors, ACTIONS_ID) == ALWAYS:
            continue
        detail = (
            f"{label} matches {ref} and its bypass list doesn't name {ACTIONS_BOT}, which pushes the release tag,"
            f" so the tag push may be refused; add the GitHub Actions integration ({ACTIONS_ID}) to its bypass"
            f" list with bypass_mode {ALWAYS}, or narrow its include"
        )
        rows.append(("WARN", detail))
    return rows
