"""`shipmill gh`: gh as the identity the repo's config chooses (spec 012, D-14). It routes what it is given
and holds no rule of its own (spec 171 section 3): a merge is `ops.merge`'s, the text of an issue or a pull
request `ops.text_write`'s, a comment with `--status` `ops.progress`'s, and any other write is sent by
`forge.writer` as it was typed. What stands around the routes is refused here, before any token: the repos
`--product` and a component may name, a merge through the API, and any other write that lands. gh's output
goes out byte for byte, and its exit code is the command's"""

import functools
import io
import os
import sys
import traceback
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Protocol, TextIO

from shipmill import UVX, cli_command, ops
from shipmill.commands.frame import status_comment
from shipmill.commands.script_pr__gate import Asked, PrGate
from shipmill.commands.script_pr__gate import Place as GatePlace
from shipmill.commands.script_pr__gate import read as judge_pulls
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.bucket import HOST
from shipmill.domain.items.change import Change, changed
from shipmill.domain.items.credit import (
    Account,
    CreditReads,
    Named,
    deciders,
    issue_deciders,
    with_parents,
)
from shipmill.domain.items.merge import Merge
from shipmill.domain.items.origin import GATE_ENV, Origin
from shipmill.domain.items.text_write import Act
from shipmill.domain.reference import ItemRef
from shipmill.forge import gh_call, gh_landing
from shipmill.forge.budget import SESSION_WAIT, Clock
from shipmill.forge.credit_reads import CreditReader, GitHubCredit
from shipmill.forge.gh_call import WAIT_UNTIL_ENV
from shipmill.forge.gh_kind import is_read
from shipmill.forge.gh_merge import (
    full_sha,
    head_pins,
    label_args,
    merge_flags,
    merge_of,
    merge_pins,
    merge_words,
    named_method,
    named_repo,
    on_github,
    pull_url,
    repo_value,
    unlabel_args,
)
from shipmill.forge.gh_product import bundled_repo_flag, component_home, coordinated, read_other, session_gh
from shipmill.forge.gh_route import creates_issue, route_write
from shipmill.forge.gh_run import Runs, body_reader
from shipmill.forge.gh_status import StatusWrite, status_write
from shipmill.forge.gh_text import DECIDED_IN, GROUP_FLAGS, BodyRead, TextCall, decided_in, text_call
from shipmill.forge.item_hub import VIEWER
from shipmill.forge.pull_gh import PullGh
from shipmill.forge.repo_gh import RepoGh
from shipmill.forge.text_hub import TextHub
from shipmill.forge.writer import (
    AS_HOST,
    App,
    AppReach,
    Decided,
    Folder,
    OneCall,
    Session,
    Speaker,
    Words,
    Writer,
    identity,
    refuse_as_host,
    say_refused,
    with_key,
)
from shipmill.host import change_base, checkout
from shipmill.host.checkout import ORIGIN_HEAD
from shipmill.host.disk import mounts
from shipmill.host.gh_path import find_gh
from shipmill.host.git import Git
from shipmill.host.origin_head import kept_folder
from shipmill.ops import merge as merge_op
from shipmill.ops import text_write
from shipmill.policy import judged as judged_settings
from shipmill.policy.agents import Author, MergeMethod, ProductConfig
from shipmill.policy.change_base import ChangeBase
from shipmill.policy.private_file import account_home
from shipmill.policy.table import CONFIG_PATH
from shipmill.store.follow import follow, kept_here
from shipmill.store.token_files import TokenFiles

HELP = "run gh as the identity the repo's config chooses, its output and exit code passed through"
PASSES_THROUGH = True
NAME = "gh"


@dataclass(frozen=True, slots=True, kw_only=True)
class Passed(ops.Result):
    """gh's exit code; 0 for a status comment, whose URL was printed"""

    code: int


class PullReads(merge_op.MergeReads, Protocol):
    """What a merge reads of its pull request"""

    def pull_of(self, selector: str | None) -> str:
        """The pull request's URL, as `gh pr view <selector> --json url` prints it"""
        ...


