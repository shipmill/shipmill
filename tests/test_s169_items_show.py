"""Spec 169, slice 6: what `items show` reads around its graph, without the gate"""

import plistlib
import subprocess
import sys
from pathlib import Path

import pytest

from shipmill.launchd import label
from shipmill.store.gates import app_login

REPO = "acme/widget"
APP_ID = 7


def named(app_id: int, key: Path) -> str:
    return f"{app_id} {key.name}"


@pytest.fixture
def home(tmp_path: Path) -> Path:
    """A host with the App's default key and no gate job"""
    key = tmp_path / ".config" / "shipmill" / f"app-{APP_ID}.pem"
    key.parent.mkdir(parents=True)
    key.write_text("not a real key\n", encoding="utf-8")
    return tmp_path


def job(home: Path, written: bytes) -> None:
    path = home / "Library" / "LaunchAgents" / f"{label(REPO)}.plist"
    path.parent.mkdir(parents=True)
    path.write_bytes(written)


def test_the_app_login_is_asked_with_the_default_key_and_needs_an_app_and_its_key(home: Path) -> None:
    assert app_login(REPO, APP_ID, home, "darwin", named) == "7 app-7.pem"
    assert app_login(REPO, None, home, "darwin", named) is None
    assert app_login(REPO, 8, home, "darwin", named) is None  # its key isn't on this host


def test_the_app_login_is_asked_with_the_gate_jobs_key_on_a_mac_alone(home: Path) -> None:
    key = home / "job.pem"
    key.write_text("not a real key\n", encoding="utf-8")
    job(home, plistlib.dumps({"ProgramArguments": ["shipmill", "gate", REPO, "--app-key", str(key)]}))
    assert app_login(REPO, APP_ID, home, "darwin", named) == "7 job.pem"
    assert app_login(REPO, APP_ID, home, "linux", named) == "7 app-7.pem"


@pytest.mark.parametrize("written", [b"no plist", b"<plist><dict>", plistlib.dumps(["a list"])])
def test_a_gate_job_that_cant_be_read_gives_no_login(home: Path, written: bytes) -> None:
    """S-044-4: the gate check reports the job it can't read; which key it passes is unknown"""
    job(home, written)
    assert app_login(REPO, APP_ID, home, "darwin", named) is None


def test_the_app_login_and_the_gate_record_load_no_gate(home: Path) -> None:
    """S-169-1: `items show` learns both without the gate, which `status` imports"""
    code = f"""
import sys
from pathlib import Path
from shipmill.store.gate_records import gate_record
from shipmill.store.gates import app_login
home = Path({str(home)!r})
assert app_login({REPO!r}, {APP_ID}, home, "darwin", lambda app_id, key: key.name) == "app-7.pem"
gate_record(home, {REPO!r}, True)
print(*(m for m in ("shipmill.gate", "shipmill.walk", "shipmill.status", "shipmill.cli") if m in sys.modules))
"""
    found = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert (found.returncode, found.stdout.split()) == (0, []), found.stderr
