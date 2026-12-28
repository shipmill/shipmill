"""gitleaks as the leak check's scanner beside its built-in formats (S-081-7), lifted from
`leaks.py` (spec 169, slice 25)"""

import json
import re
import shutil
import subprocess
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.leaks import SHOWN_PREFIX

GITLEAKS_FLOOR = (8, 19)  # the least gitleaks whose findings the check takes
GITLEAKS_TIMEOUT = 30  # seconds one gitleaks run may take before the check fails
_GITLEAKS_VERSION = re.compile(r"v?(\d+)\.(\d+)(?:\.\d+)?")
_GITLEAKS_ENV = ("PATH", "TMPDIR", "SYSTEMROOT")  # all gitleaks gets of the env: no GITLEAKS_CONFIG
_JOINED = "\n\n"  # between two texts in gitleaks' one run


def version_on_path(environ: Mapping[str, str]) -> str | None:
    """What `gitleaks version` prints, None when gitleaks isn't on environ's PATH; a run that fails raises"""
    found = shutil.which("gitleaks", path=environ.get("PATH", ""))
    if found is None:
        return None
    env = {name: environ[name] for name in _GITLEAKS_ENV if name in environ}
    try:
        done = subprocess.run(
            [found, "version"], capture_output=True, text=True, encoding="utf-8", env=env, timeout=10, check=False
        )
    except subprocess.TimeoutExpired:
        raise ShipmillError(f"{found} version didn't finish in 10 seconds") from None
    if done.returncode != 0:
        raise ShipmillError(f"{found} version exited {done.returncode}: {done.stderr.strip()[:200]}")
    return done.stdout.strip()


@dataclass(frozen=True, slots=True)
class Gitleaks:
    """A `gitleaks` 8.19 or newer on PATH (S-081-7): it reads each outgoing text through
    `gitleaks stdin` with its default rules alone. It runs in an empty folder of its own with no
    GITLEAKS_ variable, so no `.gitleaks.toml`, `.gitleaksignore`, or config variable of the
    checked repo or the session applies, and with `--ignore-gitleaks-allow`, so a
    `gitleaks:allow` comment in the text passes nothing"""

    binary: Path
    version: str
    env: Mapping[str, str] = field(repr=False)

    @classmethod
    def find(cls, environ: Mapping[str, str]) -> Gitleaks | None:
        """The gitleaks on environ's PATH when its `version` reads 8.19 or newer; None when it
        is missing, older, or its version can't be read, so the built-in formats alone decide"""
        found = shutil.which("gitleaks", path=environ.get("PATH", ""))
        if found is None:
            return None
        env = {name: environ[name] for name in _GITLEAKS_ENV if name in environ}
        try:
            proc = subprocess.run(
                [found, "version"], capture_output=True, text=True, env=env, timeout=GITLEAKS_TIMEOUT, check=False
            )
        except OSError, subprocess.TimeoutExpired:
            return None
        matched = _GITLEAKS_VERSION.search(proc.stdout) if proc.returncode == 0 else None
        if matched is None or (int(matched.group(1)), int(matched.group(2))) < GITLEAKS_FLOOR:
            return None
        return cls(Path(found), matched.group(0).removeprefix("v"), env)

    def findings(self, texts: Sequence[str]) -> list[list[tuple[int, str]]]:
        """gitleaks' findings in each of texts, read in one run over them all, a blank line
        between two: where each starts, and how a finding names it, with at most the secret's
        first 4 characters. A secret is placed in each text that holds it as it stands, else (a
        decoded one) at the start of the text its line falls in. A run that fails exits 2: the
        check never passes a text it couldn't finish"""
        found: list[list[tuple[int, str]]] = [[] for _ in texts]
        if not texts:
            return found
        starts: list[int] = []  # the line of the run's input each text starts on
        line = 1
        for text in texts:
            starts.append(line)
            line += text.count("\n") + 2
        for rule, secret, at_line in self._report(_JOINED.join(texts)):
            what = f"gitleaks' {rule} ({secret[:SHOWN_PREFIX]}…)"
            holders = [index for index, text in enumerate(texts) if secret in text]
            if not holders:
                holders = [max((i for i, start in enumerate(starts) if start <= at_line), default=0)]
            for index in holders:
                place = (max(texts[index].find(secret), 0), what)
                if place not in found[index]:
                    found[index].append(place)
        return found

    def _report(self, text: str) -> list[tuple[str, str, int]]:
        """gitleaks' report on text: each finding's rule, secret, and line (0 when it names none)"""
        with tempfile.TemporaryDirectory(prefix="shipmill-gitleaks-") as folder:
            report = Path(folder) / "report.json"
            argv = [
                str(self.binary),
                "stdin",
                "--no-banner",
                "--log-level",
                "error",
                "--exit-code",
                "0",
                "--ignore-gitleaks-allow",
                "--report-format",
                "json",
                "--report-path",
                str(report),
            ]
            try:
                proc = subprocess.run(
                    argv,
                    input=text.encode("utf-8"),
                    capture_output=True,
                    cwd=folder,
                    env=dict(self.env),
                    timeout=GITLEAKS_TIMEOUT,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                raise ShipmillError(
                    f"gitleaks {self.version} didn't finish in {GITLEAKS_TIMEOUT}s; "
                    "the leak check refuses until it does"
                ) from None
            except OSError as exc:
                raise ShipmillError(f"gitleaks at {self.binary} can't run ({exc.strerror})") from None
            if proc.returncode != 0:
                said = proc.stderr.decode("utf-8", errors="replace").strip().splitlines()
                raise ShipmillError(
                    f"gitleaks {self.version} failed (exit {proc.returncode}"
                    + (f": {said[-1]}" if said else "")
                    + "); the leak check refuses until it runs"
                )
            try:
                rows = json.loads(report.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise ShipmillError(
                    f"gitleaks {self.version} wrote no report the leak check can read ({exc})"
                ) from None
        if not isinstance(rows, list):
            raise ShipmillError(f"gitleaks {self.version}'s report isn't a list of findings")
        found: list[tuple[str, str, int]] = []
        for row in rows:
            if not isinstance(row, dict):
                raise ShipmillError(f"gitleaks {self.version}'s report holds a finding that isn't an object")
            rule = row.get("RuleID")
            secret = row.get("Secret") or row.get("Match")
            if not isinstance(rule, str) or not isinstance(secret, str) or not secret:
                raise ShipmillError(f"gitleaks {self.version}'s report holds a finding without RuleID and Secret")
            at_line = row.get("StartLine")
            found.append((rule, secret, at_line if isinstance(at_line, int) else 0))
        return found
