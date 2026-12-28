"""One command run against a recording, by a released shipmill or by the branch (spec 171 section 4).

`tests/fixtures/replay/<command>.json` holds the recording (`Replay`'s state), the `config` of the
scratch checkout and the `files` beside it, the `version` of the release and its `runs`. A run is its
`args`, the writes it breaks (`fail`), and what the release did: its exit `code`, its `writes` and the
object it printed, `answer`. A recording that says `text` is of a command whose release printed lines,
kept as `lines`, a refusal as `refused`, and keeps the minute it ran `at` and the git refs and commits
it `left`. One that says `clock` keeps `at` too, for a command that writes the time. `{root}` in an
argument is the checkout, and a run's `report` is a file its arguments name `@report`. A recording with
`work`, files the checkout holds and its commit doesn't, has an origin on this machine, and with `heads`
that origin serves each pull request's head by its number; a run keeps what it `pushed`. A run with
`then` starts where the run before it ended; any other starts from the recording.

After a change of a recording or of its runs, a developer has the release answer again, which reads no
GitHub: `uv run python -m tests.replay_runs decision_answer`"""

import copy
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

from shipmill.host.git import Git

from .conftest import guarded_home
from .replay import Replay
from .write_world import World, app_env, pull_head, scratch, with_origin

FOLDER = Path(__file__).resolve().parent / "fixtures" / "replay"


def kept(name: str) -> dict[str, Any]:
    found = json.loads((FOLDER / f"{name}.json").read_text(encoding="utf-8"))
    assert isinstance(found, dict)
    return found


def replays(held: Mapping[str, Any]) -> Iterator[tuple[dict[str, Any], Replay]]:
    """Each run with the GitHub it starts on; the caller runs it before it takes the next"""
    replay = Replay(copy.deepcopy(held["recording"]))
    for run in held["runs"]:
        if not run.get("then"):
            replay = Replay(copy.deepcopy(held["recording"]))
        replay.state["fail"] = dict(run.get("fail", {}))
        replay.state["writes"] = []
        yield run, replay


def world_of(held: Mapping[str, Any], folder: Path, replay: Replay) -> World:
    root, repo = folder / "checkout", replay.state["repo"]
    if "work" in held and root.exists() and not replay.state["calls"]:  # the run before it may have pushed
        shutil.rmtree(root)
        shutil.rmtree(folder / "github.com")
    if not root.exists():
        scratch(root, held["config"], repo, held.get("files"))
        if "work" in held:
            with_origin(root, repo)
            for number, files in held.get("heads", {}).items():
                replay.state["items"][number]["issue"]["pull_request"]["sha"] = pull_head(root, int(number), files)
            for name, text in held["work"].items():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text(text, encoding="utf-8")
    home = guarded_home(folder / "home")
    app = held.get("app_id")
    return World(root, home, replay, {} if app is None else app_env(root, home, app, replay.state["repo"]))


def pushed(root: Path) -> dict[str, list[str]]:
    """Each branch on the checkout's origin but main, with its tree and its commit's subject"""
    git = Git(root)
    if not git.run("remote", "get-url", "origin").startswith("/"):
        return {}
    origin = Git(Path(git.run("remote", "get-url", "origin").strip()))
    refs = origin.run("for-each-ref", "--format=%(refname:short)%09%(tree)%09%(contents:subject)", "refs/heads/")
    return {name: rest for name, *rest in (line.split("\t") for line in refs.splitlines()) if name != "main"}


def args_of(run: Mapping[str, Any], folder: Path) -> list[str]:
    """The run's arguments, its report written into folder, where `world_of` made the checkout"""
    args = [arg.replace("{root}", str(folder / "checkout")) for arg in run["args"]]
    if "report" not in run:
        return args
    report = folder / "report.md"
    report.write_text(run["report"], encoding="utf-8")
    return [str(report) if arg == "@report" else arg for arg in args]


def released(
    version: str, world: World, args: list[str], folder: Path, *, text: bool = False, app: bool = False
) -> tuple[int, dict[str, Any]]:
    """The release's exit code and object, its `gh` the stand-in on `PATH`; with app, the App's login, which a
    release read past gh, is the recording's viewer"""
    bin_ = world.replay.install(folder)
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "HOME": str(world.home), **world.environ}
    env |= {name: str(Path.home() / place) for name, place in UV.items()}
    env.pop("GH_TOKEN", None)
    run = ["uv", "run", "-q", "--isolated", "--no-project", "--with", f"shipmill=={version}", "python", "-c", MAIN]
    cmd = [
        *(run if app else ["uvx", f"shipmill=={version}"]),
        "--repo",
        str(world.root),
        *args,
        *([] if text else ["--json"]),
    ]
    ran = subprocess.run(cmd, capture_output=True, text=True, env=env, check=False)
    world.replay.state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    if world.replay.state["unknown"] or not (text or ran.stdout.startswith("{")):
        raise RuntimeError(f"{cmd}: {world.replay.state['unknown']}\n{ran.stdout}{ran.stderr}")
    if not text:
        return ran.returncode, json.loads(ran.stdout)
    refused = ran.stderr.strip().splitlines()[-1:] if ran.returncode else []
    said = {"refused": refused[0].removeprefix("shipmill: ")} if refused else {}
    return ran.returncode, {"lines": ran.stdout.splitlines(), **said}


# a release's own entry, GitHub's answer of who the App is given
MAIN = """
import json, sys
from shipmill.forge.app_api import Answer
from shipmill.cli import main
from shipmill.errors import ReleaseError
class App:
    def get(self, path, token):
        assert path == "/app", path
        return Answer(200, json.dumps({"slug": "shipmill-demo"}))
class Key:
    def sign(self, *given):
        return b"signed"
try:
    code = main(sys.argv[1:], api=App(), signer=Key())
except ReleaseError as error:
    code = 2
    print(f"shipmill: {error}", file=sys.stderr)
sys.exit(code)
"""
UV = {"UV_CACHE_DIR": ".cache/uv", "UV_PYTHON_INSTALL_DIR": ".local/share/uv/python"}


def main(name: str) -> None:
    held = kept(name)
    with tempfile.TemporaryDirectory() as tmp:
        for at, (run, replay) in enumerate(replays(held)):
            world = world_of(held, Path(tmp), replay)
            text = held.get("text", False)
            at_ = dt.datetime.now(dt.UTC)
            if held.get("clock") and at_.second > 40:  # so that the minute doesn't turn while the release runs
                time.sleep(60 - at_.second)
                at_ = dt.datetime.now(dt.UTC)
            args = args_of(run, Path(tmp))
            run["code"], run["answer"] = released(
                held["version"], world, args, Path(tmp) / str(at), text=text, app="heads" in held
            )
            if text or held.get("clock"):
                run["at"] = at_.strftime("%Y-%m-%dT%H:%MZ")
            if text:
                run["left"] = {name: copy.deepcopy(world.replay.state[name]) for name in ("refs", "commits")}
            if "work" in held:
                run["pushed"] = pushed(world.root)
            run["writes"] = world.replay.sent()
    (FOLDER / f"{name}.json").write_text(json.dumps(held, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