type MergeReader = Callable[[Path, Path, Mapping[str, str]], PullReads]
"""The reads of a merge, for a checkout, a gh and its env"""
type GateRead = Callable[[Asked, Mapping[str, str]], merge_op.Judgment]
"""`script pr-gate`'s read, with gh's env"""


def pull_reads(top: Path, binary: Path, env: Mapping[str, str]) -> PullReads:
    return PullGh(RepoGh(top, environ=env, gh=str(binary)).read)


def credit_reads(top: Path, binary: Path, env: Mapping[str, str]) -> CreditReads:
    return GitHubCredit(RepoGh(top, environ=env, gh=str(binary)).read)


def gate_read(asked: Asked, env: Mapping[str, str]) -> PrGate:
    """S-171-40: `script pr-gate`'s verdict, read in this process, every command it starts run with env (the
    App's), and nothing said on stderr, as its --json run says nothing there (S-154-7)"""
    with gh_call.environment(env):
        return judge_pulls(asked, GatePlace(notes=io.StringIO()))


@dataclass(frozen=True, slots=True, kw_only=True)
class Place:
    """What the command runs with besides its arguments; a test passes its own. private_home is the account's
    home whatever $HOME says, since a session can set that (S-081-16)"""

    environ: Mapping[str, str] = field(default_factory=lambda: os.environ)
    home: Path = field(default_factory=Path.home)
    private_home: Path = field(default_factory=account_home)
    stdin: TextIO = field(default_factory=lambda: sys.stdin)
    reach: AppReach = field(default_factory=lambda: AppReach.real(TokenFiles()))
    runs: Runs = field(default_factory=Runs)
    pulls: MergeReader = pull_reads
    credit: CreditReader = credit_reads
    gate: GateRead = gate_read
    writer: Callable[..., Writer] = Writer
    clock: Clock = field(default_factory=Clock)

    def bounded(self) -> Place:
        """#3842: this place, whose every gh call, the gh helper's included, is told in its environment when the
        waits of the command end: SESSION_WAIT from now, or as the `shipmill gh` around this one said"""
        if self.environ.get(WAIT_UNTIL_ENV):
            return self
        until = (self.clock.now() + SESSION_WAIT).isoformat()
        return replace(self, environ={**self.environ, WAIT_UNTIL_ENV: until})

    @property
    def session(self) -> Session:
        return Session(
            environ=self.environ,
            home=self.home,
            private_home=self.private_home,
            stdin=self.stdin,
            runs=self.runs,
            clock=self.clock,
        )

    @property
    def origin(self) -> Origin:
        """Where a new issue is filed from: a gate's session, or one a person started"""
        return Origin.GATE if self.environ.get(GATE_ENV) == "1" else Origin.STEERED

    def default(self, origin: str | None) -> str | None:
        """The repo gh works on when its arguments name none: GH_REPO's ([HOST/]OWNER/REPO), else the
        checkout's origin; None when neither names one"""
        gh_repo = self.environ.get("GH_REPO")
        return (named_repo(["-R", gh_repo]) if gh_repo else None) or origin


# -- shipmill's own options ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Leading:
    """shipmill's own options before gh's first argument, and gh's arguments"""

    key: Path | None  # --app-key
    product: str | None  # --product
    as_host: bool  # --as-host (spec 037)
    args: list[str]


