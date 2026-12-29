"""Spec 175, slice 7: connecting a repository from `commands/`: `init` and the workflows it writes (S-175-19,
S-175-20), `app-create` and `app-install` (S-175-21), and `launchd` (S-175-22). Nothing here reaches GitHub,
launchd or a real key"""

import json
import os
import plistlib
import re
import shutil
import stat
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill.commands import MOVED, app__create, app__install, init, launchd
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.launchd_job import LaunchdJob, plist_of
from shipmill.domain.release.caller import CALLER, DOWNSTREAM_CALLER, OPERATE_CALLER
from shipmill.domain.release.version import Version
from shipmill.host.launchd import Launchd
from shipmill.ops import launchd_job
from shipmill.ops.refusal import Refused
from shipmill.policy.table import CONFIG_PATH

from .conftest import OFF
from .connecting import programs
from .moved_commands import answer, command, refused_by, text
from .test_app_create import TOKEN, Clicker, FakeHub, FakeSigner

REPO = "acme/web"
USES = re.compile(r"uses: \"?shipmill/shipmill/\.github/workflows/[a-z-]+\.yml@(\S+?)\"?$", re.MULTILINE)
DOWNSTREAM = '\n[downstream]\napp_id = 123456\n\n[downstream.api]\nrepo = "acme/api"\nworkflow = "tests.yml"\n'


def git(top: Path, *args: str) -> str:
    who = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    return subprocess.run(["git", "-C", str(top), *who, *args], check=True, capture_output=True, text=True).stdout


@pytest.fixture
def top(tmp_path: Path) -> Path:
    """A checkout with a changelog and nothing of shipmill's"""
    made = tmp_path / "web"
    made.mkdir()
    git(made, "init", "-q", "-b", "main")
    git(made, "remote", "add", "origin", f"https://github.com/{REPO}.git")
    (made / "CHANGELOG.md").write_text("# Changelog\n\n## [Unreleased]\n", encoding="utf-8")
    return made


def files(folder: Path) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in folder.rglob("*") if p.is_file() and ".git" not in p.relative_to(folder).parts}


# --- S-175-19: init


def test_s175_19_s175_21_s175_22_the_four_commands_run_from_commands() -> None:
    for name, module in (("init", "init"), ("app-create", "app__create"), ("app-install", "app__install")):
        assert MOVED[(name,)] == module
    assert MOVED[("launchd",)] == "launchd"


def test_s175_19_init_answers_with_the_files_it_wrote_from_a_folder_of_the_checkout(top: Path) -> None:
    inside = top / "src"
    inside.mkdir()
    found = answer(command(init, "--repo", str(inside)))
    assert found["written"] == [CONFIG_PATH.as_posix(), CALLER.as_posix(), "changelog.d/README.md"]
    assert all((top / path).is_file() for path in found["written"]) and list(inside.iterdir()) == []
    shown = text(command(init, "--repo", str(top), "--force", "--text"))
    assert shown.splitlines()[0] == f"wrote {CONFIG_PATH.as_posix()}" and "next: review the policy" in shown


def test_s175_19_no_form_overwrites_a_file_without_force(top: Path) -> None:
    command(init, "--repo", str(top))
    with (top / CONFIG_PATH).open("a", encoding="utf-8") as config:
        config.write(DOWNSTREAM)
    for flag in ("--operate", "--downstream"):
        assert command(init, "--repo", str(top), flag).code == 0
    for path in (CALLER, OPERATE_CALLER, DOWNSTREAM_CALLER):
        (top / path).write_text("name: mine\n", encoding="utf-8")
    before = files(top)
    for flags in ([], ["--caller"], ["--operate"], ["--downstream"]):
        said = refused_by_message(command(init, "--repo", str(top), *flags).out)
        assert "pass --force to overwrite" in said, flags
    assert files(top) == before
    for flag, path in (("--caller", CALLER), ("--operate", OPERATE_CALLER), ("--downstream", DOWNSTREAM_CALLER)):
        assert command(init, "--repo", str(top), flag, "--force").code == 0
        assert (top / path).read_text(encoding="utf-8") != "name: mine\n"


def refused_by_message(out: str) -> str:
    found = json.loads(out)
    assert found["ok"] is False
    return str(found["refusals"][0]["message"])


