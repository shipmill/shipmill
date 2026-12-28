"""`shipmill doctor` with stand-ins for what it reads: `doctor`, the rows of a checkout; `main`, the command as a
person runs it; and the rows of one part, asked by what that part reads"""

import datetime as dt
import sys
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from shipmill import cli_command
from shipmill.commands import doctor as command
from shipmill.commands import entry
from shipmill.commands._doctor import agent_rows, hook_rows, label_rows, plugin_rows, product_rows, session_rows
from shipmill.commands._doctor.row import Row, Status
from shipmill.domain.gate.credential import Credential, Token
from shipmill.domain.gate.plugin_install import GateCli
from shipmill.forge.app_api import Clock
from shipmill.forge.doctor_probes import AppProbes
from shipmill.forge.plugin_release import Fetch
from shipmill.forge.plugin_release import pypi as ask_pypi
from shipmill.host.checkout import product, working_tree
from shipmill.host.claude import credential_id
from shipmill.policy import direction
from shipmill.policy.agents import AgentsConfig
from shipmill.policy.requires import Requires
from shipmill.store.credential_pauses import load_pause
from shipmill.store.verified import load_verified
from shipmill.views import View

PluginRow = plugin_rows.PluginRow
app_writes, session_rules = hook_rows.app_writes, hook_rows.session_rules


def a_row(status: str, name: str, detail: str) -> Row:
    return Row(Status(status), name, detail)


def doctor(root: Path, github: Any = None, **reads: Any) -> list[Row]:
    """reads: the fields of `commands.doctor.Reads`"""
    return command.rows(root, command.Reads(github=github, **reads))


def main(
    argv: Sequence[str],
    github: Any = None,
    environ: Mapping[str, str] | None = None,
    home: Path | None = None,
    api: Any = None,
    signer: Any = None,
    downstream_reader: Any = None,
    rules_reader: Any = None,
) -> int:
    """`doctor`'s argv, `doctor` itself among it, run with the reads of a host whose environment, home folder,
    gh, REST API and openssl are these: the exit code, the text on stdout"""
    shown = [*(word for word in argv if word != "doctor"), "--text"]

    def reads(root: Path, key: Path | None, sandboxed: bool) -> command.Reads:
        here = home or root / "no-home"
        found = command.of_host(root, key, sandboxed, environ or {"PATH": ""}, here, api, signer)
        return replace(found, github=github, downstream=downstream_reader, rules=lambda: rules_reader)

    return entry.written("doctor", command.run(shown, reads), shown, sys.stdout, View.of)


def product_on_host(key: Path | None, home: Path, signer: Any, api: Any, clock: Clock) -> product_rows.ProductProbe:
    return AppProbes(key, home, signer, api, clock).product


def session_app_on_host(key: Path | None, home: Path, signer: Any, api: Any, clock: Clock) -> agent_rows.SessionApp:
    return AppProbes(key, home, signer, api, clock).session_app


def identity_on_host(key: Path | None, home: Path, signer: Any, api: Any, clock: Clock) -> agent_rows.IdentityProbe:
    return AppProbes(key, home, signer, api, clock).identity


def direction_check(root: Path) -> Row:
    return agent_rows.direction_row(
        root, lambda: direction.read_own(working_tree(root), lambda: product(root)), cli_command()
    )


def plugin_checks(
    read: plugin_rows.PluginRows,
    gate_cli: GateCli | None = None,
    bound: Requires | None = None,
    pypi: Fetch | None = None,
) -> list[Row]:
    return plugin_rows.plugin_rows(
        read, gate_cli, bound, None if pypi is None else lambda version: ask_pypi(version, pypi)
    )


def blocked_label_checks(github: Any) -> list[Row]:
    return label_rows.blocked_rows(github, cli_command())


def token_check(found: Credential, launchd_job: bool, now: dt.datetime, pauses: Path | None = None) -> Row:
    """pauses: the folder of the pause records, for a gate that launched nothing yet"""
    records = None if pauses is None else session_rows.Records(lambda held: load_pause(pauses, held), lambda: None)
    return session_rows.token_row(found, launchd_job, now, credential_id, records)


def host_pause_check(agents: AgentsConfig, repo: str | None, token: Token | None, pauses: Path, home: Path) -> Row:
    return command.host_pause_row(agents, token, command.Reads(repo=repo, pauses=pauses, home=home))


def verify_checks(commands: tuple[str, ...], path: Path) -> list[Row]:
    return session_rows.verify_rows(commands, lambda: load_verified(path))
