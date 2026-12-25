"""`shipmill script chains link` on a test's own GitHub: `linked` runs the command as the console script
does, its gh answered by a GraphQL runner (query, variables) or, for a call with a token, by `app`"""

import functools
import json
import subprocess
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from shipmill.forge.relation import ADD, BLOCKERS, ITEM, PARENT
from shipmill.forge.writer import Gh

from .replay import MUTATION
from .write_world import BOT, Answered, World

__all__ = ["ADD", "BLOCKERS", "ITEM", "PARENT", "Linked", "asked", "linked"]

type GraphQL = Callable[[str, dict[str, Any]], dict[str, Any]]
type AppCall = Callable[[list[str], Mapping[str, str]], tuple[int, str]]


def asked(args: list[str]) -> tuple[str, dict[str, Any]]:
    """The query and variables of a `gh api graphql` call"""
    assert args[:3] == ["api", "graphql", "-f"] and args[3].startswith("query="), args
    variables: dict[str, Any] = {}
    for flag, pair in zip(args[4::2], args[5::2], strict=True):
        name, _, value = pair.partition("=")
        variables[name] = int(value) if flag == "-F" else value
    return args[3].removeprefix("query="), variables


@dataclass
class Linked(World):
    """A world whose GraphQL is a test's own forge"""

    graphql: GraphQL | None = None
    app: AppCall | None = None
    sent: list[str] = field(default_factory=list)  # each relation's mutation

    @property
    def gh(self) -> Gh:
        return self._answer

    def _answer(self, args: list[str], env: Mapping[str, str], stdin: str | None) -> subprocess.CompletedProcess[str]:
        done = functools.partial(subprocess.CompletedProcess, args)
        if args[:2] != ["api", "graphql"]:
            return self.replay.gh(args, env, stdin)
        if "viewer{login}" in "".join(" ".join(args).split()):
            return done(0, f"{BOT}\n", "")
        if (found := MUTATION.search(" ".join(args))) is not None:
            self.sent.append(found[1] + found[2])
        if self.app is not None and "GH_TOKEN" in env:
            code, out = self.app(["gh", *args], env)
            return done(code, out, "")
        assert self.graphql is not None
        answer = self.graphql(*asked(args))
        return done(1 if answer.get("errors") else 0, json.dumps(answer), "")


def linked(tmp_path: Path, graphql: GraphQL, *argv: str) -> Answered:
    """`script chains link` with argv, as a repo's session whose `[agents]` writes as the host"""
    world = Linked.at(Path(tempfile.mkdtemp(prefix="linking", dir=tmp_path)))
    assert isinstance(world, Linked)
    world.graphql = graphql
    return world.run("script", "chains", "link", *argv, "--json")
