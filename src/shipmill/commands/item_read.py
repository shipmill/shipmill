"""An item's graph read through the item cache, which `items show` and the writes that depend on holds share:
the adapters the answer (`ops/item_answer.py`) reads through, the cache with GitHub's reads behind it, the triage
rules set by the checkout's settings, the gate's record and the verdict's key. No command itself.

`live` is the same graph read live, for `claim N --build` and `progress N --holds` (spec 161 section 10, D-217).
Both callers hand in the settings they read"""

import contextlib
import datetime as dt
import functools
import json
import os
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Self

from shipmill import policy
from shipmill.domain import author as author_rules
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.claim import Claim
from shipmill.domain.grammar import STABLE_TAG
from shipmill.domain.items import label
from shipmill.domain.items.goal import DirectionReads
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.item_rules import RuleReads, TriageRules
from shipmill.domain.items.listing import Listing
from shipmill.domain.items.repo_reads import Answer
from shipmill.domain.items.source import AS_IS, Known
from shipmill.domain.items.stacked import OpenHeads, listing_heads
from shipmill.domain.items.state import Derivation, Rules
from shipmill.domain.items.verdict import BaseHead
from shipmill.domain.reference import ItemRef
from shipmill.forge import gh_call
from shipmill.forge.graphql_pages import Runner, gh_graphql
from shipmill.forge.item_list import GraphQL, branch_head, checkout_graphql
from shipmill.forge.permission import RepoPermission
from shipmill.forge.plan_reads import read_plan_state
from shipmill.forge.reads import GitHubDirection, GitHubReads
from shipmill.forge.repo_gh import RepoGh
from shipmill.forge.repo_reads import Execute, GitHubRepoReads
from shipmill.forge.work_reads import LiveWork
from shipmill.host import checkout
from shipmill.host.disk import mounts
from shipmill.host.git import Git
from shipmill.host.installed import source_checkout
from shipmill.host.origin_head import kept_folder
from shipmill.host.plugin_pin import verdict_rules
from shipmill.ops import status_items
from shipmill.ops.item_answer import (
    Answered,
    ItemStore,
    Limits,
    StartOf,
    VerdictInputs,
    answered,
    direction_of,
    held_of,
    no_start,
)
from shipmill.policy import role_table
from shipmill.policy.agents import CACHE_DAYS, RolesConfig
from shipmill.policy.autonomy import Autonomy
from shipmill.policy.direction import DIRECTION, GoalForm
from shipmill.policy.land_window import LandWindow
from shipmill.policy.land_window import read as land_window
from shipmill.policy.roles import GATE_MAINTAINER, resolve
from shipmill.policy.table import CONFIG_PATH, Table, loads
from shipmill.policy.triage_settings import TriageSettings
from shipmill.store.answers import ANSWER_AGE, KeptRepoReads, StoredReads
from shipmill.store.cache import Cache, Mode, NoReads, Reads
from shipmill.store.gate_records import gate_record
from shipmill.store.gates import app_login

LIVE = dt.timedelta(0)
GRAPHQL: Runner = functools.partial(gh_graphql, run=gh_call.run)
"""The rules' and a goal's GraphQL reads, at the priority of a read someone waits for (spec 114)"""

RETRY_HOURS = 24
"""[agents] retry_hours for a checkout without [agents]"""


@dataclass(frozen=True, slots=True)
class ReadSettings:
    """What an item's graph reads of the checkout's settings: the start predicate's limits, the
    App, the roles, the triage rules' hours and settings, and the configured land level (None without
    [agents], which leaves a pull request's row unread). A checkout without a config has the defaults"""

    limits: Limits = Limits()
    app_id: int | None = None
    roles: RolesConfig = RolesConfig()
    retry_hours: int = RETRY_HOURS
    cache_days: int = CACHE_DAYS
    land: Autonomy | None = None
    triage: TriageSettings = TriageSettings()

    @classmethod
    def of(cls, settings: policy.Settings) -> Self:
        agents, triage = settings.agents, TriageSettings.of(settings)
        if agents is None:
            return cls(triage=triage)
        return cls(
            limits=Limits(agents.wip, agents.questions),
            app_id=agents.app_id,
            roles=agents.roles,
            retry_hours=agents.retry_hours,
            cache_days=agents.cache_days,
            land=settings.autonomy.land,
            triage=triage,
        )

    @classmethod
    def read(cls, top: Path) -> Self:
        """The config at origin/HEAD, read once and strictly (spec 169 section 4)"""
        settings = checkout.landed_settings(top)
        return cls() if settings is None else cls.of(settings)


