"""The one way an operation writes to GitHub. It chooses whom a write goes out as (`identity`), marks
a body as an agent's, checks its size and leaks, and runs gh by `forge.call`, which knows how each
kind of write is retried. It holds no rule about what a text says.

`shipmill gh` writes through it too: `identity` chooses for it, and `Words` sends a session's own words"""

import datetime as dt
import functools
import json
import os
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NoReturn, TextIO

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import APP_KEY, NotInstalled, session_key
from shipmill.domain.gate.app_tokens import CACHE, product_cache, with_home
from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.kept_tokens import KeptTokens
from shipmill.domain.gate.person_token import PersonWriter as Person
from shipmill.domain.gate.person_token import UserLogin
from shipmill.domain.grammar import GITHUB_ORIGIN
from shipmill.domain.items.credit import Account
from shipmill.domain.items.hub import Unsettled
from shipmill.domain.leaks import Finding, Text, Visibility
from shipmill.domain.marks.agent_marker import BODY_LIMIT, marked
from shipmill.domain.reference import ItemRef
from shipmill.forge.app_api import Api, UrllibApi
from shipmill.forge.app_installation import app_login, bot_id
from shipmill.forge.app_tokens import app_token, product_token
from shipmill.forge.budget import Clock
from shipmill.forge.call_path import BUCKET_ENV, call
from shipmill.forge.gh_kind import is_read, unsure
from shipmill.forge.gh_run import Runs, budget_folder, inherited, run_admitted, stdin_bytes
from shipmill.forge.gh_sent import sent_texts, write_repo
from shipmill.forge.gh_text import BodyRead
from shipmill.forge.person_login import AsApp, UrllibWeb, Web, decider_token
from shipmill.forge.product_home import Component, HomeReach, product_repos
from shipmill.forge.repo_gh import INSTALL
from shipmill.forge.vet import Vet
from shipmill.forge.visibility import visibility_of
from shipmill.host.app_key import Openssl, Signer, require_key
from shipmill.host.checkout import gh_identity
from shipmill.host.git import REMOTE, Git
from shipmill.host.push import Push, outgoing
from shipmill.policy.agents import Author, WriteAs, identity_choices
from shipmill.policy.gh_identity import GhIdentity
from shipmill.policy.private_file import Private
from shipmill.policy.refused_key import RefusedKey
from shipmill.policy.table import CONFIG_PATH, raw

AS_HOST = "--as-host"

# -- the environment gh runs in ------------------------------------------------------------------


def as_host(environ: Mapping[str, str]) -> dict[str, str]:
    """gh's env as the host's login: the caller's, less a GH_TOKEN set but empty"""
    return {name: value for name, value in environ.items() if name != "GH_TOKEN" or value}


def as_app(environ: Mapping[str, str], token: str, bucket: str | None = None) -> dict[str, str]:
    """gh's env as the App: its token, and the bucket its calls spend"""
    env = {**environ, "GH_TOKEN": token}
    if bucket is not None:
        env[BUCKET_ENV] = bucket
    return env


def as_person(environ: Mapping[str, str], token: str) -> dict[str, str]:
    """gh's env as a person, with their own token, which spends no bucket of shipmill's"""
    return {**{name: value for name, value in environ.items() if name != BUCKET_ENV}, "GH_TOKEN": token}


def with_key(environ: Mapping[str, str], key: Path | None) -> Mapping[str, str]:
    """environ, whose App key is the one given, where one is"""
    return environ if key is None else {**environ, APP_KEY: str(key)}


# -- whom a write goes out as --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AppReach:
    """What the App is reached through besides gh: GitHub's REST API, openssl for its JWT, and
    github.com for the refresh of a person's token, and the tokens this host keeps"""

    api: Api
    signer: Signer
    web: Web
    kept: KeptTokens

    @classmethod
    def real(cls, kept: KeptTokens) -> AppReach:
        return cls(UrllibApi(), Openssl(), UrllibWeb(), kept)


