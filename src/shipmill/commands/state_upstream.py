"""`shipmill state upstream` (spec 038, D-47, S-169-20): every open `upstream` report of a product, each
in the state that says whether its coordinator, the home repo's gate, routes, closes, checks or fixes it
now (`domain.items.upstream_reports.ReportState`).

It runs in the home repo's checkout, whose settings' [product] repos lists the product's component
repos. It reads the open issues labelled `upstream` of the home repo through plain gh, the session's,
and of every listed repo through `shipmill gh --product <repo>`, run as the release the plugin pins
(spec 031) with the coordinator's product token. A child the sub-issues give no state for is read through
the reader of its repo, plain gh for one the product doesn't list."""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

from shipmill import ops, policy
from shipmill.commands import arguments
from shipmill.domain import author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import upstream_reports
from shipmill.domain.items.answers import Maintainers
from shipmill.domain.items.item_rules import RulesFailed, home_repo
from shipmill.domain.items.item_text import Ref
from shipmill.domain.items.upstream_reports import Child, ReportRow, ReportState
from shipmill.forge import gh_call, pinned_cli
from shipmill.forge.repo_reads import Execute
from shipmill.forge.upstream_reads import Product, Readers, product_readers, report, reports
from shipmill.policy.agents import MAINTAINER
from shipmill.policy.table import CONFIG_PATH
from shipmill.store import checkout

NAME = "state upstream"
HELP = "a product's open upstream reports, each with what its coordinator owes it (spec 038)"


@dataclass(frozen=True, slots=True)
class UpstreamReports(ops.Result):
    """The product's home repo, whether a report needs the coordinator, and a row per open report: the
    home repo's, then each listed repo's, oldest first"""

    home: str
    action: bool
    rows: tuple[ReportRow, ...]


def component_repos(home: str, top: Path, settings: policy.Settings | None) -> tuple[str, ...]:
    """[product] repos of the settings the checkout at top has at origin/HEAD; a checkout without them, or
    whose list has the home repo, is refused"""
    where = f"{CONFIG_PATH} at {checkout.ORIGIN_HEAD}"
    if settings is None:
        raise ShipmillError(
            f"no {where} in {top}: run `state upstream` in the home repo's checkout, whose [product] repos lists them"
        )
    if settings.product is None or not settings.product.repos:
        raise ShipmillError(
            f"{where} has no [product] repos: only the product's home repo, the coordinator, reads its reports"
        )
    if home.lower() in {r.lower() for r in settings.product.repos}:
        raise ShipmillError(f"{where}: [product] repos lists the home repo {home} itself")
    return settings.product.repos


def product_gh(top: Path) -> list[str]:
    """`shipmill gh` as the release the plugin pins runs it in the checkout"""
    from shipmill.plugin_pin import plugin_version  # noqa: PLC0415 - read only once a listed repo is read

    try:
        version = plugin_version()
    except SystemExit as refused:  # the plugin's own refusal of its plugin.json
        raise ShipmillError(str(refused).removeprefix("error: ")) from None
    return pinned_cli.product_gh(version, top)


@dataclass(frozen=True, slots=True)
class Found:
    """A trusted report as it was read, and its children: those whose states it gives, and the rest"""

    repo: str
    issue: dict[str, Any]
    known: dict[Ref, Child]
    pending: list[Ref]

    @property
    def ref(self) -> str:
        return f"{self.repo}#{self.issue['number']}"


def maintainers_in(settings: policy.Settings | None) -> Maintainers:
    """The logins the settings' [agents.roles] lists as the maintainer, whose relayed answer counts;
    None where it lists none (`answers.Maintainers`), so the host's gh login is read for nothing"""
    role = None if settings is None or settings.agents is None else settings.agents.roles.get(MAINTAINER)
    return None if role is None or not role.users else frozenset(login.key for login in role.users)


def rows_of(product: Product, bot_login: str | None, maintainers: Maintainers = None) -> tuple[ReportRow, ...]:
    """A row per open report. An untrusted report is read for its author alone (D-16), and each repo's
    reports are judged by that repo's own permission (D-223)"""
    found: list[Found | ReportRow] = []
    for repo in (product.home, *product.repos):
        _, run = product.reader(repo)
        for item in reports(run, repo):
            number = int(item["number"])
            with author.judging(repo):
                note = upstream_reports.untrusted(item, bot_login)
            if note is not None:
                found.append(ReportRow(f"{repo}#{number}", ReportState.UNTRUSTED, note))
                continue
            issue = report(run, repo, number)
            with author.judging(repo):
                found.append(Found(repo, issue, *upstream_reports.children(issue, repo, bot_login)))
    pending = dict.fromkeys(ref for each in found if isinstance(each, Found) for ref in each.pending)
    states = product.child_states(list(pending))
    rows = []
    for each in found:
        if isinstance(each, Found):
            kids = {**each.known, **{ref: states[ref] for ref in each.pending}}
            with author.judging(each.repo):
                state, note = upstream_reports.classify(each.issue, kids, bot_login, each.ref, maintainers)
            each = ReportRow(each.ref, state, note)
        rows.append(each)
    return tuple(rows)


def read(
    home: str, root: Path, bot_login: str | None = None, readers: Readers | None = None, execute: Execute = gh_call.run
) -> UpstreamReports:
    """Every open report of the product whose home repo's checkout root is in. readers gives each repo's
    runner; None reads through gh and `shipmill gh --product`, each run by execute"""
    top = checkout.top(root)
    settings = checkout.landed_settings(top)  # read once: a branch's own names no maintainer (#3536)
    repos = component_repos(home, top, settings)
    if readers is None:
        readers = product_readers(home, partial(product_gh, top), execute)
    try:
        rows = rows_of(Product(home, repos, readers), bot_login, maintainers_in(settings))
    except RulesFailed as failed:
        raise ShipmillError(str(failed)) from failed
    return UpstreamReports(NAME, home, upstream_reports.action(rows), rows)


def run(argv: Sequence[str], readers: Readers | None = None, execute: Execute = gh_call.run) -> UpstreamReports:
    parser = arguments(
        NAME, f"Print {HELP}. Exit 1 when a report needs the coordinator. States: {' '.join(ReportState)}."
    )
    parser.add_argument("home", metavar="owner/name", help="the product's home repo, this checkout's")
    parser.add_argument("--bot-login", metavar="LOGIN", help="the login shipmill's sessions write as, <slug>[bot]")
    args = parser.parse_args(argv)
    if not home_repo(args.home):
        parser.error(f"home must be owner/name of letters, digits, '.', '-', or '_', got {args.home!r}")
    if args.bot_login is not None and not args.bot_login.strip():
        parser.error("--bot-login must not be empty")
    return read(args.home, args.repo, args.bot_login, readers, execute)