type Login = Callable[[], str | None]
type ReadsOf = Callable[[Path, Login], Reads]
"""The checkout, and the App's login once the rules are set with it (D-62), to GitHub's reads"""
type RulesOf = Callable[[ReadSettings, Path, str, Cache, bool], Rules]
"""The settings, the checkout, the repo, the item cache and whether every read is live, to the rules"""
type LoginOf = Callable[[ReadSettings, Path, str, Cache, bool], str | None]


@dataclass(frozen=True, slots=True)
class Host:
    """The host the rules are set on: its gh login read in a checkout, the maintainer the gate
    names (#1314), the App's login by its id and key, and the user's home, which holds the key"""

    login: Callable[[Path], str]
    maintainer: str
    app_login: Callable[[int, Path], str]
    home: Path

    @classmethod
    def now(cls) -> Self:
        from shipmill.forge.app_api import UrllibApi
        from shipmill.forge.app_installation import app_login as login_of
        from shipmill.host.app_key import Openssl

        return cls(
            lambda top: RepoGh(top).login(),
            os.environ.get(GATE_MAINTAINER, ""),
            login_of(Openssl(), UrllibApi()),
            Path.home(),
        )


@dataclass(frozen=True, slots=True)
class GoalReads:
    """What `items show G-n` reads past the item cache's rows: the direction (S-161-28), and the
    release tags and the App's goal reviews through `run`"""

    direction: DirectionReads
    run: Runner = GRAPHQL


def github_reads(top: Path, bot_login: Login) -> Reads:
    """The item cache's reads of GitHub, the App's own texts judged by its login (D-62, #2960)"""
    return GitHubReads(checkout_graphql(top), bot_login=bot_login)


def github_goals(top: Path) -> GoalReads:
    return GoalReads(GitHubDirection(checkout_graphql(top)))


def no_permission(repo: str) -> author_rules.Permission:
    """No permission read for repo: an association alone decides, as before D-223"""
    return author_rules.unread


def start_of(rules: Rules) -> StartOf:
    """Spec 161 section 1: the start record of an open issue by the rules the graph derives with,
    over one derivation whose repo contexts it reads once, kept as long as the graph's build
    keeps what this gives it (#3192, #3430); rules of another kind give none, so no issue is a
    candidate"""
    if not isinstance(rules, TriageRules):
        return no_start
    triage = rules

    def starts(derivation: Derivation) -> Callable[[ItemFacts], Mapping[str, object] | None]:
        reader = triage.reader(derivation.known, derivation.now)
        return lambda facts: triage.start(facts, derivation, reader)

    return starts


@dataclass(frozen=True, slots=True)
class Sources:
    """What an item's graph is read through: GitHub's reads, the rules, the clock, a GraphQL read
    of a branch's head, the App's login while the rules are being set (#3172), each issue's start
    record, a goal's reads and the repo's permission read (D-223)"""

    reads: ReadsOf
    rules_of: RulesOf
    clock: Callable[[], dt.datetime]
    graphql_of: Callable[[Path], GraphQL] = checkout_graphql
    login_of: LoginOf | None = None
    start_of: Callable[[Rules], StartOf] = start_of
    goals_of: Callable[[Path], GoalReads] = github_goals
    permission_of: Callable[[str], author_rules.Permission] = no_permission

    @classmethod
    def of(cls, host: Host, clock: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC)) -> Self:
        """GitHub itself, and this shipmill's triage rules set on the host"""
        login_of = app_login_of(host)
        return cls(github_reads, triage_rules(host, login_of), clock, login_of=login_of, permission_of=RepoPermission)


