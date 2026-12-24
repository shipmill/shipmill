"""`shipmill gh --product <repo>` (spec 065): how a checkout reads its product's other repos, with the
coordinator's token in the home (D-83) and the read token in a component (D-84). It runs as the CLI the
plugin pins (spec 031), once more with uv's index refreshed when uv found no such version (#597)"""

import json
import subprocess
from pathlib import Path
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.forge import gh_call, pinned_cli
from shipmill.forge.intake_queries import HOME_CONFIG
from shipmill.forge.intake_runs import split_repo
from shipmill.forge.product_counts import Unreadable
from shipmill.policy.table import CONFIG_PATH


def command(root: Path, plugin: Path | None = None) -> list[str]:
    """`uvx shipmill==<the plugin's version> --repo <the clone's top> gh`; plugin is its plugin.json,
    None the installed one. A plugin.json that names no version raises ShipmillError"""
    from shipmill.plugin_pin import plugin_version  # noqa: PLC0415 - read only when another repo is

    try:
        version = plugin_version() if plugin is None else plugin_version(plugin)
    except SystemExit as refused:  # the plugin's own refusal, which would end the gate's process (S-148-11)
        raise ShipmillError(str(refused).removeprefix("error: ")) from None
    here = root.resolve()
    top = next((folder for folder in (here, *here.parents) if (folder / ".git").exists()), here)
    return ["uvx", f"shipmill=={version}", "--repo", str(top), "gh"]


def pinned(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    """The pinned CLI's run; no uvx is refused"""
    try:
        return pinned_cli.pinned(cmd, gh_call.run)
    except FileNotFoundError:
        raise ShipmillError(
            "uvx is not on PATH: the product's other repos are read with `shipmill gh --product`"
        ) from None


class ProductGh:
    """GraphQL through it from the checkout. A read that fails raises Unreadable naming the step and the
    repo, never read as empty: a count stops on it, and a component whose home's limit it was goes on
    with none (S-101-3)"""

    def __init__(self, root: Path) -> None:
        self.root = root

    def graphql(self, via: str, query: str, variables: dict[str, str], step: str) -> dict[str, Any]:
        cmd = [*command(self.root), "--product", via, "api", "graphql", "-f", f"query={query}"]
        for key, value in variables.items():
            cmd += ["-f", f"{key}={value}"]
        try:
            proc = pinned(cmd)
        except ShipmillError as exc:
            raise Unreadable(f"{step}: {exc}") from None
        said = (proc.stderr or "").strip().splitlines()
        if proc.returncode != 0:
            exited = f"{step}: shipmill gh --product {via} exited {proc.returncode}"
            if pinned_cli.unserved(cmd, proc) is not None:  # whole, as the watch waits for PyPI on it (#597)
                raise Unreadable(f"{exited}: {' '.join(proc.stderr.split())}")
            raise Unreadable(exited + (f": {said[0]}" if said else ""))
        try:
            response = json.loads(proc.stdout)
        except ValueError:
            raise Unreadable(f"{step}: shipmill gh --product {via} printed no JSON: {proc.stdout[:200]!r}") from None
        if not isinstance(response, dict) or response.get("errors"):
            raise Unreadable(f"{step}: shipmill gh --product {via} answered {json.dumps(response)[:300]}")
        data: dict[str, Any] = response.get("data") or {}
        return data

    def home_config(self, home: str) -> str:
        """The home's config on its default branch; Unreadable when the read fails, or GitHub gives the
        token no such repo or the repo has none"""
        owner, name = split_repo(home)
        step = f"reading the product's limit from {home}:{CONFIG_PATH}"
        node = self.graphql(home, HOME_CONFIG, {"owner": owner, "name": name}, step).get("repository")
        if node is None:
            raise Unreadable(f"{step}: GitHub returned no repository {home}")
        blob = node.get("object")
        if blob is None:
            raise Unreadable(f"reading the product's limit: GitHub has no {home}:{CONFIG_PATH} on its default branch")
        return str(blob.get("text") or "")