def leading(passed: Sequence[str]) -> Leading:
    """A leading --app-key PATH, --product OWNER/NAME (or --flag=value), and --as-host, in any order, are
    shipmill's, since gh has no such flags before its command; the rest goes to gh untouched, an --as-host
    after gh's first argument included"""
    given: dict[str, str] = {}
    host, rest = False, list(passed)
    needs = {"--app-key": "the App's private key, such as ~/.config/shipmill/app-123.pem", "--product": "OWNER/NAME"}
    while rest:
        if rest[0] == AS_HOST:
            if host:
                raise ShipmillError(f"{AS_HOST} is given twice")
            host, rest = True, rest[1:]
            continue
        flag, equals, value = rest[0].partition("=")
        if flag not in needs:
            break
        if not equals:
            if len(rest) < 2:
                raise ShipmillError(f"{flag} needs {needs[flag]}")
            value, rest = rest[1], rest[1:]
        rest = rest[1:]
        if flag in given:
            raise ShipmillError(f"{flag} is given twice")
        given[flag] = value
    if host and "--app-key" in given:
        raise ShipmillError(
            f"{AS_HOST} runs gh as the host's login and --app-key names an App's key: pass one of them, not both"
        )
    if host and "--product" in given:
        raise ShipmillError(f"{AS_HOST} can't go with --product: the product's token comes from [agents] app_id's App")
    key = Path(given["--app-key"]).expanduser() if "--app-key" in given else None
    return Leading(key, given.get("--product"), host, rest)


# -- the route -------------------------------------------------------------------------------------


def run(argv: Sequence[str], place: Place | None = None) -> Passed:
    """argv is `[--repo PATH] -- <gh's arguments>`"""
    cut = list(argv).index("--")
    root = (Path(argv[1]) if cut else Path(".")).resolve()
    here = (place or Place()).bounded()
    lead = leading(argv[cut + 1 :])
    decided, args = decided_in(lead.args)  # S-051-7: before anything reads gh's args
    body = body_reader(here.stdin)
    status, args = status_write(args, body)  # S-090-4: refused from the args alone
    if lead.product is None:
        return Passed(NAME, code=_here(root, lead, status, args, decided, body, here))
    if status is not None:
        raise ShipmillError(
            f"{status.what} --status is refused with --product: a status comment is written on the session's own "
            "repo's items (spec 090)"
        )
    home = component_home(root)
    if home is None:
        return Passed(NAME, code=_coordinated(root, lead.product, lead.key, args, body, here))
    code = read_other(home, lead.product, args, here.reach, here.environ, here.home, lead.key, here.runs.routed)
    return Passed(NAME, code=code)


def _here(
    root: Path,
    lead: Leading,
    status: StatusWrite | None,
    args: list[str],
    decided: int | None,
    body: BodyRead,
    here: Place,
) -> int:
    """gh in the checkout's own repo, as its config's identity. A write no identity allows is refused before
    any call (spec 037, spec 082), and with an App any failure to get its token is too (D-14)"""
    merge = merge_of(args)
    if merge is not None:  # S-030-24: App or not
        merge_op.hold_short_head(merge, *head_pins(args), full_sha)
    if not root.is_dir():  # a mistyped --repo must not read as a repo with no App
        raise ShipmillError(f"--repo {root} is not a folder")
    folder = Folder.of(root)
    agents = folder.agents()
    refuse_as_host(agents, lead.as_host)  # S-037-10
    _own_repo(folder, args)
    once = OneCall(NAME, tuple(args), lead.as_host)
    speaker = identity(
        folder,
        agents,
        here.reach,
        here.environ,
        here.home,
        write=not is_read(args),
        once=once,
        key=lead.key,
        repo=lambda: repo_value(args),
    )
    default = here.default(folder.origin())
    if status is not None:
        top = folder.top or root
        environ = with_key(here.environ, lead.key)
        repo = status.target(default)
        out = here.writer(top, repo, "gh --status", environ=environ, home=here.home, reach=here.reach, once=once)
        print(status_comment(top, out, status.number, status.text))
        return 0
    if isinstance(speaker, App):
        return _as_app(speaker, folder, merge, args, decided, body, here)
    call, words = _text_asked(args, _text_repo(args, default), body, here.origin, decided)
    gh = Words(
        session=here.session,
        top=folder.top if folder.readable else None,
        default=default,
        binary=find_gh(here.environ),
        env=speaker.env,
        bucket=HOST,
        body=body,
    )
    if call is not None:
        return _followed(folder.top, None, text_write.text_write(_text_hub(call, gh), call.write, here.origin))
    code, _ = gh.send(words)
    return _routed(folder.top, None, args, default, code)


