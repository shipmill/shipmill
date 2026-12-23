"""A repo's visibility as `gh api repos/<repo>` reads it (S-081-3), for the leak check"""

import shutil
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from shipmill.domain.leaks import Visibility
from shipmill.forge.budget import StateFolder
from shipmill.forge.call_path import call

type Capture = Callable[[Sequence[str], Mapping[str, str]], tuple[int, str, str]]
"""gh's argv and env in, its exit code, stdout and stderr out"""


def visibility_of(code: int, out: str) -> Visibility | None:
    """The visibility a `gh api repos/<repo> --jq .visibility` that exited code printed out; None
    when it failed or said something else, which the check reads as public"""
    if code != 0:
        return None
    try:
        return Visibility(out.strip())
    except ValueError:
        return None


def through(folder: StateFolder) -> Capture:
    """gh through `forge.call`, folder giving the host's budget folder (F-5)"""

    def capture(argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str, str]:
        done = call(argv, env=env, folder=folder)
        return done.returncode, done.stdout, done.stderr

    return capture


@dataclass(slots=True)
class HostVisibility:
    """A repo's visibility as the host's gh reads it; None without gh on PATH (S-081-3). A GH_TOKEN
    set but empty is left out, so gh uses the host's login. `failed` keeps what gh said of a read
    that failed, for the command to report"""

    environ: Mapping[str, str]
    capture: Capture
    failed: list[str] = field(default_factory=list)

    def __call__(self, repo: str) -> Visibility | None:
        binary = shutil.which("gh", path=self.environ.get("PATH", ""))
        if binary is None:
            return None
        env = {name: value for name, value in self.environ.items() if name != "GH_TOKEN" or value}
        code, out, err = self.capture([str(Path(binary)), "api", f"repos/{repo}", "--jq", ".visibility"], env)
        if code != 0:
            self.failed.extend(line for line in err.splitlines() if line.strip())
        return visibility_of(code, out)
