"""shipmill: release lanes driven by a hand-written CHANGELOG.

  doctor          check that the repository is ready for the bot
  deprecations    read-only: which connected repos still rely on each deprecated key or reading
                  (spec 047, D-63), each with its migrating upgrade's state there, read from each
                  repo's config on its default branch and its shipmill-upgrade issues; the repos of
                  this host's gate jobs, or --repo owner/name (repeatable) and --fleet FILE, with
                  --host adding the gate jobs' back; <id> for one deprecation; --json for one object
  init            write a starting policy, the calling workflow, and changelog.d/README.md for changelog
                  fragments (--no-fragments: no fragments; --operate: only the operate workflow,
                  adding rollback and each deploy.<env> to the existing policy's [autonomy];
                  --downstream: only the downstream tests workflow, for a policy with [downstream];
                  --caller: only the calling workflow, from the existing policy; --runs-on: the
                  release jobs' runner, or with --operate the operate job's, a label or a JSON
                  list of labels); the calling workflow's
                  schedule is the one the policy's triggers need
  gate            start a Claude Code session for the repo only when its state needs one; each tick,
                  held or not, prunes the worktrees that landed, as `worktrees --prune` does
  worktrees       list the repository's worktrees, each REMOVABLE once its work landed, or KEPT and why;
                  --prune removes the REMOVABLE ones and their local branches, keeping a branch
                  whose commits aren't proven landed
  app-token       print a GitHub App installation token limited to one repo, cached while it has
                  10 minutes left (in the checkout, else under $XDG_CACHE_HOME/shipmill);
                  --git-credential answers as git's credential helper; --permission NAME=ACCESS,
                  repeatable, asks for those permissions alone, cached apart (D-90); --product, in
                  the product's home repo, prints the coordinator's token over the listed repos
                  of the repo's owner (spec 038)
  gh              run gh with the arguments that follow, as the repo's GitHub App when
                  [agents] app_id is set (the token limited to gh's -R/--repo, else origin's
                  repo); exits with gh's code. Without app_id a read runs as the host's gh
                  login and a write exits 2 unless [agents] identity = "host" or a leading
                  --as-host allows it (spec 037). Every gh call that writes in an agent
                  session goes through it. A leading --product OWNER/NAME runs it with the
                  coordinator's token, refusing commands that write code or pull requests (D-47);
                  in a component, with a read-only token over its product's other repos (D-84).
                  `issue|pr comment <n> --status` writes the item's one status comment, creating
                  it once and editing it after (spec 090)
  state           run a skill's state reader with its arguments, untouched: `state triage|upstream|watch|
                  intake|setup ...` prints what triage_state.py and the others print and exits with its
                  code; --help is the script's usage (spec 148)
  script          run any other skill script the same way, by its stem with - for _: `script pr-gate ...`,
                  `script specs check` (spec 148)
  app-create      create the gate's GitHub App in one click: owner and visibility planned from the
                  repos holding .github/shipmill.toml, the key saved with mode 0600
  app-install     guide installing the App on more repos: the App's Install App page and what to pick
  app-login       let the App write as you (spec 051): GitHub's device flow for [agents] app_id's App,
                  your user access token and refresh token stored in
                  ~/.config/shipmill/user-<app_id>-<login>.json with mode 0600; prints the login
  app-logout      delete a login's stored user token and revoke it (with SHIPMILL_APP_CLIENT_SECRET
                  set), else say where to revoke the App in GitHub's settings; exit 1 unrevoked
  goal-plan       relay the maintainer's answer to a goal's plan issue (spec 107); not a release's plan
                  (`plan`) nor the plan rows (`product plans`)
  spec            open a spec's pull request (spec 053): `spec open docs/specs/NNN-<slug>.md --issue N`
                  checks first (the path, specs.py check, status approved, #N an open issue, no
                  spec/NNN-<slug> on origin but an earlier run's) and writes nothing on a failure;
                  then pushes spec/NNN-<slug> from origin's default branch with one commit of the
                  spec and each --with PATH, opens the pull request whose body starts "Spec for #N"
                  (then --body-file's text), comments the feature verdict holding #N on it, and
                  prints its URL; run again, it finishes what a failed run left; it never files the
                  feature issue

Exit codes: 0 done (a plan may skip); 1 doctor found a failure, status found a row that needs
action, factory found a problem or a check that failed to run, app-create or app-install left
a repo without the App, app-logout deleted a token it couldn't revoke, or deprecations found a
repo relying on a deprecation; 2 bad input or a refused state, such as an edit of a file its
check refuses, or a repo deprecations can't read.
"""