@dataclass(frozen=True, slots=True)
class Folder:
    """The folder a write starts from, and its checkout's top; `readable` is False where git can't
    read the checkout, whose config still decides the identity, and top is None outside any"""

    root: Path
    top: Path | None
    readable: bool

    @classmethod
    def of(cls, root: Path) -> Folder:
        git = Git(root)
        if git.ok("rev-parse", "--show-toplevel"):
            return cls(root, Path(git.run("rev-parse", "--show-toplevel").strip()), True)
        return cls(root, next((folder for folder in (root, *root.parents) if (folder / ".git").exists()), None), False)

    def origin(self) -> str | None:
        """The checkout's GitHub repo, as its origin names it; None where that can't be told"""
        if self.top is None or not self.readable or not Git(self.top).ok("remote", "get-url", REMOTE):
            return None
        found = GITHUB_ORIGIN.search(Git(self.top).run("remote", "get-url", REMOTE).strip())
        return None if found is None else found[1]

    def agents(self) -> GhIdentity:
        """Whom its config lets agents write as; a key of [agents] it read past is said"""
        return GhIdentity(config=False) if self.top is None else identity_of(self.top)

    def named(self) -> str:
        """The folder as a refusal names it: the checkout's GitHub repo, else its path"""
        return f"the folder {self.root} (no git checkout)" if self.top is None else self.origin() or str(self.top)


@functools.cache
def say_refused(key: RefusedKey) -> None:
    """A key the config sets and shipmill reads past, said once a process"""
    print(f"shipmill: refused: {key.message}", file=sys.stderr)


def identity_of(top: Path) -> GhIdentity:
    """Whom the checkout's config lets agents write as, each key read past said"""
    found = gh_identity(top)
    for key in found.refused:
        say_refused(key)
    return found


@dataclass(frozen=True, slots=True)
class Decided:
    """Who decided a write, and why they count (`approved the pull request`); login None when nobody
    did, and why then says so"""

    login: str | None
    why: str


@dataclass(frozen=True, slots=True)
class Speaker:
    """Whom one write goes out as: gh's env, the person (None: the App), and the line that says so"""

    env: dict[str, str]
    person: Person | None = None
    line: str | None = None

    def say(self) -> None:
        if self.line is not None:
            print(self.line, file=sys.stderr)


@dataclass(frozen=True, slots=True)
class Host:
    """The host's gh login"""

    env: dict[str, str]


