"""`shipmill spec`, `script decisions` and `script test-proof` run by the CLI's own runner on a folder, in this
process: a run's text on stdout, or its JSON when asked, and a refusal's messages on stderr"""

import io
import json
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from shipmill import commands
from shipmill.commands import Answer, Command, entry, spec_split


class SplitIn:
    """`spec split`, whose `--repo` names a repo of GitHub, run in a folder"""

    HELP = spec_split.HELP

    def __init__(self, here: Path) -> None:
        self._here = here

    def run(self, argv: Sequence[str], /) -> Answer:
        return spec_split.run(argv, self._here)


def script(cwd: Path, *words: str) -> subprocess.CompletedProcess[str]:
    """`shipmill script <words>` on the checkout at cwd"""
    return cli(cwd, "script", *words)


def cli(cwd: Path, *words: str) -> subprocess.CompletedProcess[str]:
    """`shipmill <words>` on the checkout at cwd"""
    split = words[:2] == ("spec", "split")
    found = commands.find([*([] if split else ["--repo", str(cwd)]), *words])
    assert found is not None, words
    options = found.rest[: found.rest.index("--")] if "--" in found.rest else found.rest
    if "--json" not in options:
        ahead = found.rest[: found.ahead]
        found = commands.Found(found.words, found.module, (*ahead, "--text", *found.rest[found.ahead :]), found.ahead)

    def load(name: str) -> Command:
        return cast(Command, SplitIn(cwd)) if split else entry.load_module(name)

    out, err = io.StringIO(), io.StringIO()
    code = entry.execute(found, out, err, load)
    printed, said = out.getvalue(), err.getvalue()
    if code == 2:
        said += "".join(f"error: {refusal['message']}\n" for refusal in json.loads(printed)["refusals"])
        printed = ""
    return subprocess.CompletedProcess(["shipmill", *words], code, printed, said)
