"""`state setup` for its tests: a checkout, the home folder beside it and a GitHub in process. `Setups.run` gives
the command its arguments; `writes` tells each call that changed GitHub, and the login it went out as"""

import datetime as dt
import json
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from shipmill.commands.state_setup import Machine, Setup, run
from shipmill.domain.gate.watch_release import PLUGIN
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.forge.person_login import UrllibWeb
from shipmill.forge.repo_gh import RepoGh
from shipmill.forge.writer import AppReach, OneCall, Writer
from shipmill.store.token_files import TokenFiles

from .conftest import guarded_home, inited_checkout
from .test_app import APP_ID, FakeSigner, key_file
from .test_product_token import ProductApi

REPO = "romamo/demo"
PERSON, APP = "the person", "the App"
CONFIG = 'name = "demo"\nmode = "off"\n'
AGENTS = '\n[agents]\nprompt = "/shipmill:github-issue-triage {repo}"\nmode = "headless"\n'
CALLER = "jobs:\n  prepare:\n    uses: shipmill/shipmill/.github/workflows/prepare.yml@v0\n"
INSTALLED = [{"id": PLUGIN, "scope": "user", "version": "0.80.0"}]


@dataclass
class FakeHub:
    """GitHub's answers to setup's calls. Any other call fails the test"""

    labels: list[str] = field(default_factory=list)
    deletes: str = "true"
    takes: str = "true"  # what the setting reads once it is patched
    kind: str = "User"
    login: str = "romamo"
    archived: tuple[str, ...] = ()
    others: dict[str, str | None] = field(default_factory=dict)  # the owner's other repos, each with its config
    down: tuple[str, ...] = ()  # the repos whose config GitHub answers with a 502
    refuses: tuple[str, ...] = ()  # the labels it won't create
    raced: tuple[str, ...] = ()  # the labels another run creates first
    calls: list[list[str]] = field(default_factory=list)
    writes: list[tuple[str, str]] = field(default_factory=list)

    def answer(self, args: Sequence[str], who: str) -> tuple[int, str, str]:
        words = list(args)
        self.calls.append(words)
        if words[:2] == ["label", "create"]:
            return self._create(words, who)
        assert who == PERSON, words
        if "PATCH" in words:
            assert words[3] == f"repos/{REPO}" and "delete_branch_on_merge=true" in words
            self.writes.append((who, "delete_branch_on_merge"))
            self.deletes = self.takes
            return 0, f"{self.deletes}\n", ""
        path = next(
            word for word in words[1:] if "/" in word and not word.startswith(("Accept", ".")) or word == "user"
        )
        if path == f"repos/{REPO}/labels?per_page=100":
            return 0, "".join(f"{name}\n" for name in self.labels), ""
        if path == f"repos/{REPO}":
            return 0, f"{self.deletes}\n", ""
        if path == "user":
            return 0, f"{self.login}\n", ""
        if path == "users/romamo":
            return 0, f"{self.kind}\n", ""
        if path.partition("?")[0] in ("user/repos", "orgs/romamo/repos", "users/romamo/repos"):
            names = [REPO, *self.others]
            return 0, "".join(f"{json.dumps([name in self.archived, name])}\n" for name in names), ""
        name = path.removeprefix("repos/").removesuffix("/contents/.github/shipmill.toml")
        assert name in self.others, words
        if name in self.down:
            return 1, "", "gh: Bad Gateway (HTTP 502)"
        text = self.others[name]
        return (1, "", "gh: Not Found (HTTP 404)") if text is None else (0, text, "")

    def _create(self, words: list[str], who: str) -> tuple[int, str, str]:
        name = words[2]
        assert words[3:5] == ["-R", REPO] and "--color" in words and "--description" in words
        if name in self.refuses:
            return 1, "", "gh: Validation Failed (HTTP 422)"
        self.labels.append(name)
        if name in self.raced:
            return 1, "", f'label with name "{name}" already exists'
        self.writes.append((who, name))
        return 0, "", ""


@dataclass
class Setups:
    """A checkout of REPO at root, and what the command runs with there"""

    root: Path
    home: Path
    hub: FakeHub
    environ: dict[str, str]
    installs: object = None
    host: list[WatchRow] = field(default_factory=list)  # the watch's rows of the host
    listings: int = 0  # how often the installs were read

    @classmethod
    def at(cls, tmp_path: Path, config: str | None = CONFIG, hub: FakeHub | None = None) -> Setups:
        root = inited_checkout(tmp_path / "demo", f"https://github.com/{REPO}.git").root
        found = cls(root, guarded_home(tmp_path / "home"), hub or FakeHub(), {}, INSTALLED)
        if config is not None:
            found.write(".github/shipmill.toml", config)
        found.write(".github/workflows/release.yml", CALLER)
        found.environ["SHIPMILL_APP_KEY"] = str(key_file(tmp_path))
        return found

    def write(self, name: str, text: str) -> None:
        (self.root / name).parent.mkdir(parents=True, exist_ok=True)
        (self.root / name).write_text(text, encoding="utf-8")

    def files(self) -> dict[str, bytes]:
        """Every file of the checkout but git's own"""
        found = (path for path in self.root.rglob("*") if path.is_file() and ".git" not in path.parts)
        return {path.relative_to(self.root).as_posix(): path.read_bytes() for path in found}

    def person(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, *self.hub.answer(cmd[1:], PERSON))

    def writes_as(self, args: list[str], env: Mapping[str, str], stdin: str | None) -> subprocess.CompletedProcess[str]:
        """gh as a `Writer` calls it: with an App's token, or with the person's own login"""
        assert stdin is None
        return subprocess.CompletedProcess(args, *self.hub.answer(args, APP if env.get("GH_TOKEN") else PERSON))

    def writer(self, top: Path, repo: str, command: str, *, once: OneCall | None = None) -> Writer:
        api = ProductApi(installs={REPO: 55}, now=dt.datetime.now(dt.UTC))
        reach = AppReach(api, FakeSigner(), UrllibWeb(), TokenFiles())
        environ, home = self.environ, self.home
        return Writer(top, repo, command, environ=environ, home=home, reach=reach, gh=self.writes_as, once=once)

    def listed(self) -> object:
        self.listings += 1
        return self.installs

    @property
    def machine(self) -> Machine:
        def gh(top: Path) -> RepoGh:
            return RepoGh(top, self.person)

        return Machine(self.home, gh, self.writer, self.listed, lambda repo, top, home: self.host)

    def run(self, *flags: str) -> Setup:
        return run([REPO, "--repo", str(self.root), *flags], self.machine)

    def details(self, *flags: str) -> dict[str, str]:
        """Each row's detail by its state"""
        return {row.state.value: row.detail for row in self.run(*flags).rows}


def with_app(agents: str = AGENTS) -> str:
    return f"{agents}app_id = {APP_ID}\n"