def _own_repo(folder: Folder, args: Sequence[str]) -> None:
    """A repo never names itself in [product] (S-038-3), and a component's session writes its origin alone
    (S-065-7, D-84)"""
    top = folder.top
    product = None if top is None else ProductConfig.load(top)
    if product is None:
        return
    if folder.readable:
        product.refuse_self(folder.origin())
    if not product.component:
        return
    if not folder.readable:
        raise ShipmillError(
            f"git can't read the checkout at {top}, a component of {product.home}, so its origin repo "
            f"can't be told; `git -C {top} status` names why"
        )
    bundled = bundled_repo_flag(args)
    if bundled is not None:
        raise ShipmillError(
            f"gh's {bundled} bundles -R with another flag, and this repo is a component of {product.home} "
            "([product] home), whose session writes only its origin repo (D-84); write -R owner/name on its "
            "own, so the repo it names can be checked"
        )
    named = named_repo(args)
    if named is not None:
        product.refuse_outside(named, folder.origin(), f"gh's -R {named}")


def _as_app(
    app: App, folder: Folder, merge: Merge | None, args: list[str], decided: int | None, body: BodyRead, here: Place
) -> int:
    """gh with the App's token. What its arguments alone refuse comes before the token"""
    agents, origin = folder.agents(), folder.origin()
    top = folder.top or folder.root
    repo = named_repo(args) or origin
    if repo is None:
        raise ShipmillError(f"{top}'s origin isn't a GitHub repo; name the repo with gh's -R owner/name")
    default = here.default(origin)
    trailer = agents.trailer  # S-051-3
    if merge is not None and args[0] == "api":
        raise _by_api(merge, trailer, agents.merge_method)
    asked = _text_repo(args, default)
    heads = None  # #3589: any other form of a merge, or a direct write to a protected branch
    if merge is None:
        heads = gh_landing.hold(args, asked, functools.partial(_default_branch, folder), body)
    binary = find_gh(here.environ)
    app.ready()  # S-033-11: a token still in the cache doesn't stand in for a missing key
    call, words = _text_asked(args, asked, body, here.origin, decided)
    env = app.env(app.token(repo), repo)
    gh = Words(
        session=here.session, top=top, default=default, binary=binary, env=env, bucket=app.bucket(repo), body=body
    )
    login = app.login if trailer is None else functools.partial(_app_login, app, trailer)
    decides = agents.author is Author.DECIDER
    if heads is not None:  # the head it writes takes a read, so a token
        _hold_head(heads, gh, here, heads.repo or repo)
    if call is not None:
        author = None
        if decides and call.write.act is Act.CREATE and args[0] != "api":  # S-051-7: `issue create` alone
            reads = here.credit(top, binary, {**env, "GH_REPO": repo})
            author = functools.partial(_issue_author, reads, login, app, env)
        return _followed(top, app, text_write.text_write(_text_hub(call, gh, app, author), call.write, here.origin))
    if merge is not None:
        ask = merge_op.Ask(
            merge=merge,
            flags=merge_flags(args),
            named=named_method(args),
            pins=tuple(merge_pins(args)),
            setting=agents.merge,
            method=agents.merge_method,
            trailer=trailer,
            assisted=decides,
            origin=origin,
            picked=default,
            uvx=UVX,
        )
        return _followed(top, app, merge_op.merge(MergeHub(app, top, gh, args, here), ask))
    code, _ = gh.send(words)
    return _routed(top, app, args, default, code)


def _by_api(merge: Merge, trailer: str | None, method: MergeMethod) -> ShipmillError:
    """S-049-10, S-119-9: the refusal of a merge through the API, naming the one that writes its trailers"""
    why = (
        f"[agents] app_id in {CONFIG_PATH}, and a merge through the API can't write its "
        "Shipmill-Session and Shipmill-Origin trailers (spec 119)"
        if trailer is None
        else f"{trailer} in {CONFIG_PATH}, and a merge through the API leaves out who decided it (spec 049)"
    )
    return ShipmillError(
        f"{merge.command} is refused: {why}; run `{cli_command()} gh pr merge {merge.number} --{method}` instead"
    )


