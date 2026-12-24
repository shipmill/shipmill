"""`shipmill items show N` and `items show G-n` (specs 158, 161, 162 and 163): why an item is not
done and who moves it, as the item graph the item cache's facts give. It builds the adapters the
answer (`ops/item_answer.py`) reads through: the cache with GitHub's reads behind it, the triage
rules set by the checkout's settings, the gate's record and the verdict's key.

`live` is the same graph read live, for the writes that depend on holds: `claim N --build` and
`progress N --holds` (spec 161 section 10, D-217). Both callers hand in the settings they read."""

import argparse
import contextlib
import datetime as dt
import functools
import importlib.metadata
import json
import os
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Self

from shipmill import item_cache, ops, policy
from shipmill.commands import arguments
from shipmill.domain import author as author_rules
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.claim import Claim
from shipmill.domain.grammar import STABLE_TAG
from shipmill.domain.items import label
from shipmill.domain.items.goal import DirectionReads
from shipmill.domain.items.graph import Detail, Edge, ItemGraph, Node
from shipmill.domain.items.graph_filter import (
    ItemGraphFilter,
    view_members,
    view_take,
    view_tree,
    view_waited_by,
    view_waits,
)
from shipmill.domain.items.item_rules import RuleReads, Setup, TriageRules
from shipmill.domain.items.repo_reads import Answer
from shipmill.domain.items.source import AS_IS
from shipmill.domain.items.state import Rules
from shipmill.domain.items.verdict import BaseHead
from shipmill.domain.reference import ItemRef
from shipmill.forge import gh_call
from shipmill.forge.graphql_pages import Runner, gh_graphql
from shipmill.forge.item_list import GraphQL, branch_head, checkout_graphql
from shipmill.forge.permission import RepoPermission
from shipmill.forge.reads import GitHubDirection, GitHubReads
from shipmill.forge.repo_gh import RepoGh
from shipmill.forge.repo_reads import Execute, GitHubRepoReads
from shipmill.gitrepo import Git
from shipmill.ops.item_answer import (
    ItemStore,
    Limits,
    Listed,
    ListedOnce,
    Reviewed,
    StartOf,
    Tagged,
    VerdictInputs,
    answer,
    direction_of,
    goal_graph,
    held_of,
)
from shipmill.policy.agents import CACHE_DAYS, RolesConfig
from shipmill.policy.autonomy import Autonomy
from shipmill.policy.direction import DIRECTION, GoalForm
from shipmill.policy.land_window import LandWindow
from shipmill.policy.land_window import read as land_window
from shipmill.policy.roles import GATE_MAINTAINER, resolve
from shipmill.policy.table import CONFIG_PATH, Table, loads
from shipmill.store.answers import ANSWER_AGE, KeptRepoReads
from shipmill.store.cache import Mode, Reads
from shipmill.store.files import state_folder
from shipmill.store.gate_records import gate_record
from shipmill.store.gates import app_login, origin_repo

NAME = "items show"
HELP = "say why an issue, a pull request or a goal is not done and who moves it, as its item graph (spec 158)"

LIVE = dt.timedelta(0)
GRAPHQL: Runner = functools.partial(gh_graphql, run=gh_call.run)
"""The rules' and a goal's GraphQL reads, at the priority of a read someone waits for (spec 114)"""

RETRY_HOURS = 24
"""[agents] retry_hours for a checkout without [agents]"""

FILTERS: Mapping[ItemGraphFilter, Callable[[ItemGraph], ItemGraph]] = {
    ItemGraphFilter.TREE: view_tree,
    ItemGraphFilter.TAKE: view_take,
    ItemGraphFilter.WAITS: view_waits,
    ItemGraphFilter.WAITED_BY: view_waited_by,
    ItemGraphFilter.MEMBERS: view_members,
}
"""Spec 163 (D-214): the pure function of the graph each `--view` gives its part by"""


@dataclass(frozen=True, slots=True)
class ItemsShown(ops.Result):
    """The item graph of spec 162, or the part of it a `--view` keeps (S-169-16: its keys are the
    graph's, beside `ok` and `command`)"""

    root: ItemRef
    as_of: dt.datetime
    nodes: Mapping[ItemRef, Node]
    edges: tuple[Edge, ...]
    detail: Detail

    @classmethod
    def of(cls, graph: ItemGraph) -> Self:
        return cls(NAME, graph.root, graph.as_of, graph.nodes, graph.edges, graph.detail)

    def graph(self) -> ItemGraph:
        return ItemGraph(self.root, self.as_of, self.nodes, self.edges, self.detail)


