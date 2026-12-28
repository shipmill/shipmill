"""`shipmill gh`, `app-token`, `app-login` and `app-logout` run in this process with stand-ins for what they
reach: the exit code, a refusal raised, and for the last three the answer printed as the runner does.
Any other command goes to the old CLI's `main`"""

import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import fields
from pathlib import Path
from typing import Any, TextIO

from shipmill import cli, commands, refused
from shipmill.commands import app__login, app__logout, app__token, entry, gh
from shipmill.forge.app_api import Api, UrllibApi
from shipmill.forge.credit_reads import CreditReader
from shipmill.forge.gh_run import GhCapture, GhFeed, GhProbe, GhRunner, GhTee, Runs
from shipmill.forge.person_login import UrllibWeb, Web
from shipmill.forge.writer import AppReach
from shipmill.host.app_key import Openssl, Signer
from shipmill.store.token_files import TokenFiles
from shipmill.views import View

from .replay import Replay

PLACES: dict[str, tuple[Any, Any]] = {
    "app__token": (app__token.run, app__token.Place),
    "app__login": (app__login.run, app__login.Place),
    "app__logout": (app__logout.run, app__logout.Place),
}


def main(
    argv: list[str],
    *,
    api: Api | None = None,
    signer: Signer | None = None,
    web: Web | None = None,
    stdin: TextIO | None = None,
    environ: Mapping[str, str] | None = None,
    home: Path | None = None,
    gh_runner: GhRunner | None = None,
    gh_capture: GhCapture | None = None,
    gh_feed: GhFeed | None = None,
    gh_tee: GhTee | None = None,
    merge_reader: gh.MergeReader | None = None,
    credit_reader: CreditReader | None = None,
    merge_gate: gh.GateRead | None = None,
    gh_writer: Callable[..., Any] | None = None,
    **old: Any,
) -> int:
    """gh_runner alone also runs the calls that feed gh its stdin and read what it printed; gh_capture
    alone also runs the reads whose 404 is an expected answer. old is what the old CLI's `main` alone takes"""
    found = commands.find(argv)
    if found is not None and found.module in PLACES:
        run, made = PLACES[found.module]
        seams = {"api": api, "signer": signer, "web": web, "stdin": stdin, "environ": environ, "home": home, **old}
        named = {f.name for f in fields(made)}
        place = made(**{name: seam for name, seam in seams.items() if seam is not None and name in named})
        answer = run(found.rest, place)
        return entry.written(" ".join(found.words), answer, found.rest, sys.stdout, View.of)
    if found is None or found.module != "gh":
        given = {"api": api, "signer": signer, "web": web, "stdin": stdin, "environ": environ, "home": home}
        return cli.main(argv, **{name: value for name, value in given.items() if value is not None}, **old)  # type: ignore[arg-type]
    refused.begin()  # as in a process of its own
    runs: dict[str, Any] = {
        "run": gh_runner,
        "feed": gh_feed,
        "tee": gh_tee,
        "capture": gh_capture,
        "routed": gh_runner,
    }
    if gh_runner is not None:
        runs["feed"] = gh_feed or (lambda argv, env, fed: gh_runner(argv, env))
        runs["tee"] = gh_tee or (lambda argv, env, fed: (gh_runner(argv, env), ""))
    if gh_capture is not None:
        runs["probe"] = probe_through(gh_capture)
    given_seams: dict[str, Any] = {
        "environ": environ,
        "home": home,
        "private_home": home,
        "stdin": stdin,
        "pulls": merge_reader,
        "credit": credit_reader,
        "gate": merge_gate,
        "writer": gh_writer,
    }
    where = gh.Place(
        reach=AppReach(api or UrllibApi(), signer or Openssl(), web or UrllibWeb(), TokenFiles()),
        runs=Runs(**{name: run for name, run in runs.items() if run is not None}),
        **{name: seam for name, seam in given_seams.items() if seam is not None},
    )
    return gh.run(found.passed, where).code


def probe_through(capture: GhCapture) -> GhProbe:
    """A probe that reads through capture, whose stderr isn't seen"""
    return lambda argv, env: (*capture(argv, env), "")


def runs_of(replay: Replay) -> Runs:
    """Every way `shipmill gh` runs gh, answered by a stand-in for GitHub"""

    def ran(argv: Sequence[str], env: Mapping[str, str], fed: bytes | None = None) -> tuple[int, str, str]:
        done = replay.gh(list(argv[1:]), env, None if fed is None else fed.decode("utf-8"))
        return done.returncode, done.stdout, done.stderr

    return Runs(
        run=lambda argv, env: ran(argv, env)[0],
        feed=lambda argv, env, fed: ran(argv, env, fed)[0],
        tee=lambda argv, env, fed: ran(argv, env, fed)[:2],
        capture=lambda argv, env: ran(argv, env)[:2],
        probe=ran,
        routed=lambda argv, env: ran(argv, env)[0],
    )
