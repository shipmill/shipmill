"""The plugin's latest release, read from the marketplace on shipmill's default branch (spec 031, D-50),
the installs of this host against it, and what PyPI answers for a release (S-031-24)"""

import http.client
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.plugin_install import PYPI, GateCli, PyPI, effective
from shipmill.domain.gate.watch_release import MARKETPLACE_FILE, SHIPMILL_REPO, marketplace_release
from shipmill.domain.release.version import Version
from shipmill.host.plugin import LIST, Runner, listed_installs
from shipmill.policy.plugin import Loaded, judged
from shipmill.policy.requires import Requires

READ_MARKETPLACE = [
    "gh",
    "api",
    "-H",
    "Accept: application/vnd.github.raw+json",
    f"repos/{SHIPMILL_REPO}/contents/{MARKETPLACE_FILE}",
]
Fetch = Callable[[str], int]  # GET a URL -> its HTTP status; ShipmillError when no answer comes back


def status_of(url: str, timeout: float = 15.0) -> int:
    """The HTTP status url answers with, a 404 too"""
    request = urllib.request.Request(url, headers={"User-Agent": "shipmill"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            return int(answer.status)
    except urllib.error.HTTPError as exc:
        return exc.code
    except (OSError, http.client.HTTPException) as exc:  # URLError and timeouts are OSErrors
        raise ShipmillError(f"{url}: {getattr(exc, 'reason', exc)}") from None


def latest_release(run: Runner, cwd: Path) -> Version:
    """The latest release, read from the marketplace on shipmill/shipmill's default branch"""
    return Version.of_tag(marketplace_release(run(READ_MARKETPLACE, cwd)))


def loaded(checkout: Path, project: Path, run: Runner, cli: GateCli | None, bound: Requires | None) -> Loaded:
    """Spec 031: read the installs, the one a session in the checkout (Claude Code's project
    `project`) would load, and the latest release, and find what lags it. A failed read is
    returned as the error, for the tick to report, save that of the release when no install applies: there is
    none to compare with it (#3739)"""
    installs = None
    try:
        installs = listed_installs(run(LIST, checkout))
        return judged(installs, project, checkout.resolve(), latest_release(run, checkout), cli, bound)
    except ShipmillError as exc:
        none_applies = installs is not None and effective(installs, project) is None
        return Loaded(project, None, None, error=None if none_applies else str(exc))


def pypi(version: Version, fetch: Fetch) -> PyPI:
    try:
        return PyPI(version, fetch(PYPI.format(version=version)))
    except ShipmillError as exc:
        return PyPI(version, None, str(exc))
