"""The rows of [product] (spec 038): in its home, the App on each listed repository and each one's link back; in
a component, its home's list"""

from collections.abc import Callable
from typing import Protocol

from shipmill.commands._doctor.row import Row, Status
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import Lacks, NotInstalled
from shipmill.domain.gate.app_permissions import PRODUCT_PERMISSIONS
from shipmill.domain.gate.app_tokens import with_home
from shipmill.policy.agents import ProductConfig
from shipmill.policy.requires import FILE as CONFIG_FILE

PRODUCT = "product"  # the config's [product] table, and doctor's block for it (spec 038)


_PRODUCT_GRANTS = ", ".join(f"{p.label}: {p.access}" for p in PRODUCT_PERMISSIONS)


class ProductReads(Protocol):
    """What doctor reads in the product's home repo with the App's key on this host"""

    def installed(self, repo: str) -> None:
        """NotInstalled or Lacks when the App's installation on repo doesn't grant the product
        permissions; another ShipmillError when GitHub can't be asked"""
        ...

    def config(self, repos: tuple[str, ...], repo: str) -> str | None:
        """repo's config text on its default branch, read with the product token over repos
        (the listed repos of its owner); None when it has none"""
        ...


class HomeReader(Protocol):
    """What a component's doctor reads of its home repo, through the maintainer's gh (D-53)"""

    def file(self, repo: str, path: str) -> str | None:
        """The file's text on repo's default branch; None when GitHub answers 404"""
        ...


type ProductProbe = Callable[[int], ProductReads | None]  # [agents] app_id's reads; None: no key on the host


def product_rows(
    config: ProductConfig,
    app_id: int | None,
    repo: str | None,
    probe: ProductProbe | None,
    home: HomeReader | None,
    cli: str,
) -> list[Row]:
    """Spec 038's product block: in the home repo, the App on each listed repo and each one's
    [product] home (S-038-27, S-038-28); in a component, its home's [product] repos (S-038-30)"""
    if config.home is not None:
        return [component_row(config.home, repo, home)]
    try:
        config.refuse_self(repo)
    except ShipmillError as exc:  # S-038-3: the gate refuses this config, so nothing else is checked
        return [Row(Status.FAIL, PRODUCT, f"{exc}; delete it from [product] repos")]
    assert app_id is not None  # ProductConfig.parse refuses repos without [agents] app_id (S-038-2)
    return home_rows(config, app_id, repo, probe, cli)


def home_rows(config: ProductConfig, app_id: int, home: str | None, probe: ProductProbe | None, cli: str) -> list[Row]:
    """S-038-27, S-038-28: per listed repo, a FAIL naming the repo and `app-install` when the
    App isn't installed there or lacks a product permission, then, with the product token over
    its owner's listed repos, a WARN naming the fix when its config's [product] home is
    missing or names another repo. A read that fails is a WARN, never a crash"""
    try:
        reads = None if probe is None else probe(app_id)
    except ShipmillError as exc:  # --app-key names no usable key: the check asked for can't run
        return [Row(Status.FAIL, PRODUCT, f"the App {app_id}'s key: {exc}")]
    if reads is None:
        detail = (
            f"the App {app_id}'s installation on each repo [product] repos lists, and their [product] home, are"
            f" unchecked: its private key isn't on this host; pass --app-key, or save it at"
            f" ~/.config/shipmill/app-{app_id}.pem"
        )
        return [Row(Status.WARN, PRODUCT, detail)]
    rows = []
    ready = set()
    for listed in config.repos:
        try:
            reads.installed(listed)
        except (NotInstalled, Lacks) as exc:
            fix = f"`{cli} app-install {listed}`"
            rows.append(Row(Status.FAIL, PRODUCT, f"{listed}: {exc}; the coordinator can't reach it: run {fix}"))
        except ShipmillError as exc:
            detail = f"{listed}: can't check the App {app_id}'s installation: {exc}"
            rows.append(Row(Status.WARN, PRODUCT, detail))
        else:
            detail = f"{listed}: the App {app_id} is installed with {_PRODUCT_GRANTS}"
            rows.append(Row(Status.PASS, PRODUCT, detail))
            ready.add(listed.lower())
    if not ready:
        return rows
    if home is None:
        detail = (
            "can't check each listed repo's [product] home: this checkout's origin isn't a GitHub repo,"
            " so the home they should name can't be told"
        )
        rows.append(Row(Status.WARN, PRODUCT, detail))
        return rows
    for listed in config.repos:
        if listed.lower() not in ready:
            continue
        covered = config.coordinated(listed, "doctor")
        waiting = [r for r in covered if r.lower() not in ready]
        if waiting:
            detail = (
                f"{listed}: its [product] home is unchecked: the product token over"
                f" {listed.partition('/')[0]}'s listed repos needs the App on {', '.join(waiting)} too"
            )
            rows.append(Row(Status.WARN, PRODUCT, detail))
            continue
        # the token `gh --product` mints, the home of the same owner included, so both share its cache
        rows.append(back_link_row(reads, with_home(covered, home), listed, home))
    return rows