@pytest.mark.parametrize("runner", [[], ["--runs-on", "self-hosted"], ["--runs-on", '["self-hosted", "linux"]']])
def test_s175_19_actionlint_accepts_every_workflow_init_writes(top: Path, runner: list[str]) -> None:
    """The release, operate and local land workflows are linted by CI's own step too, which has actionlint"""
    actionlint = shutil.which("actionlint")
    if actionlint is None:
        pytest.skip("actionlint is not on PATH")
    (top / ".github" / "workflows").mkdir(parents=True)
    (top / ".github" / "workflows" / "ci.yml").write_text(
        "name: CI\non:\n  workflow_call:\n    inputs:\n      ref:\n        type: string\njobs:\n  test:\n"
        "    runs-on: ubuntu-latest\n    steps:\n      - run: 'true'\n",
        encoding="utf-8",
    )
    command(init, "--repo", str(top), *runner)
    with (top / CONFIG_PATH).open("a", encoding="utf-8") as config:
        config.write(DOWNSTREAM)
    assert command(init, "--repo", str(top), "--operate", *runner).code == 0
    assert command(init, "--repo", str(top), "--downstream").code == 0
    labels = [f"-config-file={config_file(top)}"]
    written = [str(top / path) for path in (CALLER, OPERATE_CALLER, DOWNSTREAM_CALLER)]
    done = subprocess.run([actionlint, *labels, *written], cwd=top, capture_output=True, text=True, check=False)
    assert (done.returncode, done.stdout) == (0, "")


def config_file(top: Path) -> Path:
    path = top / "actionlint.yaml"
    path.write_text("self-hosted-runner:\n  labels: []\n", encoding="utf-8")
    return path


# --- S-175-20: the major tag


@pytest.mark.parametrize(("running", "tag"), [("0.1.0", "v0"), ("0.424.0", "v0"), ("1.0.0", "v1"), ("1.7.2", "v1")])
def test_s175_20_every_workflow_pins_the_running_versions_major_tag(top: Path, running: str, tag: str) -> None:
    version = Version.parse(running)
    running_now: Callable[[], Version] = lambda: version  # noqa: E731
    assert command(init, "--repo", str(top), running=running_now).code == 0
    config = (top / CONFIG_PATH).read_text(encoding="utf-8")
    (top / CONFIG_PATH).write_text(re.sub(r"(?m)^requires = .*\n", "", config) + DOWNSTREAM, encoding="utf-8")
    for flag in ("--caller", "--operate", "--downstream"):
        done = command(init, "--repo", str(top), flag, "--force", running=running_now)
        assert done.code == 0, done
    for path in (CALLER, OPERATE_CALLER, DOWNSTREAM_CALLER):
        pins = USES.findall((top / path).read_text(encoding="utf-8"))
        assert pins and set(pins) == {tag}, path


# --- S-175-21: the App


def created(home: Path, *argv: str, **seams: object) -> app__create.AppPlanned | app__create.AppCreated:
    given: dict[str, object] = {"ask": None, "browse": lambda url: None, "api": FakeHub(), "signer": FakeSigner()}
    place = app__create.Place(home=home, token=lambda: TOKEN, **{**given, **seams})  # type: ignore[arg-type]
    return app__create.run(argv, place)


def test_s175_21_the_key_is_on_disk_0600_before_the_install_is_asked_for(tmp_path: Path) -> None:
    """Every page opened after GitHub's own create page finds the key saved already"""
    key = tmp_path / ".config" / "shipmill" / "app-4242.pem"
    clicker = Clicker()
    seen: list[int | None] = []

    class Hub(FakeHub):
        def get(self, path: str, token: str | None):  # type: ignore[no-untyped-def]
            if path == "/app":  # the first read as the App, before a person is asked to install it
                seen.append(stat.S_IMODE(key.stat().st_mode) if key.exists() else None)
            return super().get(path, token)

    hub = Hub(installed=["shipmill/shipmill", "cli-agent-spec/cli-agent-spec"])
    made = created(tmp_path, "--owner", "romamo", api=hub, browse=clicker)
    assert isinstance(made, app__create.AppCreated) and made.complete and made.key == str(key)
    assert seen and set(seen) == {0o600}


def test_s175_21_a_dry_run_creates_nothing_and_asks_nothing(tmp_path: Path) -> None:
    def never(prompt: str) -> str:
        raise AssertionError(f"asked {prompt}")

    hub = FakeHub()
    made = created(tmp_path, "--dry-run", api=hub, browse=never, ask=never)
    assert isinstance(made, app__create.AppPlanned) and made.owner == "romamo"
    assert list(tmp_path.iterdir()) == [] and all(method == "GET" for method, _, _ in hub.calls)