class App:
    """The App of a checkout. Its key is asked for with the first token or login, never before"""

    def __init__(
        self,
        app_id: int,
        top: Path,
        reach: AppReach,
        environ: Mapping[str, str],
        home: Path,
        key: Path | None = None,
        clock: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC),
    ) -> None:
        self.app_id = app_id
        self._top = top
        self._reach = reach
        self._environ = environ
        self._home = home
        self._given = key
        self._clock = clock
        self.login = functools.cache(self._login)

    @property
    def key(self) -> Path:
        """The App's key: the one given, else the session's; refused when the file isn't there"""
        return require_key(self._given or session_key(self.app_id, self._environ, self._home))

    def ready(self) -> None:
        """Refused where the App's key isn't on this host"""
        require_key(self.key)

    def _login(self) -> str:
        """The App's bot login, `<slug>[bot]`, read once"""
        return app_login(self._reach.signer, self._reach.api)(self.app_id, self.key)

    def bucket(self, repo: str) -> Bucket:
        return Bucket.app(self.app_id, repo.partition("/")[0])

    def token(self, repo: str) -> str:
        """The App's installation token for the repo, the cached one while it lasts"""
        cache = Git(self._top).common_dir() / "shipmill" / CACHE
        try:
            at = self._reach
            return app_token(at.kept, cache, repo, self.app_id, self.key, self._clock(), at.signer, at.api)
        except NotInstalled as exc:
            raise ShipmillError(f"{exc}; install it with `{cli_command()} app-install {repo}`") from None

    def product_token(self, repos: tuple[str, ...]) -> str:
        """The App's token over a product's repos of one owner, the cached one while it lasts"""
        cache = Git(self._top).common_dir() / "shipmill" / product_cache(repos[0].partition("/")[0])
        try:
            at = self._reach
            return product_token(at.kept, cache, repos, self.app_id, self.key, self._clock(), at.signer, at.api)
        except NotInstalled as exc:
            raise ShipmillError(f"{exc}; install it with `{cli_command()} app-install {' '.join(repos)}`") from None

    def env(self, token: str, repo: str) -> dict[str, str]:
        return as_app(self._environ, token, self.bucket(repo).name)

    def speaker(self, decided: Decided, env: Mapping[str, str]) -> Speaker:
        """The person who decided, by their own stored token, refreshed when it has expired; the App,
        whose env is given, with the reason, when nobody did or GitHub takes no token of theirs"""
        if decided.login is None:
            return Speaker(dict(env), None, f"author: the App; {decided.why}")
        try:
            login = UserLogin(decided.login)
        except ShipmillError:
            return Speaker(dict(env), None, f"author: the App; `@{decided.login}` is no user who can run app-login")
        try:
            at = self._reach
            person = decider_token(at.kept, self.app_id, login, self._home, at.api, at.web, self._clock())
        except AsApp as exc:
            return Speaker(dict(env), None, f"author: the App; {exc}")
        return Speaker(as_person(env, person.token.access_token), person, f"author: `@{login}`, who {decided.why}")

    def co_author(self, person: Person, token: str, env: Mapping[str, str]) -> Account | Speaker:
        """S-051-11: the App's bot account, which the Co-authored-by of a merge person makes names by its login
        alone, its id read with the App's own token (#1034). Where it can't be read, the App as whom the merge
        goes out as, saying why, since a merge written as a person names the App (S-051-9)"""
        login = self.login()
        try:
            return Account(bot_id(login.removesuffix("[bot]"), self.app_id, self._reach.api, token), login, None)
        except ShipmillError as exc:
            why = (
                f"a merge as `@{person.login}` names the App's bot {login} in Co-authored-by, whose user id can't be "
                f"read: {exc}"
            )
            return Speaker(dict(env), None, f"author: the App; {why}")


@dataclass(frozen=True, slots=True)
class OneCall:
    """A call of a command that takes `--as-host`, with the arguments given beside the flag, and whether
    the flag was given"""

    command: str
    arguments: tuple[str, ...]
    as_host: bool = False

    @property
    def allowed(self) -> str:
        """The same call with the flag, as a refusal names it"""
        return f"allow this one call: {cli_command()} {self.command} {AS_HOST} {shlex.join(self.arguments)}"


def refuse_as_host(agents: GhIdentity, host: bool) -> None:
    """`--as-host` is refused where the config sets an App: a write goes as the App or not at all"""
    if agents.app_id is not None and host:
        raise ShipmillError(
            f"{AS_HOST} is refused: {CONFIG_PATH} sets [agents] app_id, so a write here goes as the App or not at "
            "all (D-14); drop --as-host, or, without the App's key on this host, run plain gh as yourself (spec 033)"
        )


def owners_choice(repo: str) -> ShipmillError:
    """The refusal of a write where the owner chose that agents don't write. It recommends no other
    identity"""
    return ShipmillError(
        f'refusing a write to {repo}: {CONFIG_PATH} sets [agents] identity = "none", so this repo\'s owner chose '
        "that agents don't write to GitHub here\n"
        "shipmill wrote nothing: hand the text to a person, who posts it as themselves"
    )


def no_choice(folder: Folder, config: bool, repo: str, once: OneCall | None = None) -> ShipmillError:
    """The refusal of a write where the config records no identity, with the three choices and, for a
    command that takes `--as-host`, the one-call form"""
    if folder.top is None:
        why = f"the folder {folder.root} is in no git checkout, so it has no {CONFIG_PATH} and no [agents] app_id"
    elif not config:
        why = f"{folder.top} has no {CONFIG_PATH}, so no [agents] app_id"
    else:
        why = f"{CONFIG_PATH} sets no [agents] app_id"
    lines = [f"refusing a write to {repo} as the host's gh login: {why}", *identity_choices(repo)]
    if once is not None:
        lines.append(once.allowed)
    return ShipmillError("\n".join(lines))


