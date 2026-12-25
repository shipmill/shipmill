"""The one way an operation writes to GitHub. It chooses whom a write goes out as (`identity`), marks
a body as an agent's, checks its size and leaks, and runs gh by `forge.call`, which knows how each
kind of write is retried. It holds no rule about what a text says.

`shipmill gh` takes its identity here too, so the choice has one copy"""

import datetime as dt
import functools
import json
import os
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

from shipmill import cli_command
from shipmill.agents import GhIdentity, gh_identity_of, identity_choices
from shipmill.app import (
    CACHE,
    Api,
    NotInstalled,
    Openssl,
    Signer,
    UrllibApi,
    app_login,
    app_token,
    product_cache,
    product_token,
    require_key,
    session_key,
    with_home,
)
from shipmill.app_login import AsApp, UrllibWeb, UserLogin, Web, decider_token
from shipmill.app_login import Writer as Person
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.grammar import GITHUB_ORIGIN
from shipmill.domain.items.hub import Unsettled
from shipmill.domain.leaks import Finding, Text, Visibility
from shipmill.domain.marks.agent_marker import BODY_LIMIT, marked
from shipmill.domain.reference import ItemRef
from shipmill.forge.call_ledger import host_ledger
from shipmill.forge.call_path import BUCKET_ENV, call
from shipmill.forge.gh_kind import is_read, unsure
from shipmill.forge.push import Push, outgoing
from shipmill.forge.repo_gh import INSTALL
from shipmill.forge.vet import Vet
from shipmill.forge.visibility import visibility_of
from shipmill.gitrepo import REMOTE, Git
from shipmill.policy.agents import Author, WriteAs
from shipmill.policy.private_file import Private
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


# -- whom a write goes out as --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AppReach:
    """What the App is reached through besides gh: GitHub's REST API, openssl for its JWT, and
    github.com for the refresh of a person's token"""

    api: Api
    signer: Signer
    web: Web

    @classmethod
    def real(cls) -> AppReach:
        return cls(UrllibApi(), Openssl(), UrllibWeb())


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

    def named(self) -> str:
        """The folder as a refusal names it: the checkout's GitHub repo, else its path"""
        if self.top is None:
            return f"the folder {self.root} (no git checkout)"
        git = Git(self.top)
        asked = self.readable and git.ok("remote", "get-url", "origin")
        found = GITHUB_ORIGIN.search(git.run("remote", "get-url", "origin").strip()) if asked else None
        return str(self.top) if found is None else found[1]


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

    def _login(self) -> str:
        """The App's bot login, `<slug>[bot]`, read once"""
        return app_login(self._reach.signer, self._reach.api)(self.app_id, self.key)

    def bucket(self, repo: str) -> Bucket:
        return Bucket.app(self.app_id, repo.partition("/")[0])

    def token(self, repo: str) -> str:
        """The App's installation token for the repo, the cached one while it lasts"""
        cache = Git(self._top).common_dir() / "shipmill" / CACHE
        try:
            return app_token(cache, repo, self.app_id, self.key, self._clock(), self._reach.signer, self._reach.api)
        except NotInstalled as exc:
            raise ShipmillError(f"{exc}; install it with `{cli_command()} app-install {repo}`") from None

    def product_token(self, repos: tuple[str, ...]) -> str:
        """The App's token over a product's repos of one owner, the cached one while it lasts"""
        cache = Git(self._top).common_dir() / "shipmill" / product_cache(repos[0].partition("/")[0])
        try:
            return product_token(
                cache, repos, self.app_id, self.key, self._clock(), self._reach.signer, self._reach.api
            )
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
            person = decider_token(self.app_id, login, self._home, self._reach.api, self._reach.web, self._clock())
        except AsApp as exc:
            return Speaker(dict(env), None, f"author: the App; {exc}")
        return Speaker(as_person(env, person.token.access_token), person, f"author: `@{login}`, who {decided.why}")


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
        reach: AppReach | None = None,
        gh: Gh | None = None,
        once: OneCall | None = None,
    ) -> None:
        self.repo = repo
        self._top = top
        self.command = command
        self._environ = environ
        self._home = home or Path.home()
        self._reach = reach or AppReach.real()
        self._call = gh or self._through_forge
        self._once = once
        self._over: tuple[str, ...] = ()
        self._agents = gh_identity_of(top)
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
            raise ShipmillError(f"gh {' '.join(args[:3])} exited {done.returncode}: {_said(done)}")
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
            raise ShipmillError(f"gh api graphql exited {done.returncode}: {_said(done)}")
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
            why = f"{what} on {ref or self.repo} failed and may have gone through: {_said(done)}"
            raise Unsettled(ref, why, landed=False)
        raise ShipmillError(f"{what} exited {done.returncode}: {_said(done)}")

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
        config = self._top / CONFIG_PATH
        return Vet(
            Private.load(self._home),
            self._top,
            self._visible,
            self._env(False),
            referenced=self._visible,
            agents=config.is_file() and "agents" in raw(config.read_text(encoding="utf-8"), str(config)),
        )

    def _visibility(self, repo: str) -> Visibility | None:
        done = self._gh(["api", f"repos/{repo}", "--jq", ".visibility"], self._env(False))
        if done.returncode != 0 and "(HTTP 404)" not in done.stderr:  # a path in a text can look like a repo
            sys.stderr.write(done.stderr)
        return visibility_of(done.returncode, done.stdout)

    def _gh(
        self, args: Sequence[str], env: Mapping[str, str], stdin: str | None = None
    ) -> subprocess.CompletedProcess[str]:
        return self._call(list(args), env, stdin)

    def _through_forge(
        self, args: list[str], env: Mapping[str, str], stdin: str | None
    ) -> subprocess.CompletedProcess[str]:
        found = shutil.which("gh", path=env.get("PATH", ""))
        if found is None:
            raise ShipmillError("gh is not on PATH", INSTALL)
        return call(
            [found, *args],
            self._top,
            env,
            stdin,
            caller=self._name,
            folder=lambda given: host_ledger(given, self._home).folder.parent,
        )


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


def _said(done: subprocess.CompletedProcess[str]) -> str:
    return (done.stderr or done.stdout).strip()[:500]