def app_login_of(host: Host) -> LoginOf:
    """#3172: the App bot's login the rules are set with, the App's answer served from the cache's
    answers as the rules' other reads are, none kept when every read is live; read apart from the
    rules, so the list read the rules' hold read runs has its login before the rules are set"""

    def login_of(settings: ReadSettings, top: Path, repo: str, cache: Cache, fresh: bool) -> str | None:
        def bot_login(app_id: int, key: Path) -> str | None:
            live = GitHubRepoReads(app=lambda: host.app_login(app_id, key))
            try:
                return KeptRepoReads(cache, live, app_id).app(max_age=LIVE if fresh else AS_IS)
            except ShipmillError as exc:  # its questions then read unanswered, as status says
                unknown = f"shipmill: the App's bot login is unknown, so its questions read unanswered: {exc}"
                print(unknown, file=sys.stderr)
                return None

        return app_login(repo, settings.app_id, host.home, sys.platform, bot_login)

    return login_of


def checkout_app_login(top: Path, app_id: int, repo: str | None, host: Host | None = None) -> str | None:
    """#3960: the App bot's login `script pr-gate` reads the agents' pull requests by when it runs without
    --bot-login, as app_login_of reads it: from the checkout's item cache's answers at any age, so only a run
    with none kept reads GitHub, and live where the cache can't open. repo defaults to the checkout's origin.
    None where it can't be read: no repo, no key on this host, or the App unreachable, with nothing printed,
    since the command refuses that None itself and `--json` writes nothing to stderr (S-154-7)"""
    repo = repo or checkout.origin(top)
    if repo is None:
        return None
    host = host or Host.now()
    folder = kept_folder(top)
    try:
        cache = None if folder is None else Cache(folder, NoReads(), listed_mounts=mounts())
    except ShipmillError, OSError:
        cache = None
    try:
        kept = cache if cache is not None and cache.mode is not Mode.NONE else None

        def read(app: int, key: Path) -> str | None:
            try:
                if kept is None:
                    return host.app_login(app, key)
                live = GitHubRepoReads(app=lambda: host.app_login(app, key))
                return KeptRepoReads(kept, live, app).app(max_age=AS_IS)
            except ShipmillError:
                return None

        return app_login(repo, app_id, host.home, sys.platform, read)
    finally:
        if cache is not None:
            cache.close()


def checkout_direction(top: Path) -> Answer:
    """#3096: the ids of the checkout's own direction at its default branch, each goal with its
    state, as `product show --json` names them, for the rules to read a verdict's goals by. Never
    kept: a read of the checkout (D-196)"""
    git, name = Git(top), "origin/HEAD"
    if not git.ok("rev-parse", "--verify", "-q", f"{name}^{{commit}}"):
        raise ShipmillError(f"the direction of {top} can't be read: git can't resolve {name} to a commit")
    commit = git.sha(name)
    found = direction_of(str(top), lambda path: git.show(commit, path))
    if found is None:
        raise ShipmillError(f"{top} has no {DIRECTION} at {name} ({commit[:12]}), so its direction can't be read")
    ends = {str(goal.id): goal.form.end if isinstance(goal.form, GoalForm) else None for goal in found.goals}
    return {
        "goals": [{"id": ident, "state": None if end is None else end.state} for ident, end in ends.items()],
        "non_goals": [{"id": str(item.id)} for item in found.non_goals],
    }


def held_live(execute: Execute, repo: str) -> bool:
    """Whether a shipmill-hold issue is open in repo (D-15), which lowers the land level a pull
    request's waiting row reads, as the gate's walk reads it; read live (spec 161 section 3)"""
    cmd = ["gh", "issue", "list", "-R", repo, "--label", label.HOLD, "--state", "open", "--json", "number"]
    proc = execute(cmd)
    if proc.returncode != 0:
        raise ShipmillError(f"the hold read of {repo} failed: {' '.join(proc.stderr.split())}")
    found = json.loads(proc.stdout)
    if not isinstance(found, list):
        raise ShipmillError(f"the hold read of {repo} gave no list: {proc.stdout[:80]!r}")
    return bool(found)