def _coordinated(root: Path, wanted: str, key: Path | None, args: list[str], body: BodyRead, here: Place) -> int:
    """S-038-9: gh with the coordinator's token, in the product's home"""
    call_to = coordinated(root, wanted, args, here.reach, here.environ, here.home, key)
    target = call_to.target
    if gh_landing.hold(args, target, lambda _: None, body) is not None:  # #3589: the coordinator lands nothing
        raise ShipmillError(
            f"gh --product {wanted} is refused: it writes a pull request's branch, and the coordinator lands nothing "
            f"(D-47); in that repo's own checkout, `{cli_command()} gh pr merge <number>` lands it"
        )
    call, words = _text_asked(args, target, body, here.origin, None)
    gh = Words(
        session=here.session,
        top=call_to.top,
        default=target,
        binary=session_gh(call_to.top, here.environ),
        env=call_to.env(here.environ),
        bucket=call_to.bucket,
        body=body,
    )
    if call is not None:
        return text_write.text_write(_text_hub(call, gh), call.write, here.origin).result.code
    return gh.send(words)[0]


# -- what lands on a branch ------------------------------------------------------------------------


def _default_branch(folder: Folder, repo: str) -> str | None:
    """repo's default branch by the checkout's origin/HEAD; None for another repo than its origin, or unset"""
    origin, git, ref = folder.origin(), Git(folder.root), f"refs/remotes/{ORIGIN_HEAD}"
    if origin is None or repo.lower() != origin.lower() or not git.ok("symbolic-ref", "-q", ref):
        return None
    return git.run("symbolic-ref", "--short", ref).strip().removeprefix("origin/")


def _hold_head(write: gh_landing.HeadWrite, gh: Words, here: Place, works_on: str) -> None:
    """Read the head of the pull request write names, as gh resolves it, and refuse a protected one"""
    env = {**gh.env, "GH_REPO": works_on}
    if write.repo is None:
        repo, number = pull_url(here.pulls(gh.top or Path("."), gh.binary, env).pull_of(write.selector))
    else:
        repo, number = write.repo, int(write.selector or "")
    code, pull = gh.asked("api", f"repos/{repo}/pulls/{number}", env=env)
    if code != 0:
        raise ShipmillError(
            f"{write.what} is refused: gh couldn't read pull request {number} of {repo} (exit {code}), so the branch "
            "it writes isn't known; run it again"
        )
    gh_landing.hold_head(write, pull)


# -- a text ----------------------------------------------------------------------------------------


def _text_repo(args: Sequence[str], default: str | None) -> str | None:
    """The repo a text write names or gh works on; None for a call that can't be one, and for a -R that
    is no repo of github.com, whose items shipmill can't name"""
    if not args or args[0] not in ("api", *GROUP_FLAGS):
        return None
    given = repo_value(args)
    return default if given is None else on_github(given)


def _text_asked(
    args: list[str], repo: str | None, body: BodyRead, origin: Origin, decided: int | None
) -> tuple[TextCall | None, list[str]]:
    """The text write gh's args make, for its operation to run, its text checked; None, with the args gh
    gets, for any other call, a review among them, whose text is checked here"""
    call = text_call(args, repo, body)
    if call is None:
        return None, args
    call = replace(call, write=replace(call.write, decided=decided))
    text = text_write.vetted(call.write, origin)
    return (call, args) if call.write.operated else (None, call.words(text))


def _text_hub(
    call: TextCall, gh: Words, app: App | None = None, author: Callable[[int | None], Speaker] | None = None
) -> TextHub:
    """The hub a text write goes through; author says who decided a new issue"""
    speaks: list[Speaker] = []

    def decides(decided: int | None) -> str | None:
        if author is None:
            return None
        speaker = author(decided)
        speaker.say()
        speaks.append(speaker)
        return None if speaker.person is None else str(speaker.person.login)

    def send(words: list[str]) -> tuple[int, str]:
        return gh.send(words, speaks[-1] if speaks else None, teed=creates_issue(words))

    login = functools.cache(lambda: gh.read(*VIEWER).strip()) if app is None else app.login
    return TextHub(call, gh.read, send, decides, login, app is not None)


