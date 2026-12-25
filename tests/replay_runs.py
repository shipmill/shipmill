"""One command run against a recording, by a released shipmill or by the branch (spec 171 section 4).

`tests/fixtures/replay/<command>.json` holds the recording (`Replay`'s state), the `config` of the
scratch checkout, the `version` of the release and its `runs`. A run is its `args`, the writes it
breaks (`fail`), and what the release did: its exit `code`, its `writes` and the object it printed,
`answer`. A run with `then` starts where the run before it ended; any other starts from the recording.

After a change of a recording or of its runs, a developer has the release answer again, which reads no
GitHub: `uv run python -m tests.replay_runs decision_answer`"""

import copy
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

from .conftest import guarded_home
from .replay import Replay
from .write_world import World, scratch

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
    root = folder / "checkout"
    if not root.exists():
        scratch(root, held["config"], replay.state["repo"])
    return World(root, guarded_home(folder / "home"), replay)


def released(version: str, world: World, args: list[str], folder: Path) -> tuple[int, dict[str, Any]]:
    """The release's exit code and object, its `gh` the stand-in on `PATH`"""
    bin_ = world.replay.install(folder)
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "HOME": str(world.home)}
    env |= {name: str(Path.home() / place) for name, place in UV.items()}
    env.pop("GH_TOKEN", None)
    cmd = ["uvx", f"shipmill=={version}", "--repo", str(world.root), *args, "--json"]
    ran = subprocess.run(cmd, capture_output=True, text=True, env=env, check=False)
    world.replay.state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    if world.replay.state["unknown"] or not ran.stdout.startswith("{"):
        raise RuntimeError(f"{cmd}: {world.replay.state['unknown']}\n{ran.stdout}{ran.stderr}")
    return ran.returncode, json.loads(ran.stdout)


UV = {"UV_CACHE_DIR": ".cache/uv", "UV_PYTHON_INSTALL_DIR": ".local/share/uv/python"}


def main(name: str) -> None:
    held = kept(name)
    with tempfile.TemporaryDirectory() as tmp:
        for at, (run, replay) in enumerate(replays(held)):
            world = world_of(held, Path(tmp), replay)
            run["code"], run["answer"] = released(held["version"], world, run["args"], Path(tmp) / str(at))
            run["writes"] = world.replay.sent()
    text = json.dumps(held, indent=1, ensure_ascii=False)
    (FOLDER / f"{name}.json").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