def triage_rules(
    host: Host,
    login_of: LoginOf | None = None,
    execute: Execute = gh_call.run,
    run: Runner = GRAPHQL,
    direction: Callable[[Path], Answer] = checkout_direction,
) -> RulesOf:
    """Spec 158, #2924: the rules the graph derives with, this version's triage rules over facts,
    set as the triage read is: the resolved roles, the App bot's login when its key is on this
    host, and the settings' days, hours, home, land level and self-found date. D-196, D-211: the
    rules' repo reads and the two logins go through the cache's answers, served as they are and
    none of them when every read is live (#2913); the direction is read in the checkout (#3096)"""
    login_of = login_of or app_login_of(host)

    def rules_of(settings: ReadSettings, top: Path, repo: str, cache: Cache, fresh: bool) -> Rules:
        max_age = LIVE if fresh else AS_IS
        live = GitHubRepoReads(run, execute, lambda: direction(top), lambda: host.login(top))
        reads = KeptRepoReads(cache, live)
        resolved = resolve(settings.roles, lambda: reads.viewer(max_age=max_age), host.maintainer)
        try:
            table = role_table.table((str(r.name), [str(f) for f in r.fillers]) for r in resolved)
        except ShipmillError as error:
            raise ShipmillError(f"the triage rules' roles: {error}") from error
        bot = login_of(settings, top, repo, cache, fresh)
        setup = settings.triage.setup(repo, bot, table)
        land = settings.land
        if land is not None:
            # D-211: the hold read is live under --fresh, else the kept listing's hold issues
            held = held_live(execute, repo) if fresh else bool(held_of(cache.listing(repo, AS_IS)))
            land = Autonomy.PROPOSE if held and land is Autonomy.ACT else land
        answers = RuleReads(
            reads,
            # spec 165: accepted work's reads
            LiveWork(StoredReads(cache, max_age).through(run), read_plan_state, sys.stderr.write),
            lambda tag: STABLE_TAG.match(tag) is not None,
            (top / DIRECTION).is_file(),
            max_age,
            checkout.TagDiffs(top),
        )
        return TriageRules(
            setup, answers, dt.timedelta(hours=settings.retry_hours), None if land is None else land.value
        )

    return rules_of


class Unkept(ShipmillError):
    """#4040: a read the item cache keeps no answer of, which status doesn't make"""


class KeptOnly:
    """#4040 (S-009-69): `domain.RepoReads` for rules that read only what the item cache keeps, as `status` derives
    with them: each read of GitHub refuses, so `KeptRepoReads` over it serves a kept answer and makes no call. The
    direction is the checkout's, a git read, as `items show` reads it"""

    def __init__(self, direction: Callable[[], Answer]) -> None:
        self._direction = direction

    @staticmethod
    def _unkept(what: str) -> ShipmillError:
        return Unkept(f"the item cache keeps no answer for {what}, and status reads none from GitHub")

    def tags(self, repo: str, before: str | None = None, *, max_age: dt.timedelta) -> Answer:
        raise self._unkept(f"{repo}'s tags")

    def compare(self, repo: str, base: str, head: str, *, max_age: dt.timedelta) -> tuple[str, ...] | None:
        raise self._unkept(f"{repo}'s files between {base} and {head}")

    def direction_history(self, repo: str, *, max_age: dt.timedelta) -> tuple[dt.datetime, str] | None:
        raise self._unkept(f"{repo}'s direction history")

    def decided(self, repo: str, now: dt.datetime, *, max_age: dt.timedelta) -> Sequence[Answer]:
        raise self._unkept(f"{repo}'s decided pull requests")

    def direction(self, repo: str, *, max_age: dt.timedelta) -> Answer | None:
        return self._direction()

    def viewer(self, *, max_age: dt.timedelta) -> str:
        raise self._unkept("the host's login")

    def app(self, *, max_age: dt.timedelta) -> str | None:
        raise self._unkept("the App's login")


def unkept_query(query: str, variables: dict[str, str | int]) -> dict[str, Any]:
    """#4040: the GraphQL read of rules that read only what the item cache keeps, which refuses"""
    raise Unkept("the item cache keeps no answer for this read, and status reads none from GitHub")


class KeptWork(LiveWork):
    """#4040: `LiveWork` over reads that serve only what the item cache keeps. A plan it keeps no answer of refuses, as
    a spec's read does, where `LiveWork` says so and reads the issue held: `items show` reads that plan from GitHub, so
    status places no item by a read it didn't make (S-009-66)"""

    def plan_state(self, repo: str, number: int, maintainers: frozenset[str]) -> str | None:
        try:
            return self.plan(self.run, repo, number, maintainers)
        except Unkept:
            raise
        except ShipmillError:
            return super().plan_state(repo, number, maintainers)


