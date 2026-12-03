"""Spec 087, What Claude Code provides: the design doc records the sandbox probe (S-087-1)"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def provides() -> str:
    doc = " ".join(ROOT.joinpath("docs", "design", "agent-modes.md").read_text(encoding="utf-8").split())
    return doc.split("### What Claude Code provides", 1)[1].split("### ", 1)[0]


def test_s087_1_the_design_doc_records_the_macos_sandbox_probe() -> None:
    # proves: S-087-1 (macOS half; the Linux half is the next test)
    section = provides()
    assert "macOS half verified on Claude Code 2.1.330 (#1524)" in section
    assert ROOT.joinpath("docs", "design", "probe-087", "probe.sh").is_file()
    for observed in (
        "Operation not permitted",
        "File is in a directory that is denied by your permission settings",
        "deny network-outbound example.com:443",
        '"remedy": {"kind": "sandbox_violation"}',
        "Could not resolve hostname github.com",
        "as `shipmill-romamo[bot]`",
        "`uv run pytest -q tests/test_headless_docs.py` passed",
        "The project settings file did not widen the sandbox",
        "**Refusal text the tick reads.**",
    ):
        assert observed in section, observed


def test_s087_1_the_design_doc_records_the_linux_sandbox_probe() -> None:
    # proves: S-087-1 (Linux half, #1586)
    section = provides()
    assert "Linux half verified on Claude Code 2.1.332 (#1586)" in section
    assert "not run yet" not in section
    linux = section.split("**Linux half.**", 1)[1]
    for observed in (
        "Claude Code 2.1.332 on Ubuntu 24.04",
        "`bwrap --ro-bind / / --unshare-user true` exits 0",
        "`FileNotFoundError: [Errno 2] No such file or directory`",
        "`OSError: [Errno 30] Read-only file system`",
        "deny network-outbound example.com:443",
        "Could not resolve hostname github.com",
        "Couldn't connect to server",
        "pushed a branch and deleted it as the App",
        "`unable to access '<checkout>/.gitmodules': Permission denied`",
        "`gh api` ran and printed `shipmill-romamo[bot]`",
        "`uv run pytest -q tests/test_headless_docs.py` passed",
        "The Write tool outside the write scope was refused",
        "The project settings file did not widen the sandbox",
        "**Refusal text the tick reads on Linux.**",
        "the canary count after them was 0",
    ):
        assert observed in linux, observed


def test_the_design_doc_records_the_local_port_probe() -> None:
    # #1588: the setting that opens one local port to a sandboxed command, for S-087-10's tunnels
    section = provides()
    assert "macOS verified on Claude Code 2.1.330 (#1588)" in section
    assert ROOT.joinpath("docs", "design", "probe-087", "prompt-port.md").is_file()
    for observed in (
        '`"127.0.0.1:<port>"` in `sandbox.network.allowedDomains` opens that one port',
        "only through the sandbox's proxy",
        "deny network-outbound 127.0.0.1:18766",
        "`sandbox.network.allowLocalBinding: true` (macOS only) opens every local port",
        "**Refusal text for a closed local port.**",
    ):
        assert observed in section, observed


def test_s087_29_the_design_doc_records_ssh_docker_and_the_linux_local_port() -> None:
    # proves: S-087-29 (#1652)
    section = provides()
    probe = section.split("(S-087-29, #1652)", 1)[1]
    assert "Claude Code 2.1.330" in probe and "Claude Code 2.1.335" in probe
    for name in ("prompt-ssh.md", "prompt-docker.md", "ssh-proxy.py"):
        assert ROOT.joinpath("docs", "design", "probe-087", name).is_file(), name
    for observed in (
        "**ssh with a key the session may read.**",
        "`git@github.com: Permission denied (publickey).`",
        "`deny network-outbound gitlab.com:22 (user denied)`",
        "**Docker's socket.**",
        "`allowAllUnixSockets: true`",
        "opened the whole Docker API",
        "**Refusal text for a closed unix socket**",
        "`permission denied while trying to connect to the docker API at unix://<socket>`",
        "**A Linux gate's local port.**",
        "`[Errno 111] Connection refused`",
        "**`sandbox.network.allowLocalBinding: true` opens no local port on Linux.**",
        "canary count after every run was 0",
    ):
        assert observed in probe, observed