def test_s175_21_off_a_terminal_a_missing_owner_is_refused_naming_its_flag(tmp_path: Path) -> None:
    with pytest.raises(Refused, match=r"--owner is missing: you administer romamo, .*shipmill"):
        created(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_s175_21_off_a_terminal_app_install_names_the_flag_it_lacks(top: Path, tmp_path: Path) -> None:
    done = command(app__install, "--repo", str(top), place=app__install.Place(home=tmp_path))
    assert "pass --app-id" in refused_by(done)


# --- S-175-22: launchd


@dataclass
class FakeJobs:
    """This user's launchd domain, in memory; the plists in the test's own home"""

    running: set[str] = field(default_factory=set)
    did: list[str] = field(default_factory=list)

    def loaded(self, name: str) -> bool:
        return name in self.running

    def unload(self, name: str) -> None:
        self.running.remove(name)
        self.did.append(f"unload {name}")

    def load(self, plist: Path) -> None:
        assert plist.is_file()
        self.running.add(plist.stem)
        self.did.append(f"load {plist.stem}")

    def write(self, made: LaunchdJob) -> None:
        made.plist.parent.mkdir(parents=True, exist_ok=True)
        made.plist.write_bytes(made.document)
        self.did.append(f"write {made.label}")

    def delete(self, plist: Path) -> bool:
        if not plist.is_file():
            return False
        plist.unlink()
        return True


LABEL = "dev.shipmill.gate.acme.web"


@pytest.fixture
def gate(top: Path, tmp_path: Path) -> Path:
    """The gate's own checkout: a clean, detached worktree at the head of origin's main"""
    (top / CONFIG_PATH).parent.mkdir()
    (top / CONFIG_PATH).write_text(OFF + '[agents]\nprompt = "/shipmill:github-issue-triage"\n', encoding="utf-8")
    git(top, "add", "-A")
    git(top, "commit", "-qm", "start")
    bare = tmp_path / "origin" / "acme" / "web.git"
    git(top, "clone", "-q", "--bare", str(top), str(bare))
    git(top, "config", f"url.{bare}.insteadOf", f"https://github.com/{REPO}.git")
    git(top, "fetch", "-q", "origin")
    git(top, "remote", "set-head", "origin", "main")
    made = tmp_path / "gate"
    git(top, "worktree", "add", "-q", "--detach", str(made), "origin/main")
    return made


def place_of(home: Path, jobs: Callable[[], launchd_job.Jobs]) -> launchd.Place:
    path = os.pathsep.join([programs(home / "bin"), os.environ["PATH"]])
    return launchd.Place(environ={"PATH": path}, home=home, jobs=jobs, skip=lambda folder: False)


def test_s175_22_launchd_writes_loads_and_removes_one_repos_job(gate: Path, tmp_path: Path) -> None:
    jobs = FakeJobs()
    place = place_of(tmp_path, lambda: jobs)
    asked = ("--repo", str(gate), REPO)
    found = answer(command(launchd, *asked, "--interval", "7", place=place))
    plist = plist_of(REPO, tmp_path)
    assert (found["plist"], found["interval"]) == (str(plist), 7)
    assert found["prompt"] == "/shipmill:github-issue-triage"
    job = plistlib.loads(plist.read_bytes())
    assert (job["Label"], job["StartInterval"], job["WorkingDirectory"]) == (LABEL, 420, str(gate.resolve()))
    assert "--every" not in job["ProgramArguments"]
    assert jobs.did == [f"write {LABEL}", f"load {LABEL}"]
    command(launchd, *asked, place=place)  # again: the loaded job makes way for the new one
    assert jobs.did[2:] == [f"unload {LABEL}", f"write {LABEL}", f"load {LABEL}"]
    assert text(command(launchd, *asked, "--remove", "--text", place=place)) == f"removed {plist}\n"
    assert not plist.exists() and jobs.running == set()
    assert text(command(launchd, *asked, "--remove", "--text", place=place)) == f"no launchd job for {REPO}\n"


def test_s175_22_print_gives_the_bare_plist_and_asks_launchd_nothing(gate: Path, tmp_path: Path) -> None:
    def never() -> launchd_job.Jobs:
        raise AssertionError("launchd was asked")

    shown = text(command(launchd, "--repo", str(gate), REPO, "--print", place=place_of(tmp_path, never)))
    assert plistlib.loads(shown.encode())["Label"] == LABEL
    assert not (tmp_path / "Library").exists()


def test_s175_22_launchd_refuses_every(gate: Path, tmp_path: Path) -> None:
    jobs = FakeJobs()
    done = command(launchd, "--repo", str(gate), REPO, "--every", "30", place=place_of(tmp_path, lambda: jobs))
    assert "--every" in refused_by(done) and jobs.did == []


def test_s175_22_launchd_is_a_macs_alone() -> None:
    with pytest.raises(ShipmillError, match="launchd runs on macOS; on Linux"):
        Launchd(platform="linux")