def back_link_row(reads: ProductReads, covered: tuple[str, ...], listed: str, home: str) -> Row:
    """S-038-28: the listed repo's [product] home, read with the product token"""
    fix = f'set [product] home = "{home}" in {listed}\'s {CONFIG_FILE}'
    try:
        text = reads.config(covered, listed)
        found = None if text is None else ProductConfig.of_text(text, f"{listed}:{CONFIG_FILE}")
    except ShipmillError as exc:
        return Row(Status.WARN, PRODUCT, f"{listed}: can't read its {CONFIG_FILE} with the product token: {exc}")
    if text is None:
        detail = (
            f"{listed} has no {CONFIG_FILE}, so it names no product home and its sessions see no coordinator: {fix}"
        )
        return Row(Status.WARN, PRODUCT, detail)
    if found is None or found.home is None:
        detail = f"{listed}'s {CONFIG_FILE} has no [product] home, so its sessions see no coordinator: {fix}"
        return Row(Status.WARN, PRODUCT, detail)
    if found.home.lower() != home.lower():
        detail = f"{listed}'s [product] home names {found.home}, not this home {home}: {fix}"
        return Row(Status.WARN, PRODUCT, detail)
    return Row(Status.PASS, PRODUCT, f"{listed}'s [product] home names {home}")


def component_row(home: str, repo: str | None, reader: HomeReader | None) -> Row:
    """S-038-30, D-53: a component reads its home's config, and nothing else of the home repo,
    through the maintainer's gh, never the App's token: a WARN naming the fix when the home's
    [product] repos doesn't list this repo (case ignored), a WARN naming the home when that
    config can't be read. It writes nothing in the home repo"""
    if repo is None:
        detail = (
            f"can't check that {home}'s [product] repos lists this repo: this checkout's origin isn't a GitHub repo"
        )
        return Row(Status.WARN, PRODUCT, detail)
    unread = f"can't read {home}'s {CONFIG_FILE}, so whether its [product] repos lists {repo} is unchecked"
    if reader is None:
        return Row(Status.WARN, PRODUCT, f"{unread}: gh isn't installed")
    try:
        text = reader.file(home, CONFIG_FILE)
        found = None if text is None else ProductConfig.of_text(text, f"{home}:{CONFIG_FILE}")
    except ShipmillError as exc:
        return Row(Status.WARN, PRODUCT, f"{unread}: {exc}")
    if text is None:
        return Row(Status.WARN, PRODUCT, f"{unread}: GitHub has no such file, or your gh login can't read {home}")
    if found is None or not any(listed.lower() == repo.lower() for listed in found.repos):
        detail = (
            f"{home}'s [product] repos doesn't list {repo}, so its coordinator never routes this repo's upstream"
            f' reports: add "{repo}" to [product] repos in {home}\'s {CONFIG_FILE}'
        )
        return Row(Status.WARN, PRODUCT, detail)
    return Row(Status.PASS, PRODUCT, f"{home}'s [product] repos lists {repo}")