def _app_login(app: App, trailer: str) -> str:
    """The App's bot login, whose comments alone ask and relay a decision (S-049-4); refused when it can't be
    read, since the credit can't then tell the App from another bot. trailer names the setting that asked"""
    try:
        return app.login()
    except ShipmillError as exc:
        raise ShipmillError(
            f"{trailer} in {CONFIG_PATH} needs the App's bot login, which can't be read: {exc}"
        ) from None


def _issue_author(
    reads: CreditReads, login: Callable[[], str], app: App, env: Mapping[str, str], decided: int | None
) -> Speaker:
    """S-051-7: whom a new issue goes out as: the decider of the record --decided-in names, a pull
    request's by spec 049 and an issue's by its sources 2 to 4, else the App, saying why"""
    found: Sequence[Named] = ()
    if decided is None:
        none = f"no {DECIDED_IN} names the issue or pull request that decided it"
    else:
        try:  # the record's reads alone: who can't be written as is the speaker's to say
            issue = reads.credit_issue(decided)
            if issue is None:
                found, none = deciders(reads, reads.credit_pull(decided), login()), f"pull request #{decided}"
            else:
                found, none = issue_deciders(reads, with_parents([issue]), login()), f"#{decided}"
            none = f"no trusted person decided {none}"
        except ShipmillError as exc:
            found, none = (), f"its decider can't be read: {exc}"
    return app.speaker(_decided(found, none), env)


def _decided(found: Sequence[Named], none: str) -> Decided:
    """The first of a write's deciders, whom the writer writes as; none says why there is nobody"""
    return Decided(found[0].person.login, found[0].why) if found else Decided(None, none)


# -- the item cache --------------------------------------------------------------------------------


def _followed(top: Path | None, app: App | None, effect: ops.Effect[text_write.Sent]) -> int:
    """gh's exit code, once the item cache followed the write"""
    sent, done = effect.result, effect.done
    _follow(top, app, done.touched, done.wrote, sent.unlisted, sent.texts)
    return sent.code


def _routed(top: Path | None, app: App | None, args: Sequence[str], default: str | None, code: int) -> int:
    """S-158-37: gh's exit code for a write no operation ran, once the item cache followed what its args name.
    A write gh reported failed may still have gone through (#2490), so it drops the rows it touched and,
    where it would have moved the kept listing, the listing too, naming no change"""
    found = route_write(args, default)
    wrote, unlisted = found.wrote, found.unlisted
    if code != 0:
        moved = (ref.repo for change in found.wrote for ref in changed(change))
        wrote, unlisted = (), tuple(dict.fromkeys((*unlisted, *moved)))
    _follow(top, app, found.touched, wrote, unlisted, found.texts)
    return code


def _follow(
    top: Path | None,
    app: App | None,
    touched: tuple[ItemRef, ...],
    wrote: tuple[Change, ...],
    unlisted: tuple[str, ...],
    texts: tuple[ItemRef, ...],
) -> None:
    """A checkout with no item cache yet holds no row to follow, so none is made (S-038-4)"""
    if top is None or not kept_here(kept_folder(top)):
        return

    @functools.cache
    def login() -> str | None:
        try:
            return None if app is None else app.login()
        except ShipmillError as error:
            print(f"shipmill: the App's bot login is unknown, so the writes drop their rows: {error}", file=sys.stderr)
            return None

    kept = None if app is None else app.app_id
    follow(
        lambda: kept_folder(top),
        mounts,
        "shipmill gh",
        touched,
        wrote,
        login,
        unlisted=unlisted,
        texts=texts,
        kept=kept,
    )


# -- a merge ---------------------------------------------------------------------------------------


