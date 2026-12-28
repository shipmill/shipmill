"""The rows of [downstream] (spec 032): the library's caller, its secret, each downstream's workflow and the
App's installation there"""

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from shipmill.commands._doctor.row import Row, Status
from shipmill.commands._doctor.texts import caller_faults, downstream_lacks
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import Lacks, NotInstalled
from shipmill.domain.release.caller import DOWNSTREAM_CALLER
from shipmill.domain.release.downstream import INPUTS, SECRET, Found, UnreadableDownstream, not_installed
from shipmill.policy.downstream import Downstream, DownstreamConfig

type Installed = Callable[[str], None]  # raises NotInstalled or Lacks when the App can't start a run on the repo
type AppProbe = Callable[[int], Installed | None]
"""[downstream] app_id's installation check; None: no key on the host"""


class Reader(Protocol):
    """`forge.downstream_setup.GhReader`: the library's secrets by name, and a downstream's workflow"""

    def secrets(self) -> frozenset[str]: ...

    def workflow(self, downstream: Downstream) -> Found: ...


def downstream_rows(
    root: Path, config: DownstreamConfig, reader: Reader | None, app: AppProbe | None, cli: str
) -> list[Row]:
    """S-032-15: the downstream block, for a policy with [downstream]: the library's caller
    workflow and its permissions, the SHIPMILL_DOWNSTREAM_KEY repository secret, each
    downstream's workflow as the maintainer's gh reads it, and the App's installation on each
    downstream when its key is on this host. A read that fails is a WARN, never a crash; no
    line holds a secret's value or a token"""
    rows = [caller_row(root, cli)]
    if reader is None:
        detail = "can't read the repository secrets or the downstream workflows: gh isn't installed"
        rows.append(Row(Status.WARN, "downstream", detail))
    else:
        rows.append(secret_row(reader, config.app_id))
        rows.extend(workflow_row(reader, d) for d in config.downstreams)
    try:
        installed = None if app is None else app(config.app_id)
    except ShipmillError as exc:  # --app-key names no usable key: the check asked for can't run
        rows.append(Row(Status.FAIL, "downstream", f"--app-key: {exc}"))
        return rows
    if installed is None:
        detail = (
            f"the App {config.app_id}'s installation on each downstream is unchecked: its private key isn't on"
            f" this host; pass --app-key, or save it at ~/.config/shipmill/app-{config.app_id}.pem"
        )
        rows.append(Row(Status.WARN, "downstream", detail))
    else:
        rows.extend(app_row(config.app_id, d, installed) for d in config.downstreams)
    return rows


def caller_row(root: Path, cli: str) -> Row:
    fix = f"`{cli} init --downstream --force`"
    path = root / DOWNSTREAM_CALLER
    if not path.is_file():
        return Row(
            Status.FAIL, "downstream", f"[downstream] is set, but there is no {DOWNSTREAM_CALLER}: {fix} writes it"
        )
    found = caller_faults(path.read_text(encoding="utf-8"))
    if found.missing:
        lacks = ", ".join(found.missing)
        return Row(Status.FAIL, "downstream", f"{DOWNSTREAM_CALLER} lacks {lacks}: rewrite it with {fix}")
    if not found.sha:
        detail = (
            f"{DOWNSTREAM_CALLER} was written before the sha input: its downstream runs start and collect"
            " without it, but a person's start, which a fork's pull request or a rerun needs, is refused"
            f" until the caller has it; rewrite it with {fix}"
        )
        return Row(Status.WARN, "downstream", detail)
    detail = (
        f"{DOWNSTREAM_CALLER} calls shipmill's downstream.yml on pull_request_target and workflow_dispatch"
        " with actions: write and checks: write, and passes the sha a person's start is pinned to"
    )
    return Row(Status.PASS, "downstream", detail)


def secret_row(reader: Reader, app_id: int) -> Row:
    try:
        names = reader.secrets()
    except ShipmillError as exc:
        return Row(Status.WARN, "downstream", f"can't read the repository secrets for {SECRET}: {exc}")
    if SECRET in names:
        return Row(Status.PASS, "downstream", f"the repository secret {SECRET} is set")
    detail = (
        f"no repository secret {SECRET}, so the workflow can't start a downstream run:"
        f" add App {app_id}'s private key with `gh secret set {SECRET} < <the key file>`"
    )
    return Row(Status.FAIL, "downstream", detail)


def workflow_row(reader: Reader, d: Downstream) -> Row:
    try:
        found = reader.workflow(d)
    except UnreadableDownstream as exc:
        detail = (
            f"{d.name}: {exc}, so {d.workflow} there is unchecked; the first pull request's"
            f" check `downstream: {d.name}` will show whether it starts"
        )
        return Row(Status.WARN, "downstream", detail)
    except ShipmillError as exc:
        return Row(Status.WARN, "downstream", f"{d.name}: can't read {d.workflow} in {d.repo}: {exc}")
    where = f"{d.workflow} on {found.ref} in {d.repo}"
    if found.text is None:
        return Row(Status.FAIL, "downstream", f"{d.name}: {d.workflow} doesn't exist on {found.ref} in {d.repo}")
    missing = downstream_lacks(found.text)
    if missing:
        return Row(Status.FAIL, "downstream", f"{d.name}: {where} lacks {'; '.join(missing)}")
    detail = (
        f"{d.name}: {where} runs on workflow_dispatch with {', '.join(INPUTS)}, and its run-name"
        " carries inputs.shipmill-id"
    )
    return Row(Status.PASS, "downstream", detail)


def app_row(app_id: int, d: Downstream, installed: Installed) -> Row:
    try:
        installed(d.repo)
    except (NotInstalled, Lacks) as exc:
        return Row(Status.FAIL, "downstream", f"{d.name}: {not_installed(app_id, d.repo)}: {exc}")
    except ShipmillError as exc:
        return Row(
            Status.WARN, "downstream", f"{d.name}: can't check the App {app_id}'s installation on {d.repo}: {exc}"
        )
    return Row(
        Status.PASS, "downstream", f"{d.name}: the App {app_id} is installed on {d.repo} with Actions: read and write"
    )