@dataclass(frozen=True, slots=True)
class MembersShown(ItemsShown):
    """`--view members`, whose text says `members: none` when nothing belongs to the item (#3177)"""


def shown(graph: ItemGraph, view: ItemGraphFilter) -> ItemsShown:
    """The part of the graph the view keeps, as the result that prints it"""
    kind = MembersShown if view is ItemGraphFilter.MEMBERS else ItemsShown
    return kind.of(FILTERS[view](graph))


@dataclass(frozen=True, slots=True)
class ReadSettings:
    """What an item's graph reads of the checkout's settings: the start predicate's limits, the
    App, the roles, the triage rules' hours and days, the configured land level (None without
    [agents], which leaves a pull request's row unread), the product's home and the self-found
    date (spec 165). A checkout without a config has the defaults"""

    limits: Limits = Limits()
    app_id: int | None = None
    roles: RolesConfig = RolesConfig()
    parked_days: int = 0
    retry_hours: int = RETRY_HOURS
    cache_days: int = CACHE_DAYS
    land: Autonomy | None = None
    home: str | None = None
    coordinates: bool = False  # this repo is its product's home, which names its components
    self_found_since: dt.date | None = None

    @classmethod
    def of(cls, settings: policy.Settings) -> Self:
        product, agents = settings.product, settings.agents
        home = None if product is None else product.home
        coordinates = product is not None and bool(product.repos)
        if agents is None:
            return cls(home=home, coordinates=coordinates)
        return cls(
            limits=Limits(agents.wip, agents.questions),
            app_id=agents.app_id,
            roles=agents.roles,
            parked_days=agents.parked_days,
            retry_hours=agents.retry_hours,
            cache_days=agents.cache_days,
            land=settings.autonomy.land,
            home=home,
            coordinates=coordinates,
            self_found_since=agents.self_found_held_since,
        )

    @classmethod
    def read(cls, top: Path) -> Self:
        """The checkout's config read once and strictly (spec 169 section 4)"""
        path = top / CONFIG_PATH
        return cls.of(policy.load(path.read_text(encoding="utf-8"), str(path))) if path.is_file() else cls()

    def home_of(self, repo: str) -> str | None:
        """The home the triage rules read an upstream report's route with: the component's, or the
        repo itself in the home repo, whose coordinator routes its own (#1487)"""
        return repo if self.home is None and self.coordinates else self.home


type Login = Callable[[], str | None]
type ReadsOf = Callable[[Path, Login], Reads]
"""The checkout, and the App's login once the rules are set with it (D-62), to GitHub's reads"""
type RulesOf = Callable[[ReadSettings, Path, str, item_cache.Cache, bool], Rules]
"""The settings, the checkout, the repo, the item cache and whether every read is live, to the rules"""
type LoginOf = Callable[[ReadSettings, Path, str, item_cache.Cache, bool], str | None]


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
        from shipmill.app import Openssl, UrllibApi
        from shipmill.app import app_login as login_of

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
    """Spec 161 section 1: the start record of an open issue by the rules the graph derives with;
    rules of another kind give none, so no issue is a candidate"""
    return rules.start if isinstance(rules, TriageRules) else lambda facts, known, now: None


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

    def login_of(settings: ReadSettings, top: Path, repo: str, cache: item_cache.Cache, fresh: bool) -> str | None:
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

    def rules_of(settings: ReadSettings, top: Path, repo: str, cache: item_cache.Cache, fresh: bool) -> Rules:
        from shipmill.state.triage import LiveWork, roles_table

        max_age = LIVE if fresh else AS_IS
        live = GitHubRepoReads(run, execute, lambda: direction(top), lambda: host.login(top))
        reads = KeptRepoReads(cache, live)
        resolved = resolve(settings.roles, lambda: reads.viewer(max_age=max_age), host.maintainer)
        try:
            table = roles_table((str(r.name), [str(f) for f in r.fillers]) for r in resolved)
        except ValueError as error:
            raise ShipmillError(f"the triage rules' roles: {error}") from error
        setup = Setup(
            bot_login=login_of(settings, top, repo, cache, fresh),
            home=settings.home_of(repo),
            roles=table,
            parked_days=settings.parked_days,
            self_found_since=settings.self_found_since,
        )
        land = settings.land
        if land is not None:
            # D-211: the hold read is live under --fresh, else the kept listing's hold issues
            held = held_live(execute, repo) if fresh else bool(held_of(cache.listing(repo, AS_IS)))
            land = Autonomy.PROPOSE if held and land is Autonomy.ACT else land
        answers = RuleReads(
            reads,
            LiveWork(item_cache.StoredReads(cache, max_age, run=run).run),  # spec 165: accepted work's reads
            lambda tag: STABLE_TAG.match(tag) is not None,
            (top / DIRECTION).is_file(),
            max_age,
        )
        return TriageRules(
            setup, answers, dt.timedelta(hours=settings.retry_hours), None if land is None else land.value
        )

    return rules_of


