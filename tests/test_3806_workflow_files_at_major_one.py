"""#3806: from 1.0.0 `shipmill status` and the gate's upgrade proposal read a repository's committed workflow
files. No 0.x and no release candidate of 1.0.0 reads them, so each test names the running version"""

import json
import subprocess
from functools import partial
from pathlib import Path

import pytest

from shipmill.commands.status import config_at, read_upgrades
from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.version import Version
from shipmill.host import workflow_files
from shipmill.host.git import Git
from shipmill.host.landing_config import head_config
from shipmill.ops.upgrade_issue import Upgrader, config_digest, digest_of, sweep_upgrades
from shipmill.policy.table import CONFIG_PATH

from .conftest import FakeGitHub
from .test_gate_upgrades import PENDING

REPO = "o/demo"
ONE = Version(1, 0, 0)
RELEASE = ".github/workflows/release.yml"
CALLER = "jobs:\n  land:\n    uses: shipmill/shipmill/.github/workflows/land.yml@v0\n"
CI = "jobs:\n  checks:\n    runs-on: ubuntu-latest\n"
COMMITTED = {".github/workflows/ci.yaml": CI, RELEASE: CALLER}


def git_(*args: str, cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def write(root: Path, path: str, data: bytes) -> None:
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_bytes(data)


def push(root: Path) -> None:
    git_("add", ".", cwd=root)
    git_("commit", "-q", "-m", "a change", cwd=root)
    git_("push", "-q", "origin", "HEAD:main", cwd=root)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """A clone whose origin has two workflows, a file and a folder beside them that are none, and a config; its
    working tree says otherwise"""
    git_("init", "-q", "--bare", "-b", "main", "origin.git", cwd=tmp_path)
    git_("clone", "-q", "origin.git", "seed", cwd=tmp_path)
    seed, clone = tmp_path / "seed", tmp_path / "clone"
    for key, value in (("user.name", "t"), ("user.email", "t@t")):
        git_("config", key, value, cwd=seed)
    others = {".github/workflows/README.md": "notes\n", ".github/workflows/old/ci.yml": CI}
    for path, text in {**COMMITTED, **others, CONFIG_PATH.as_posix(): PENDING}.items():
        write(seed, path, text.encode())
    push(seed)
    git_("clone", "-q", "origin.git", "clone", cwd=tmp_path)
    write(clone, RELEASE, b"jobs: {}\n")
    return clone


def test_3806_the_committed_workflow_files_are_read_never_the_working_trees(root: Path) -> None:
    assert workflow_files.at(Git(root), "HEAD") == COMMITTED
    assert workflow_files.at_origin_head(root) == COMMITTED
    assert workflow_files.at_landing_head(Git(root)) == COMMITTED


def test_3806_a_commit_without_workflows_has_none(root: Path) -> None:
    git_("rm", "-rqf", ".github/workflows", cwd=root)
    git_("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "none", cwd=root)
    assert workflow_files.at(Git(root), "HEAD") == {}


def test_3806_status_offers_the_workflows_major_at_1_0_0(root: Path) -> None:
    def gh(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 0, json.dumps([]), "")

    committed = partial(workflow_files.at_origin_head, root)
    found = read_upgrades(REPO, config_at(root), gh, workflows=committed, running=lambda: ONE)
    assert [str(offer.upgrade.id) for offer in found] == ["changelog-fragments", "workflows-major"]


@pytest.mark.parametrize("dry_run", [False, True])
def test_3806_the_gate_proposes_the_workflows_major_at_1_0_0(root: Path, dry_run: bool) -> None:
    git, github = Git(root), FakeGitHub()
    upgrader: Upgrader[str] = Upgrader(
        lambda: head_config(git),
        lambda _: github,
        lambda: github,
        lambda: workflow_files.at_landing_head(git),
        lambda: ONE,
    )
    swept = sweep_upgrades(upgrader, "the App", REPO, dry_run)
    if dry_run:
        assert swept.line == "upgrades: would propose changelog-fragments, workflows-major"
    else:
        assert swept.line == "upgrades: 2 opened"
        assert swept.stored is not None and swept.stored.error is None
        assert [str(done.id) for done in swept.stored.done] == ["changelog-fragments", "workflows-major"]
    digest = config_digest(upgrader, "the App")
    assert digest is not None and digest != digest_of(head_config(git))  # the pins below 1 count in it


def test_3806_a_committed_workflow_that_is_not_utf_8_is_an_error_that_names_it(tmp_path: Path, root: Path) -> None:
    """A ShipmillError, which the gate's sweep records, never a decoding error, which ends the tick"""
    write(tmp_path / "seed", RELEASE, b"name: caf\xe9\n")
    push(tmp_path / "seed")
    with pytest.raises(ShipmillError, match=r"^\.github/workflows/release\.yml is not UTF-8 "):
        workflow_files.at_landing_head(Git(root))


def commit_named(root: Path, names: list[bytes]) -> str:
    """A commit whose .github/workflows holds a file by each raw name, which a checkout on macOS can't write"""

    def out(*args: str, stdin: bytes = b"") -> bytes:
        return subprocess.run(["git", *args], cwd=root, input=stdin, check=True, capture_output=True).stdout.strip()

    blob = out("hash-object", "-w", "--stdin", stdin=CI.encode())
    tree = out("mktree", "-z", stdin=b"".join(b"100644 blob " + blob + b"\t" + name + b"\0" for name in names))
    for folder in (b"workflows", b".github"):
        tree = out("mktree", "-z", stdin=b"040000 tree " + tree + b"\t" + folder + b"\0")
    return out("-c", "user.name=t", "-c", "user.email=t@t", "commit-tree", tree.decode(), "-m", "names").decode()


def test_3806_a_committed_workflow_whose_name_is_not_utf_8_is_an_error_that_names_it(root: Path) -> None:
    """Beside a file that is no workflow, such a name is skipped as the file is"""
    beside = commit_named(root, [b"ci.yaml", b"caf\xe9.md"])
    assert workflow_files.at(Git(root), beside) == {".github/workflows/ci.yaml": CI}
    named = commit_named(root, [b"ci.yaml", b"caf\xe9.yml"])
    with pytest.raises(ShipmillError, match=r"^\.github/workflows/caf�\.yml at [0-9a-f]+ has a name that is not "):
        workflow_files.at(Git(root), named)