def identity(
    folder: Folder,
    agents: GhIdentity,
    reach: AppReach,
    environ: Mapping[str, str],
    home: Path,
    *,
    write: bool,
    once: OneCall | None = None,
    key: Path | None = None,
    repo: Callable[[], str | None] = lambda: None,
) -> Host | App:
    """Whom gh runs as here, by the checkout's `[agents]`: the App where it sets one; else the host's
    login, for a read, and for a write where the config or `--as-host` allows it. Any other write is
    refused, before any call. repo gives the one a refusal names, the folder's own when None; once is
    the call of a command that takes the flag"""
    host = once is not None and once.as_host
    if write:
        agents.refuse_unknown()
    refuse_as_host(agents, host)
    if folder.top is None or agents.app_id is None:
        if key is not None:
            raise ShipmillError(f"--app-key names an App's key, but no [agents] app_id is set in {CONFIG_PATH}")
        if write and agents.identity is WriteAs.NONE:
            raise owners_choice(repo() or folder.named())
        if write and agents.identity is not WriteAs.HOST and not host:
            raise no_choice(folder, agents.config, repo() or folder.named(), once)
        return Host(as_host(environ))
    if not folder.readable:
        raise ShipmillError(
            f"git can't read the checkout at {folder.top}, which sets [agents] app_id, so the App's token can't be "
            f"had; `git -C {folder.top} status` names why"
        )
    return App(agents.app_id, folder.top, reach, environ, home, key)


# -- a session's own words -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True, kw_only=True)
class Session:
    """What a session's `shipmill gh` was started with: its environment, the user's home, the home whose
    private file the leak check reads (S-081-16), its stdin, the way gh runs, and the clock its waits go by"""

    environ: Mapping[str, str]
    home: Path
    private_home: Path
    stdin: TextIO
    runs: Runs
    clock: Clock = field(default_factory=Clock)


@dataclass(frozen=True, slots=True, kw_only=True)
class Words:
    """gh run on a session's own words (spec 012), as the identity `env` names, its output passed on as it
    came. Every write is sent by `send`. `top` is the checkout whose secrets the leak check reads, None
    outside one git reads; `default` the repo gh works on when the words name none"""

    session: Session
    top: Path | None
    default: str | None
    binary: Path
    env: Mapping[str, str]
    bucket: Bucket
    body: BodyRead

    def asked(self, *args: str, env: Mapping[str, str] | None = None) -> tuple[int, str]:
        """gh's exit code and stdout for a call of shipmill's own"""
        return self.session.runs.capture([str(self.binary), *args], self.env if env is None else env)

    def read(self, *args: str) -> str:
        """What gh printed for a read a write waits on; refused, so the write isn't made, when it fails"""
        code, out = self.asked(*args)
        if code != 0:
            path = next(word for word in args[1:] if not word.startswith("-"))
            raise ShipmillError(f"gh api {path} exited {code}, so the write didn't run")
        return out

    def send(self, words: Sequence[str], speaker: Speaker | None = None, *, teed: bool = False) -> tuple[int, str]:
        """gh's exit code once it ran the words, a write's texts checked for leaks first; and what it printed,
        when teed. speaker is who decided the write: a person's own token spends no bucket of shipmill's"""
        fed = self._vetted(words)
        person = None if speaker is None else speaker.person
        env = self.env if speaker is None else speaker.env
        runs, argv = self.session.runs, [str(self.binary), *words]

        def run() -> tuple[int, str]:
            if teed:
                return runs.tee(argv, env, fed)
            return (runs.run(argv, env) if fed is None else runs.feed(argv, env, fed)), ""

        if person is not None:
            return run()
        folder = budget_folder(self.session.environ, self.session.home)
        captured = teed or fed is not None
        return run_admitted(argv, env, folder, self.bucket, self.session.clock, run, captured=captured)

    def _vetted(self, words: Sequence[str]) -> bytes | None:
        """Spec 081: the bytes the words send through stdin (`--body-file -`, `-F key=@-`, `--input -`, a gist's
        `-`), read once and checked as their UTF-8 decode, for gh to get unchanged; None when they read none.
        A write is refused when a text it sends holds a private term and its repo is public, or a secret's
        value or a known token format in any repo; and so is one whose private file doesn't load. Nothing
        turns it off (S-081-16)"""
        if is_read(words):
            return None
        private = Private.load(self.session.private_home)
        taken: list[bytes] = []  # stdin, read once however many flags name it

        def read(flag: str, path: str) -> str:
            if path != "-":
                return self.body(flag, path)
            if not taken:
                taken.append(stdin_bytes(self.session.stdin))
            return taken[0].decode("utf-8", errors="replace")

        texts = sent_texts(words, read)
        vet = Vet(
            private,
            self.top,
            functools.cache(self._visibility),
            self.env,
            referenced=functools.cache(self._referenced),
            agents=self.top is not None and _has_agents(self.top),
        )
        vet.check("shipmill gh", texts, write_repo(words, self.default))
        return taken[0] if taken else None

    def _visibility(self, repo: str) -> Visibility | None:
        """S-081-3: the repo's visibility; None when the read fails, which the check reads as public"""
        return visibility_of(*self.asked(*_visibility_of(repo)))

    def _referenced(self, repo: str) -> Visibility | None:
        """S-081-18: the visibility of a repo a text names. A 404 is an expected answer, since a path such as
        tests/test_x.py reads as owner/name, so its line is kept out of the output (#2067); any other
        failure's is printed as gh prints it, to file descriptor 2"""
        code, out, err = self.session.runs.probe([str(self.binary), *_visibility_of(repo)], self.env)
        if err and not (code != 0 and _NOT_FOUND in err):
            inherited(sys.stderr, 2, err)
        return visibility_of(code, out)