@dataclass
class MergeHub:
    """`ops.merge`'s hub over one `gh pr merge`: its reads as the App, `script pr-gate` in this process, and gh
    run on its words. speaks is whom it goes out as, once the decider is chosen"""

    app: App
    top: Path
    gh: Words
    args: list[str]
    place: Place
    speaks: Speaker | None = None

    def reads(self, repo: str) -> PullReads:
        return self.place.pulls(self.top, self.gh.binary, {**self.gh.env, "GH_REPO": repo})

    def pull_of(self, repo: str, selector: str | None) -> tuple[str, int]:
        return pull_url(self.reads(repo).pull_of(selector))

    def default_set(self) -> bool:
        return Git(self.top).ok("rev-parse", "--verify", "--quiet", f"{ORIGIN_HEAD}^{{commit}}")

    def default_config(self) -> bool:
        return Git(self.top).show(ORIGIN_HEAD, CONFIG_PATH.as_posix()) is not None

    def base(self) -> ChangeBase:
        # as the gate reads it, so a pull request it calls READY is not held here by a key shipmill doesn't know
        # (#3550)
        judged = checkout.settings_at(self.top, ORIGIN_HEAD, functools.partial(judged_settings, tables=("land",)))
        for key in judged.refused:
            say_refused(key)
        return change_base.read(Git(self.top), ORIGIN_HEAD, judged)

    def bot(self) -> str:
        return self.app.login()

    def judge(self, number: int, repo: str, bot: str) -> merge_op.Judgment:
        """S-171-40: in this process, with the App's env, never in a child; what makes it judge nothing is said as
        its own command would have said it"""
        asked = Asked(prs=(number,), repo=repo, checkout=str(self.top), bot_login=bot)
        try:
            return self.place.gate(asked, self.gh.env)
        except ops.Refused as exc:
            raise merge_op.Unjudged(2, "\n".join(f"pr_gate: {r.message}" for r in exc.refusals)) from None
        except ShipmillError as exc:
            raise merge_op.Unjudged(2, f"pr_gate: {exc}") from None
        except OSError:
            raise
        except Exception as exc:  # noqa: BLE001 - fails closed, as a gate that crashed did (spec 055)
            raise merge_op.Unjudged(1, "".join(traceback.format_exception(exc)).strip()) from None

    def add_label(self, repo: str, number: int, label: str) -> int:
        return self.gh.asked(*label_args(repo, number, label))[0]

    def remove_label(self, repo: str, number: int, label: str) -> int:
        return self.gh.asked(*unlabel_args(repo, number, label))[0]  # as the App, whoever merged

    def credit(self, repo: str) -> CreditReads:
        return self.place.credit(self.top, self.gh.binary, {**self.gh.env, "GH_REPO": repo})

    def body_file(self, path: str) -> str:
        if path == "-":
            return self.place.stdin.read()
        try:
            return Path(path).read_text(encoding="utf-8")
        except OSError as exc:
            raise ShipmillError(f"gh pr merge's --body-file {path} can't be read: {exc.strerror}") from None

    def author(self, found: Sequence[Named], none: str) -> str | None:
        self.speaks = self.app.speaker(_decided(found, none), self.gh.env)
        return None if self.speaks.person is None else self.speaks.person.login.value

    def co_author(self, person: str, bot: str) -> Account | None:
        writer = None if self.speaks is None else self.speaks.person
        if writer is None or writer.login.value != person:
            raise ShipmillError(f"a merge as `@{person}` names the App's bot, but it goes out as someone else")
        found = self.app.co_author(writer, self.gh.env["GH_TOKEN"], self.gh.env)  # the call's own, minted once
        if isinstance(found, Speaker):  # as the App, with autonomous mode's trailer
            self.speaks = found
            return None
        return found

    def say(self, line: str) -> None:
        print(line, file=sys.stderr)

    def send(self, head: str | None, body: str | None, as_person: bool) -> int:
        if self.speaks is not None:
            self.speaks.say()
        return self.gh.send(merge_words(self.args, head, body, as_person), self.speaks)[0]