def rules_login(rules: Rules) -> str | None:
    """The bot login the triage rules were set with (D-62: its App alone writes shipmill's own
    text); None for rules of another kind"""
    return rules.setup.bot_login if isinstance(rules, TriageRules) else None


def goal_horizons(cache: item_cache.Cache, fresh: bool, run: Runner, bot: str | None) -> tuple[Tagged, Reviewed]:
    """S-161 section 8: whether a release horizon is tagged, and whether the App's goal review
    names a goal and horizon, through product intake's own queries, their answers served from the
    cache as they are (D-211), none under --fresh"""
    from shipmill.state.intake import release_tagged
    from shipmill.state.intake import reviewed as reviews

    stored = item_cache.StoredReads(cache, LIVE if fresh else AS_IS, run=run)

    def tagged(repo: str, release: str) -> bool:
        return release in release_tagged(repo, [release], stored.run)

    def reviewed(repo: str, goal: str, horizon: str) -> bool:
        return (goal, horizon) in reviews(repo, bot, stored.run)

    return tagged, reviewed


def verdict_inputs(
    top: Path,
    cache: item_cache.Cache,
    bot: str | None,
    own: bool,
    graphql: GraphQL,
    source: Callable[[], bool] = item_cache.source_checkout,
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

    named = shipmill_rules()
    words = () if bot is None else ("--bot-login", bot)
    store = None if named is None or source() else cache
    return VerdictInputs(store, base, commit, named or ("unnamed",), words, window)


def shipmill_rules() -> tuple[str, ...] | None:
    """The rules a verdict was judged by, as `pr_gate.py` names them: this shipmill's version and
    the CLI the plugin pins; None when either can't be told"""
    from shipmill.plugin_pin import shipmill_cli

    try:
        return f"shipmill {importlib.metadata.version('shipmill')}", " ".join(shipmill_cli(None))
    except importlib.metadata.PackageNotFoundError, SystemExit, OSError, ValueError:  # SystemExit: the pin's refusal
        return None


@dataclass(frozen=True, slots=True)
class Opened:
    """The checkout's item cache opened for a repo's items, the rules set, and whether the repo is
    the checkout's own, whose gate keeps its record in the state folder"""

    cache: item_cache.Cache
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
    folder = state_folder(top)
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

    cache = item_cache.Cache(folder, reading.reads(top, bot_login), reading.clock, login=bot_login)  # S-158-31
    try:
        if cache.mode is Mode.NONE:  # spec 158 section 8: nothing to read from or write to
            raise ShipmillError(f"{ref} can't be read: the item cache can't open: {cache.why}")
        if cache.mode is Mode.READ_ONLY:
            print(f"shipmill: item cache: read-only: {cache.why or 'it opened read-only'}", file=sys.stderr)
        rules = reading.rules_of(settings, top, ref.repo, cache, fresh)
        origin = origin_repo(top)
        yield Opened(cache, rules, folder, origin is not None and origin.casefold() == ref.repo.casefold())
    finally:
        cache.close()


def checkout_top(root: Path) -> Path:
    """The checkout's top folder; refused when root is no folder or git can't read it"""
    if not root.is_dir():
        raise ShipmillError(f"--repo {root} is not a folder")
    git = Git(root)
    if not git.ok("rev-parse", "--show-toplevel"):
        raise ShipmillError(f"{NAME} runs in the repo's checkout, and git can't read {root}: `git -C {root} status`")
    return Path(git.run("rev-parse", "--show-toplevel").strip())


def read(
    root: Path,
    number: int | str,
    reading: Sources,
    repo: str | None = None,
    fresh: bool = False,
    view: ItemGraphFilter = ItemGraphFilter.TREE,
) -> ItemsShown:
    """Spec 158, sections 5 and 6: the graph of an issue or pull request by its number, or of a
    goal of the direction by its id, G-n (S-161-28), in the checkout's repo or the one given.
    D-211: it answers from the cache as it is, reading only what the cache doesn't have, the hold
    issues from the kept listing; D-217: fresh is a debugging read that reads everything from
    GitHub, the repo's list, the item, its links, the open set and the holds, and every repo they
    reach listed once (S-161-40). An item that can't be read is refused; a link that can't is a
    node of the graph, unread"""
    top = checkout_top(root.resolve())
    settings = ReadSettings.read(top)
    repo = repo or origin_repo(top)
    if repo is None:
        raise ShipmillError(f"{top}'s origin isn't a GitHub repo; name the item's repo with -R owner/name")
    ref = ItemRef(repo, goal=number) if isinstance(number, str) else ItemRef(repo, number)
    max_age = LIVE if fresh else AS_IS
    # D-223: the trust this answer reads asks the repo's permission read of an author whose
    # association reads as an outsider to this token, once each, so a person's token and the
    # gate's read the item alike; nothing of it goes into the cache (D-210)
    with (
        old_failures(ref),
        author_rules.permissions(reading.permission_of(repo)),
        opened(reading, settings, top, ref, fresh) as found,
    ):
        cache = found.cache
        once = ListedOnce(cache, lambda r: cache.listing(r, max_age)) if fresh else None
        source: ItemStore = cache if once is None else once
        listed: Listed = (lambda r: cache.listing(r, max_age)) if once is None else once.listing
        gate = gate_record(found.folder, repo, found.own)
        if ref.goal is not None:
            goals = reading.goals_of(top)
            tagged, reviewed = goal_horizons(cache, fresh, goals.run, found.bot)
            graph = goal_graph(
                source,
                cache,
                goals.direction,
                ref,
                gate,
                found.rules,
                reading.clock(),
                max_age,
                listed=listed,
                later=max_age,
                open_age=max_age,
                tagged=tagged,
                reviewed=reviewed,
                start_of=reading.start_of(found.rules),
                limits=settings.limits,
                bot_login=found.bot,
            )
        else:
            graph = answer(
                source,
                ref,
                gate,
                found.rules,
                reading.clock(),
                max_age,
                start_of=reading.start_of(found.rules),
                listed=listed,
                later=max_age,
                open_age=max_age,
                limits=settings.limits,
                bot_login=found.bot,
                verdicts=verdict_inputs(top, cache, found.bot, found.own, reading.graphql_of(top)),
            )
    return shown(graph, view)


@contextlib.contextmanager
def old_failures(ref: ItemRef) -> Iterator[None]:
    """The triage read's and intake's reads say what failed on stderr and exit the process
    themselves; here that is a refusal, until slice 15 moves intake's
    and 4.6 deletes `state/triage.py`"""
    try:
        yield
    except SystemExit as exc:
        raise ShipmillError(f"{ref} can't be read: a read of GitHub failed, as stderr says") from exc


def live(reading: Sources, settings: ReadSettings, top: Path, ref: ItemRef, claim: Claim | None) -> ItemGraph:
    """Spec 161 section 10 (D-217): ref's graph read live at a write: ref's repo's list read, ref
    and its drill read again, the open set within `cache_days` and the hold live, through the
    checkout's item cache, so the rows and the listing it read are written to it. It lists no other
    repo the drill reaches, as S-161-40's debugging read does. claim: another holder's live claim on
    ref, which holds its start by the claim clause"""
    with opened(reading, settings, top, ref, True) as found:
        cache = found.cache
        return answer(
            cache,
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


def item_or_goal(text: str) -> int | str:
    """S-161-27: an issue or pull request number, or a goal's id, G-n"""
    digits = text.removeprefix("G-")
    if not (digits.isascii() and digits.isdecimal()) or digits.startswith("0"):
        raise argparse.ArgumentTypeError(
            f"an issue or pull request number, such as 12, or a goal, such as G-3; got {text!r}"
        )
    return int(text) if digits == text else text


def run(argv: Sequence[str], reading: Sources | None = None) -> ItemsShown:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    parser.add_argument(
        "number", type=item_or_goal, help="the issue or pull request number, or a goal of the direction, G-n"
    )
    parser.add_argument("-R", dest="item_repo", metavar="OWNER/NAME", help="the item's repo (default: the checkout's)")
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="a debugging read that reads everything live: the repo's list, the item, its links, the open set,"
        " the holds and the rules' reads, no kept answer served, and every other repo its links reach listed;"
        " without it the answer is the item cache's as it is, its hold the kept listing's, the read a workflow"
        " uses; a write that depends on a hold reads it live itself (D-217)",
    )
    parser.add_argument(
        "--view",
        choices=[name.value for name in ItemGraphFilter],
        default=ItemGraphFilter.TREE.value,
        help="print the part of the graph that answers one question: tree, the whole graph (the default); take,"
        " will the gate take it; waits, what it waits on; waited-by, what waits on it; members, what belongs"
        " to it (spec 163)",
    )
    args = parser.parse_args(argv)
    through = Sources.of(Host.now()) if reading is None else reading
    return read(args.repo, args.number, through, args.item_repo, args.fresh, ItemGraphFilter(args.view))