_NOT_FOUND = "(HTTP 404)"
"""How gh's error ends for a repo that doesn't exist or the token can't see"""


def _visibility_of(repo: str) -> list[str]:
    return ["api", f"repos/{repo}", "--jq", ".visibility"]


def _has_agents(top: Path) -> bool:
    """S-081-19, D-102: whether the checkout's config has an [agents] section, where a public write needs the
    private file"""
    config = top / CONFIG_PATH
    return config.is_file() and "agents" in raw(config.read_text(encoding="utf-8"), str(config))


# -- the writer ----------------------------------------------------------------------------------


type Gh = Callable[[list[str], Mapping[str, str], str | None], subprocess.CompletedProcess[str]]
"""gh run with these arguments, its own name left out, in this environment, fed this stdin"""


class Writer:
    """gh for one operation on one repo, as the identity its checkout chose. `gh` stands in for the call"""

    def __init__(
        self,
        top: Path,
        repo: str,
        command: str,
        *,
        environ: Mapping[str, str] = os.environ,
        home: Path | None = None,
        reach: AppReach,
        gh: Gh | None = None,
        once: OneCall | None = None,
    ) -> None:
        self.repo = repo
        self._top = top
        self.command = command
        self._environ = environ
        self._home = home or Path.home()
        self._reach = reach
        self._call = gh or self._through_forge
        self._once = once
        self._over: tuple[str, ...] = ()
        self._agents = identity_of(top)
        self._agents.refuse_unknown()
        self._vetted: set[str] = set()
        self._visible = functools.cache(self._visibility)
        self._env = functools.cache(self._env_of)

    def over(self, repo: str, repos: tuple[str, ...], home: str) -> Writer:
        """The writer to a listed repo of the product whose home is this checkout, with the App's one
        token over repos, those of its owner, and over the home where it has the same owner"""
        found = Writer(
            self._top, repo, self.command, environ=self._environ, home=self._home, reach=self._reach, gh=self._gh
        )
        found._over = with_home(repos, home)
        return found

    def home_repos(self, home: str) -> tuple[str, ...]:
        """The repos that the config of this component's home lists, read with the App's read token"""
        state = Git(self._top).common_dir() / "shipmill"
        component = Component(self.repo, self._agents.app_id, state)
        reach = HomeReach(self._environ, self._home, self._reach.api, self._reach.signer, self._reach.kept)
        return product_repos(home, component, reach, dt.datetime.now(dt.UTC))

    @property
    def app(self) -> bool:
        """Whether the App writes here"""
        return self._agents.app_id is not None

    @property
    def assisted(self) -> bool:
        """Whether a write goes out as the person who decided it, where they have a token"""
        return self.app and self._agents.author is Author.DECIDER

    @property
    def environ(self) -> Mapping[str, str]:
        """The caller's environment"""
        return self._environ

    def identity(self, *, write: bool = True) -> Host | App:
        """Whom a call goes out as; refused for a write no identity allows"""
        folder = Folder(self._top, self._top, True)
        return identity(
            folder,
            self._agents,
            self._reach,
            self._environ,
            self._home,
            write=write,
            once=self._once,
            repo=lambda: self.repo,
        )

    def ready(self) -> None:
        """Refuse a command that writes, before any call, where no identity allows it or the App has no
        key on this host (S-108-11)"""
        if isinstance(chosen := self.identity(), App):
            _ = chosen.key  # refused when it is not there

    def _env_of(self, write: bool) -> dict[str, str]:
        chosen = self.identity(write=write)
        if isinstance(chosen, Host):
            return chosen.env
        return chosen.env(chosen.product_token(self._over) if self._over else chosen.token(self.repo), self.repo)

    def speaker(self, decided: Decided) -> Speaker:
        """Whom a write one person decided goes out as: that person, where `[agents] author` is
        `decider` and they have a token, else the identity"""
        chosen = self.identity()
        env = self._env(True)
        if isinstance(chosen, Host) or self._agents.author is not Author.DECIDER:
            return Speaker(env)
        return chosen.speaker(decided, env)

    def read(self, *args: str) -> str:
        """gh's output for a read, made as the identity that writes"""
        if not is_read(args):
            raise ValueError(f"gh {' '.join(args[:2])} is a write")
        done = self._gh(args, self._env(False))
        if done.returncode != 0:
            raise ShipmillError(f"gh {' '.join(args[:3])} exited {done.returncode}: {said(done)}")
        return done.stdout

    def graphql(self, query: str, variables: Mapping[str, str | int]) -> dict[str, Any]:
        """GitHub's answer to a query, its errors in it for the caller to read, made as the identity
        that writes"""
        return self._answer(query, variables, self._env(False))

    def host_graphql(self, query: str, variables: Mapping[str, str | int]) -> dict[str, Any]:
        """`graphql` as the host's login, which reads repos the App's token doesn't cover"""
        return self._answer(query, variables, as_host(self._environ))

    def _answer(self, query: str, variables: Mapping[str, str | int], env: Mapping[str, str]) -> dict[str, Any]:
        args = _graphql(query, variables)
        if not is_read(args):
            raise ValueError("a mutation goes through `mutate`")
        done = self._gh(args, env)
        found = _answered(done)
        if found is None:
            raise ShipmillError(f"gh api graphql exited {done.returncode}: {said(done)}")
        return found

    def mutate(self, ref: ItemRef, mutation: str, variables: Mapping[str, str | int]) -> dict[str, Any]:
        """GitHub's answer to a mutation on ref, its errors in it: with any, nothing was written"""
        args = _graphql(mutation, variables)
        done = self._gh(args, self._env(True))
        found = _answered(done)
        return found if found is not None else self._failed(ref, args, done)

    def write(
        self, ref: ItemRef | None, args: Sequence[str], stdin: str | None = None, speaker: Speaker | None = None
    ) -> str:
        """gh's output for one write on ref, None for one that makes the item. A failure is refused, and
        one after which the write may have landed is `Unsettled`. Its text is the caller's to give marked
        and vetted, by `sent`"""
        if speaker is not None:
            speaker.say()
        done = self._gh(args, self._env(True) if speaker is None else speaker.env, stdin)
        return done.stdout if done.returncode == 0 else self._failed(ref, args, done)

    def _failed(self, ref: ItemRef | None, args: Sequence[str], done: subprocess.CompletedProcess[str]) -> NoReturn:
        what = f"gh {' '.join(args[:2])}"
        killed = done.returncode < 0  # by a signal, so nobody read GitHub's answer
        if killed or unsure(["gh", *args], done.returncode, done.stderr):
            why = f"{what} on {ref or self.repo} failed and may have gone through: {said(done)}"
            raise Unsettled(ref, why, landed=False)
        raise ShipmillError(f"{what} exited {done.returncode}: {said(done)}")

    def sent(self, body: str) -> str:
        """A body as it is sent: marked as an agent's, within GitHub's size and with no leak; refused
        otherwise. The check of one text runs once"""
        text = marked(body)
        if text in self._vetted:
            return text
        if len(text) > BODY_LIMIT:
            raise ShipmillError(
                f"the text, marked as an agent's, is {len(text):,} characters, over GitHub's limit of {BODY_LIMIT:,}",
                "shorten it",
            )
        self.vetted("the body", text)
        return text

    def vetted(self, where: str, text: str) -> None:
        """Refuse a text with a leak, one a write sends beside its body, such as a title. The check of one
        text runs once"""
        if text not in self._vetted:
            self._vet().check(self._name, [Text(where, text)], self.repo)
            self._vetted.add(text)

    def leaks(self, texts: Sequence[Text]) -> tuple[Finding, ...]:
        """What the leak check would refuse the texts for, for a caller that names every rule at once"""
        return self._vet().read(self._name, texts, self.repo).findings

    def push_leaks(self, refspec: str) -> tuple[Finding, ...]:
        """What the leak check would refuse a push of refspec to origin for, as `leaks push` reads one: a
        push that shipmill makes runs no hook"""
        sent = outgoing(Git(self._top), Push(REMOTE, (refspec,)))
        return self._vet().read(self._name, sent.texts, sent.repo, sent.placed).findings

    @property
    def _name(self) -> str:
        return f"shipmill {self.command}"

    def _vet(self) -> Vet:
        return Vet(
            Private.load(self._home),
            self._top,
            self._visible,
            self._env(False),
            referenced=self._visible,
            agents=_has_agents(self._top),
        )

    def _visibility(self, repo: str) -> Visibility | None:
        done = self._gh(_visibility_of(repo), self._env(False))
        if done.returncode != 0 and _NOT_FOUND not in done.stderr:  # a path in a text can look like a repo
            sys.stderr.write(done.stderr)
        return visibility_of(done.returncode, done.stdout)

    def _gh(
        self, args: Sequence[str], env: Mapping[str, str], stdin: str | None = None
    ) -> subprocess.CompletedProcess[str]:
        return self._call(list(args), env, stdin)

    def _through_forge(
        self, args: list[str], env: Mapping[str, str], stdin: str | None
    ) -> subprocess.CompletedProcess[str]:
        return through_forge(args, env, stdin, top=self._top, caller=self._name, home=self._home)


