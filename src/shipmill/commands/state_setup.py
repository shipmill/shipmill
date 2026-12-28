"""`shipmill state setup`: what a repository still needs before the shipmill skills can triage, land and release
it on their own, a row for each part, and with `--fix` the parts that need no decision made.

It reads the checkout's working tree, so it tells what a config not yet committed leaves open. Without `--fix`
it writes nothing. With it, `ops.setup` writes three things: the labels the repository lacks, the plugin's lines
of `.claude/settings.json` and the setting that deletes a merged branch. A label is created as the identity
[agents] names, and as the person's own login only where the config has no [agents]; where [agents] names no
identity, nothing is written. A row that needs a decision, or a change in the person's home folder, is left to
them"""

import datetime as dt
import functools
import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands._state_setup.config_rows import (
    Config,
    Sibling,
    agents_rows,
    changelog_rows,
    identity_row,
    product_row,
    release_row,
    runner_rows,
)
from shipmill.commands._state_setup.host_rows import (
    Watched,
    branch_row,
    gate_rows,
    labels_row,
    plugin_rows,
    skill_rows,
)
from shipmill.commands._state_setup.row import Row
from shipmill.commands.frame import MakeWriter, own_writer
from shipmill.commands.state_watch import Asked
from shipmill.commands.state_watch import read as read_watch
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.forge.repo_gh import RepoGh
from shipmill.forge.setup_hub import PersonGh, SetupHub
from shipmill.forge.writer import OneCall, Writer
from shipmill.host import repo_checkout, watch_checkout
from shipmill.host.setup_tree import SetupTree, app_keys, installs
from shipmill.host.skills import skills_dir
from shipmill.ops.setup import Lacking, fix, settings_fix
from shipmill.policy.agents import Plugin
from shipmill.policy.plugin_settings import PluginSettings
from shipmill.policy.wanted_labels import wanted_labels
from shipmill.store import watch_host

NAME = "state setup"
HELP = "what a repo still needs before shipmill's skills can run it; --fix makes the parts that need no decision"


@dataclass(frozen=True, slots=True)
class Setup(ops.Result):
    """Whether a row needs action, and the rows"""

    repo: str
    action: bool
    rows: tuple[Row, ...]


def watched(repo: str, root: Path, home: Path) -> Watched:
    """This host's plugin installs and user skills, as `state watch --host shipmill` reads them"""
    found = read_watch(Asked(repo, host="shipmill"), root, dt.datetime.now(dt.UTC), home)
    return [(str(row["state"]), f"{row['subject']}: {row['detail']}") for row in found.rows]


@dataclass(frozen=True)
class Machine:
    """What the command reads and writes through beside the checkout, each a parameter a test passes (D-208)"""

    home: Path = field(default_factory=Path.home)
    gh: Callable[[Path], RepoGh] = RepoGh
    writer: MakeWriter = own_writer
    installs: Callable[[], object] = lambda: installs(os.environ)
    watched: Callable[[str, Path, Path], Watched] = watched


def siblings_of(person: PersonGh) -> tuple[Sibling, ...]:
    """The owner's other repositories; one whose config GitHub doesn't give says why"""
    found = []
    for name in person.owned():
        try:
            found.append(Sibling.of(name, person.config_of(name)))
        except ShipmillError as exc:
            found.append(Sibling(name, unread=str(exc).splitlines()[0][:200]))
    return tuple(found)


def writer_of(machine: Machine, top: Path, repo: str, config: Config | None) -> Writer:
    """The writer of the labels: the identity [agents] names, or the person's login with no [agents]"""
    as_person = config is None or config.settings.agents is None
    once = OneCall(NAME, (repo, "--fix"), as_host=True) if as_person else None
    return machine.writer(top, repo, NAME, once=once)


def gate_folder(repo: str, home: Path) -> Path | None:
    """Where the repository's gate runs on this Mac, None without its launchd job"""
    job = watch_host.gate_plist(repo, home)
    if job is None:
        return None
    folder = job.get("WorkingDirectory")
    if not isinstance(folder, str) or not folder:
        raise ShipmillError(f"the launchd job for {repo} has no WorkingDirectory")
    return Path(folder)


def read(asked: RepoName, root: Path, *, fixed: bool = False, machine: Machine | None = None) -> Setup:
    """The rows of the repository, whose checkout root is in. When fixed, what needs no decision is made, once
    everything a refusal could come from is read, and the rows are those left"""
    machine = machine or Machine()
    top, git = repo_checkout.top_of(root, {}, f"shipmill {NAME}")
    repo = repo_checkout.repo_of(top, git, str(asked), f"shipmill {NAME}")
    tree, person = SetupTree(top), PersonGh(repo, machine.gh(top))
    text = tree.config()
    config = None if text is None else Config.of(text, repo)
    agents = None if config is None else config.settings.agents
    mode = Plugin.HOST if agents is None else agents.plugin
    plugin = PluginSettings.of(tree.settings())
    wanted, have = wanted_labels(None if config is None else config.settings), person.labels()
    missing = tuple(label for label in wanted if label.name not in have)
    deletes = person.deletes_branches()
    host = machine.watched(repo, top, machine.home)
    main = watch_checkout.project_folder(top, os.environ)
    siblings = functools.cache(lambda: siblings_of(person))
    of_config = (
        release_row(config, tree.workflow),
        *agents_rows(config, watch_host.skill_names(skills_dir()), person.login),
        identity_row(config, app_keys(machine.home), siblings),
        product_row(repo, config, siblings),
    )
    warnings = (
        *runner_rows(config, tree.workflow),
        *changelog_rows(config, tree.rules()),
        *gate_rows(repo, main, gate_folder(repo, machine.home), watch_checkout.gate_home(repo, machine.home)),
    )
    if fixed:
        edited = settings_fix(mode, plugin)
        fix(SetupHub(person, writer_of(machine, top, repo, config)), tree, Lacking(edited, missing, not deletes))
        plugin, missing, deletes = edited or plugin, (), True
    rows = (
        *of_config,
        *plugin_rows(mode, plugin, machine.installs, main, host),
        *skill_rows(host),
        labels_row(wanted, missing),
        branch_row(deletes),
        *warnings,
    )
    return Setup(NAME, repo, any(row.action for row in rows), rows)


def run(argv: Sequence[str], machine: Machine | None = None) -> Setup:
    parser = arguments(NAME, "Print what a repo still needs before shipmill's skills can run it. Exit 1 when it does.")
    parser.add_argument("name", metavar="owner/name", help="the GitHub repo")
    parser.add_argument("--repo-dir", type=Path, dest="repo", help="the same as --repo")
    parser.add_argument(
        "--fix",
        action="store_true",
        help="create the missing labels, turn on deleting merged branches, and enable the plugin in"
        ' .claude/settings.json under [agents] plugin = "repo", or take it out of there under "host"',
    )
    args = parser.parse_args(argv)
    try:
        name = RepoName(args.name)
    except ShipmillError as exc:
        parser.error(str(exc))
    return read(name, args.repo, fixed=args.fix, machine=machine)