import argparse
import datetime as dt
import importlib
import importlib.metadata
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from functools import partial
from pathlib import Path
from typing import TextIO

from shipmill import (
    agent_as_person,
    cli_command,
    deprecations,
    deprecations_report,
    operations,
    refused,
    script_commands,
    status,
)
from shipmill.commands import entry
from shipmill.doctor import (
    LeakProbe,
    doctor,
    gitleaks_version,
    identity_on_host,
    job_every,
    product_on_host,
    read_plugin_rows,
    repo_visibility,
    session_app_on_host,
    trust_on_host,
)
from shipmill.domain.gate.app_tokens import product_cache
from shipmill.domain.gate.credential import ClaudeAuth, Token
from shipmill.domain.gate.launchd_job import SANDBOX_FLAG
from shipmill.domain.grammar import RepoName
from shipmill.domain.release.health import Http, Unreachable
from shipmill.errors import ReleaseError
from shipmill.forge import gh_call
from shipmill.forge.app_api import Api, UrllibApi
from shipmill.forge.branch_rules import GhRules
from shipmill.forge.command import run_command
from shipmill.forge.downstream_app import app_on_host
from shipmill.forge.downstream_setup import GhReader, Reader
from shipmill.forge.gh_call import Execute
from shipmill.forge.health_http import UrllibHttp
from shipmill.forge.writer import Writer as ForgeWriter
from shipmill.github import (
    GhCli,
    GitHub,
)
from shipmill.host.app_key import Openssl, Signer
from shipmill.host.claude import (
    inspect,
    preflight_auth,
)
from shipmill.host.git import Git, state_dir
from shipmill.host.hook_test import HookTest, run_hook, self_test
from shipmill.host.origin_head import state_folder
from shipmill.item_rules import RulesFailed
from shipmill.leaks import (
    LeakRefused,
    account_home,
)
from shipmill.ops.required_contexts import RulesReader
from shipmill.roles import LoginReader
from shipmill.store.gate_job import gate_cli_of
from shipmill.store.gates import job_credential
from shipmill.store.launchd_jobs import gate_repos, job_arguments, read_job


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="shipmill", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="the repository checkout (default: .)")
    parser.add_argument(  # S-031-25: what watch_state.py asks a shipmill on PATH (#583)
        "--version", action="version", version=f"shipmill {importlib.metadata.version('shipmill')}"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("doctor", help="check that the repository is ready for the bot")
    p.add_argument(
        "--app-key",
        type=Path,
        help="with [downstream]: the App's private key, to check its installation on each downstream"
        " (default: ~/.config/shipmill/app-<app_id>.pem when it exists)",
    )
    p.add_argument(
        "--sandbox",
        action="store_true",
        help=f"check the sandbox as `{cli_command()} gate --sandbox` runs it, for a gate that isn't this host's"
        " launchd job (a launchd job's --sandbox is read from the job; spec 087)",
    )

    p = sub.add_parser(
        "deprecations",
        help="print which connected repos still rely on each deprecated key, with its upgrade's state (spec 047)",
    )
    p.add_argument("id", nargs="?", help="one deprecation's id, such as agents-prs (default: every one)")
    p.add_argument(
        "--repo",
        dest="repos",
        action="append",
        default=[],
        metavar="owner/name",
        help="a repo to read, repeatable; with --fleet, instead of this host's gate jobs' repos",
    )
    p.add_argument("--fleet", type=Path, metavar="FILE", help="github-ship-watch's fleet file: the repos to read")
    p.add_argument("--host", action="store_true", help="read this host's gate jobs' repos too, with --repo or --fleet")
    p.add_argument("--json", action="store_true", help="print the report as one JSON object")

    for group in script_commands.COMMANDS:  # spec 148: main hands both to script_commands before parsing
        p = sub.add_parser(group, add_help=False, help=script_commands.HELP[group])
        p.add_argument("words", nargs=argparse.REMAINDER)
    return parser


def main(
    argv: list[str],
    github: GitHub | None = None,
    http: Http | None = None,
    api: Api | None = None,
    signer: Signer | None = None,
    stdin: TextIO | None = None,
    state: Execute | None = None,
    environ: Mapping[str, str] | None = None,
    home: Path | None = None,
    downstream_reader: Reader | None = None,
    login: LoginReader | None = None,
    deprecation_reads: deprecations_report.Reads | None = None,
    today: dt.date | None = None,
    now: dt.datetime | None = None,
    rules_reader: RulesReader | None = None,
    git_env: Mapping[str, str] | None = None,
    gh_writer: Callable[..., ForgeWriter] = ForgeWriter,
) -> int:
    """github stands in for gh, http for the health checks, api for GitHub's REST API,
    signer for openssl, stdin for git's credential request, state for watch_state.py (and
    doctor's AGENT_AS_PERSON read), environ for this process's env, home for the user's home,
    downstream_reader for
    what doctor reads of the secrets and the downstream workflows, login for the
    host's gh login, deprecation_reads for what `deprecations` reads of each repo and
    today for the date its report names (spec 047), now for the moment a command reads
    the clock at, rules_reader for the branch rules doctor's landing row reads (spec 054), git_env
    for the variables `queue`'s refusal runs its checkout's git with over this process's
    environment, apart from environ (D-208), and gh_writer for what a gate's tick writes a status
    comment through, as tests pass fakes"""
    refused.begin()  # each refused key is said once per command, however often it loads the config
    direct = script_commands.split(argv)
    if direct is not None:  # spec 148: every word after `state` or `script` is the script's, unparsed
        return script_commands.run(*direct)
    queue = _queue_dropped(argv, git_env)
    if queue is not None:  # S-161-17: a dropped command, before parsing and any read
        print(f"shipmill: {queue}", file=sys.stderr)
        return 2
    args = _parser().parse_args(argv)
    if args.command in script_commands.COMMANDS:  # after an option, such as `--repo PATH state ...`
        raise ReleaseError(f"{args.command} comes first, as in `shipmill {args.command} <name> <its arguments>`")
    root: Path = args.repo.resolve()
    env = environ if environ is not None else os.environ
    user_home = home if home is not None else Path.home()
    # S-081-16: the private file's home is the account's, never $HOME, which a session can set
    private_home = home if home is not None else account_home()

    if args.command == "deprecations":  # reads GitHub only, never the checkout's config (spec 047)
        reads = deprecation_reads or deprecations_report.GhReads(state or _run_gh)
        return _deprecations(args, reads, user_home, today or dt.datetime.now(dt.UTC).date())
    if args.command == "doctor":
        slug = _doctor_repo(root)
        plugins = None if slug is None else (lambda: read_plugin_rows(slug, root))
        people = (
            None
            if slug is None
            else (lambda app_id: agent_as_person.read(slug, state or _run_gh, dt.datetime.now(dt.UTC), app_id))
        )
        hooks = _hook_test(root, env, user_home)
        has_gh = shutil.which("gh") is not None
        key: Path | None = None if args.app_key is None else args.app_key.expanduser()
        hub_api, hub_signer = api or UrllibApi(), signer or Openssl()
        job = None if slug is None or sys.platform != "darwin" else read_job(slug, user_home)
        job_args = None if job is None else job_arguments(job)
        checks = doctor(
            root,
            github or (GhCli(root) if has_gh else None),
            plugins,
            people,
            slug,
            hooks=hooks,
            auth=_claude_auth(env),
            # S-100-18, S-100-23: the job's credential, its key refused unopened without --sandbox;
            # without a slug there is no job, so the repo is never named
            credential=lambda: job_credential(job_args, user_home, slug or "<owner/repo>", inspect),
            launchd_job=job is not None,
            launchd_every=None if job is None else job_every(job),  # S-102-15
            downstream=downstream_reader or (GhReader(root) if has_gh else None),
            app=app_on_host(key, user_home, hub_signer, hub_api, lambda: dt.datetime.now(dt.UTC)),
            gate_cli=None if slug is None else (lambda: gate_cli_of(slug, state_folder(root), user_home)),
            pypi=lambda url: _pypi_status(url, http),
            product=product_on_host(
                key,
                user_home,
                lambda owner: state_dir(Git(root)) / product_cache(owner),
                hub_signer,
                hub_api,
                lambda: dt.datetime.now(dt.UTC),
            ),
            home_reader=GhReader(root) if has_gh else None,
            home=user_home,
            session_app=session_app_on_host(key, user_home, hub_signer, hub_api, lambda: dt.datetime.now(dt.UTC)),
            rules=lambda: rules_reader or (GhRules(root) if has_gh else None),
            leaks=LeakProbe(private_home, gitleaks_version, lambda: repo_visibility(root, slug)),
            identity=identity_on_host(key, user_home, hub_signer, hub_api, lambda: dt.datetime.now(dt.UTC)),
            sandboxed=args.sandbox or (job is not None and SANDBOX_FLAG in job_arguments(job)),  # spec 087
            # D-223: whether the gate's token reads a person's permission, the host's gh login's
            trust=trust_on_host(
                key, user_home, hub_signer, hub_api, lambda: dt.datetime.now(dt.UTC), lambda: _login_or_none(root)
            ),
        )
        for check in checks:
            print(f"{check.status} {check.name}: {check.detail}")
        return 1 if any(c.status == "FAIL" for c in checks) else 0
    raise ReleaseError(f"no command {args.command!r}")  # the parser lets no other through


def _hook_test(root: Path, environ: Mapping[str, str], home: Path) -> Callable[[], HookTest]:
    """Spec 026's self-test for a session in root, looking programs up on environ's PATH; its
    `claude plugin list --json` read runs with SWITCH_TIMEOUT, so a hung one is an unread test
    and never holds the tick (#2594)"""
    path = environ.get("PATH", "")

    def which(name: str) -> str | None:
        return shutil.which(name, path=path)

    return partial(self_test, root, _switch_run, run_hook, which, home, environ)


def _claude_auth(environ: Mapping[str, str]) -> Callable[[Token | None], ClaudeAuth]:
    """#500's preflight, with claude looked up on environ's PATH; with a token, spec 035's"""
    program = shutil.which("claude", path=environ.get("PATH", ""))
    return preflight_auth(environ, program)


PYPI_TIMEOUT = 15.0  # seconds the gate waits for PyPI's answer (S-031-24)


def _pypi_status(url: str, http: Http | None = None) -> int:
    """PyPI's HTTP status for url; ReleaseError when no answer comes back"""
    try:
        return (http or UrllibHttp()).get(url, PYPI_TIMEOUT).status
    except Unreachable as exc:
        raise ReleaseError(f"{url}: {exc}") from None


# seconds doctor's `claude plugin list --json` read gets, as the gate's (#2594)
SWITCH_TIMEOUT = 120.0


def _switch_run(cmd: list[str], cwd: Path) -> str:
    """run_command with SWITCH_TIMEOUT: a hung read or probe fails like any other (#2497)"""
    return run_command(cmd, cwd, timeout=SWITCH_TIMEOUT)


# S-160-3 (D2): the kinds no session writes that each operation's own route composes, which
# WRITER_BY_OPERATION passes on that route alone; the status comment's is `--status`'s own


def _run_gh(cmd: list[str], env: Mapping[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """A report's own gh reads, run once more on a transient error (#2117)"""
    return gh_call.run(cmd, env=env)


def _login_or_none(root: Path) -> str | None:
    """The host's gh login, None when gh can't tell it (D-223's doctor row then checks nothing)"""
    from shipmill.commands.gate import host_login  # noqa: PLC0415 - doctor's alone, off the CLI's start-up

    try:
        return host_login(root)
    except ReleaseError:
        return None


def _deprecations(args: argparse.Namespace, reads: deprecations_report.Reads, home: Path, today: dt.date) -> int:
    """Spec 047: which repos rely on each deprecation, or on <id>'s alone. The repos are --repo's
    and --fleet's, with this host's gate jobs' under --host, else the gate jobs' alone. Exit 0
    when none relies, 1 when one does; a repo that can't be read, or none to read, raises (exit 2)"""
    asked = deprecations_report.asked_about(
        None if args.id is None else deprecations.find(deprecations.DeprecationId(args.id))
    )
    named = [RepoName(r) for r in args.repos]
    if args.fleet is not None:
        named += deprecations_report.fleet_repos(args.fleet)
    if args.host or not named:
        named += [RepoName(r) for r in gate_repos(home)]
    found = deprecations_report.report(named, asked, reads)
    sys.stdout.write(found.json() if args.json else found.text(today))
    return found.code


def _refused_or_none(root: Path) -> tuple[refused.Refusal, ...]:
    """S-052-11: the checkout config's refused keys, for the --json of a command that reports a
    config it can't read in its own record (the gate's tick): none then,
    rather than exit 2 before that record prints"""
    try:
        return refused.in_checkout(root)
    except status.CHECK_FAILURES:
        return ()


def _doctor_repo(root: Path) -> str | None:
    """The repo doctor reads the plugin's installs for: the origin's, or None without a GitHub
    origin, which doctor's remote check reports"""
    return _known_origin(root)


def _known_origin(root: Path) -> str | None:
    """The checkout's GitHub origin as owner/name, or None without an origin remote or one on
    GitHub"""
    try:
        return _origin_repo(root)
    except ReleaseError:  # no origin remote
        return None


def _origin_repo(root: Path, git_env: Mapping[str, str] | None = None) -> str | None:
    """The checkout's GitHub origin as owner/name, or None outside a GitHub checkout; git_env
    is the environment git runs with over this process's (D-208)"""
    if not (root / ".git").exists():
        return None
    url = _git(root, git_env).run("remote", "get-url", "origin").strip()
    found = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", url)
    return found.group(1) if found else None


def _git(root: Path, env: Mapping[str, str] | None = None) -> Git:
    """Git at root, running with env over this process's environment; None or empty adds none,
    so git runs as Git(root) does (D-208)"""
    git = Git(root)
    git.env.update(env or {})
    return git


PLAIN_SLUG = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


def _queue_dropped(argv: Sequence[str], git_env: Mapping[str, str] | None = None) -> str | None:
    """S-161-17, D-205: `queue`'s refusal, naming the gate's own listing; None when the command
    is another. Read from argv, as `queue` is no command the parser lists. The repo is the slug
    given after `queue`, else the --repo checkout's GitHub origin (#3086 N-2, one local git
    read, no GitHub read), else `owner/name`"""
    rest, checkout = list(argv), "."
    while rest and rest[0].startswith("--repo"):  # the one option before a command
        _, joined, value = rest[0].partition("=")
        if joined:  # --repo=PATH
            checkout, rest = value, rest[1:]
        else:  # --repo PATH
            checkout, rest = (rest[1] if len(rest) > 1 else checkout), rest[2:]
    if not rest or rest[0] != "queue":
        return None
    repo = next((word for word in rest[1:] if PLAIN_SLUG.fullmatch(word)), None)
    if repo is None:
        try:
            repo = _origin_repo(Path(checkout).resolve(), git_env)
        except ReleaseError:  # no origin remote: the placeholder names what to give
            repo = None
    if repo is None or not PLAIN_SLUG.fullmatch(repo):  # an origin URL's text reaches no message as is
        repo = "owner/name"
    return f"queue is dropped (spec 161): run `{cli_command()} gate {repo} --dry-run --walk`, the gate's own listing"


def knows(words: Sequence[str]) -> bool:
    """Whether the old parser has the command or the group words name (spec 169 section 2), or a script's
    module still holds some of its commands, as `script chains` its writes (spec 171)"""
    if len(words) == 2 and words[1] in script_commands.MOVED.get(words[0], {}):
        return True
    node = _parser()
    for word in words:
        named = [action.choices for action in node._actions if isinstance(action, argparse._SubParsersAction)]
        if not named or word not in named[0]:
            return False
        node = named[0][word]
    return True


def run(argv: Sequence[str] | None = None) -> None:
    """argv, else the process's arguments: a moved command run by `commands.entry`, any other by
    `main` (S-166-2, S-169-1). The console script comes here for a command that hasn't moved, and
    `python -m shipmill` for every one"""
    try:
        code = entry.route(sys.argv[1:] if argv is None else argv, main, knows)
    except LeakRefused as exc:  # spec 081: the refusal block names its own command
        print(exc, file=sys.stderr)
        code = 2
    except operations.Refused as exc:  # spec 143: each refusal's line starts with its code
        for line in exc.lines():
            print(f"shipmill: {line}", file=sys.stderr)
        code = 2
    except RulesFailed as exc:  # #3114: as the triage read's fail wrote it when the rules lived there
        print(f"error: {exc}", file=sys.stderr)
        code = 2
    except ReleaseError as exc:
        print(f"shipmill: {exc}", file=sys.stderr)
        code = 2
    sys.exit(code)