def kept_rules(
    settings: ReadSettings,
    top: Path,
    repo: str,
    cache: Cache,
    bot: str | None,
    roles: Sequence[str],
    listing: Listing,
    say: Callable[[str], object],
    direction: Callable[[Path], Answer] = checkout_direction,
) -> TriageRules:
    """#4040: the rules `triage_rules` sets for `items show`, from the same settings, with the roles (as `--role`
    flags) and App login `status` reads by, the kept listing's holds and its open pull requests' heads (#4035), over
    reads that serve only what the item cache keeps (`KeptOnly`). The merge gate's review read, which reads GitHub,
    isn't asked (`status_facts.reviewed_place`)"""
    table = role_table.parsed(list(roles)) if roles else None
    land = settings.land
    if land is Autonomy.ACT and held_of(listing):  # D-15, as the kept listing's hold issues say
        land = Autonomy.PROPOSE
    answers = RuleReads(
        KeptRepoReads(cache, KeptOnly(lambda: direction(top))),
        KeptWork(StoredReads(cache, AS_IS).through(unkept_query), read_plan_state, say),
        lambda tag: STABLE_TAG.match(tag) is not None,
        (top / DIRECTION).is_file(),
        AS_IS,
        checkout.TagDiffs(top),
    )
    rules = TriageRules(
        settings.triage.setup(repo, bot, table),
        answers,
        dt.timedelta(hours=settings.retry_hours),
        None if land is None else land.value,
    )
    heads = listing_heads(listing)
    return rules.stacked_by(lambda of: heads if of.casefold() == repo.casefold() else OpenHeads())


def cached_readings(
    folder: Path,
    top: Path,
    repo: str,
    listing: Listing,
    bot: str | None,
    settings: ReadSettings,
    roles: Sequence[str],
    clock: Callable[[], dt.datetime],
    mounts: str,
    say: Callable[[str], object],
) -> dict[int, status_items.CachedReading]:
    """#4040 (S-009-66): each open item of the kept listing as `items show` derives it, from the facts the item cache
    in folder keeps of it and of what it reaches, the gate's record there (`tick.json`, `handed.json`) and the clock,
    read as it is, with no GitHub call (D-211, S-009-69). A cache that can't open, or rules that ask for what it
    doesn't keep, raise a ShipmillError; what the rules say beside goes to say"""
    cache = Cache(folder, NoReads(), clock, listed_mounts=mounts, login=lambda: bot)
    try:
        if cache.mode is Mode.NONE:
            raise ShipmillError(f"the item cache can't open: {cache.why}")

        def known_of(refs: Sequence[ItemRef]) -> dict[ItemRef, Known]:
            return {ref: found for ref in refs if (found := cache.known(ref)) is not None}

        known = status_items.gathered([ItemRef(repo, n) for n in sorted(listing.items)], known_of, bot)
        rules = kept_rules(settings, top, repo, cache, bot, roles, listing, lambda said: say(said.strip()))
        return status_items.readings(known, gate_record(folder, repo, True), clock(), rules, repo, bot)
    finally:
        cache.close()


def rules_login(rules: Rules) -> str | None:
    """The bot login the triage rules were set with (D-62: its App alone writes shipmill's own
    text); None for rules of another kind"""
    return rules.setup.bot_login if isinstance(rules, TriageRules) else None


def verdict_inputs(
    top: Path,
    cache: Cache,
    bot: str | None,
    own: bool,
    graphql: GraphQL,
    source: Callable[[], bool] = source_checkout,
) -> VerdictInputs:
    """Spec 159, section 5: what a pull request's key is built from beyond its facts, as
    `pr_gate.py` builds its own: the cache as the store (none from a source checkout, S-159-3),
    the base head (the list read's for the default branch, else one read through graphql), the
    policy commit it reads its files at (origin/HEAD, else the base branch at origin; none for
    another repo than the checkout's), this shipmill's rules, the bot login as its arguments, and
    the [land.window] at a policy commit"""
    git = Git(top)

    def base(pull: ItemRef, branch: str) -> BaseHead | None:
        """None when GitHub has no such branch; a read that failed refuses, naming the branch and
        why, never read as no verdict (#3076 F-5)"""
        listed = cache.listed_head(pull.repo)
        if listed is not None and listed.branch == branch:
            return listed
        try:
            return branch_head(pull.repo, branch, graphql)
        except ShipmillError as exc:
            raise ShipmillError(f"the head of {pull.repo}'s {branch} can't be read: {exc}") from exc

    def git_out(*words: str) -> str | None:
        return (git.run(*words).strip() or None) if git.ok(*words) else None

    def commit(branch: str) -> str | None:
        if not own:
            return None
        ref = git_out("symbolic-ref", "--short", "refs/remotes/origin/HEAD") or f"origin/{branch}"
        return git_out("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")

    def window(at: str) -> LandWindow | None:
        text = git.show(at, CONFIG_PATH.as_posix())
        where = f"{CONFIG_PATH} at {at[:7]}"
        return None if text is None else land_window(Table(loads(text, where), where))

    named = verdict_rules()
    words = () if bot is None else ("--bot-login", bot)
    store = None if named is None or source() else cache
    return VerdictInputs(store, base, commit, named or ("unnamed",), words, window)