def through_forge(
    args: Sequence[str], env: Mapping[str, str], stdin: str | None, *, top: Path, caller: str, home: Path
) -> subprocess.CompletedProcess[str]:
    """gh run in the checkout by `forge.call`, which budgets, retries and records it"""
    found = shutil.which("gh", path=env.get("PATH", ""))
    if found is None:
        raise ShipmillError("gh is not on PATH", INSTALL)
    return call([found, *args], top, env, stdin, caller=caller, folder=lambda given: budget_folder(given, home))


def _graphql(query: str, variables: Mapping[str, str | int]) -> list[str]:
    fields = (("-F" if isinstance(value, int) else "-f", f"{name}={value}") for name, value in variables.items())
    return ["api", "graphql", "-f", f"query={query}", *(word for field in fields for word in field)]


def _answered(done: subprocess.CompletedProcess[str]) -> dict[str, Any] | None:
    """GraphQL's answer, which gh prints too when it exits 1 on the errors in it; None for no answer"""
    try:
        found = json.loads(done.stdout)
    except ValueError:
        return None
    return found if isinstance(found, dict) and (done.returncode == 0 or found.get("errors")) else None


def said(done: subprocess.CompletedProcess[str]) -> str:
    """What gh said of a failure"""
    return (done.stderr or done.stdout).strip()[:500]