@dataclass(frozen=True, slots=True)
class Opened:
    """The checkout's item cache opened for a repo's items, the rules set, and whether the repo is
    the checkout's own, whose gate keeps its record in the state folder"""

    cache: Cache
    rules: Rules
    folder: Path
    own: bool

    @property
    def bot(self) -> str | None:
        return rules_login(self.rules)


@contextlib.contextmanager
def opened(reading: Sources, settings: ReadSettings, top: Path, ref: ItemRef, fresh: bool) -> Iterator[Opened]:
    """The item cache in the checkout's state folder, whose texts are read by the login the rules
    are set with. A cache that can't open at all is refused; one opened read-only is said on stderr,
    as the answer names no cache (D-216)"""
    folder = kept_folder(top)
    if folder is None:
        raise ShipmillError(f"{ref} can't be read: {top} has no git common dir to keep the item cache in")
    rules: Rules | None = None

    def bot_login() -> str | None:
        """The rules' login; #3172: while they are being set (their hold read lists the repo), the
        login they are set with"""
        if rules is not None:
            return rules_login(rules)
        if reading.login_of is None:
            raise ShipmillError(f"{ref} was read before its rules were set")
        return reading.login_of(settings, top, ref.repo, cache, fresh)

    cache = Cache(
        folder, reading.reads(top, bot_login), reading.clock, listed_mounts=mounts(), login=bot_login
    )  # S-158-31
    try:
        if cache.mode is Mode.NONE:  # spec 158 section 8: nothing to read from or write to
            raise ShipmillError(f"{ref} can't be read: the item cache can't open: {cache.why}")
        if cache.mode is Mode.READ_ONLY:
            print(f"shipmill: item cache: read-only: {cache.why or 'it opened read-only'}", file=sys.stderr)
        rules = reading.rules_of(settings, top, ref.repo, cache, fresh)
        origin = checkout.origin(top)
        yield Opened(cache, rules, folder, origin is not None and origin.casefold() == ref.repo.casefold())
    finally:
        cache.close()


def live(reading: Sources, settings: ReadSettings, top: Path, ref: ItemRef, claim: Claim | None) -> Answered:
    """Spec 161 section 10 (D-217): ref's graph, and its take beside it (spec 162 section 9), read
    live at a write: ref's repo's list read, ref
    and its drill read again, the open set within `cache_days` and the hold live, through the
    checkout's item cache, so the rows and the listing it read are written to it. It lists no other
    repo the drill reaches, as S-161-40's debugging read does. claim: another holder's live claim on
    ref, which holds its start by the claim clause. The session that asks has a person at it, so an outsider's issue
    reads as triage places it (D-16)"""
    with opened(reading, replace(settings, triage=replace(settings.triage, headless=False)), top, ref, True) as found:
        cache = found.cache
        source: ItemStore = cache
        return answered(
            source,
            ref,
            gate_record(found.folder, ref.repo, found.own),
            found.rules,
            reading.clock(),
            LIVE,
            start_of=reading.start_of(found.rules),
            listed=lambda repo: cache.listing(repo, LIVE),
            later=ANSWER_AGE,
            open_age=dt.timedelta(days=settings.cache_days),
            limits=settings.limits,
            bot_login=found.bot,
            verdicts=verdict_inputs(top, cache, found.bot, found.own, reading.graphql_of(top)),
            claim=claim,
        )
