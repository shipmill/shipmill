"""#3964: where D-132's session-trailer rule is on (`[agents] app_id` set and the App available to the
session), `pr open` reads the commits between the base and the head before any write, and refuses one of
fewer than two parents that names no session on a `Shipmill-Session:` line, as the merge gate would
(COMMIT_WITHOUT_SESSION, S-118-12). Each test runs the command in a scratch checkout, GitHub answered by
`write_world`"""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from shipmill.commands import pr_open
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import APP_KEY, default_key
from shipmill.host.git import Git

from .test_app import APP_ID
from .test_pr_open import GATE, GATE_SESSION, SESSION, as_app, directed, opened, sent
from .write_world import World

TRAILER = f"Shipmill-Session: {SESSION}"


def commit(held: World, subject: str, *trailers: str) -> str:
    """A commit on the checkout's branch with this subject and these trailer lines; its SHA"""
    git = Git(held.root, "t", "t@example.com")
    path = held.root / f"{''.join(c for c in subject.lower() if c.isalnum())}.txt"
    path.write_text(subject, encoding="utf-8")
    git.run("add", "-A")
    message = "\n\n".join([subject, "Why it changes.", *(["\n".join(trailers)] if trailers else [])])
    git.run("commit", "-q", "-m", message)
    return git.run("rev-parse", "HEAD").strip()


def refusal(held: World, *flags: str, **given: Any) -> dict[str, str]:
    done = opened(held, *flags, **given)
    assert (done.code, done.err, held.steps) == (2, "", [])
    [found] = done.json["refusals"]
    assert isinstance(found, dict)
    return found


def test_3964_a_commit_that_names_no_session_is_refused_naming_it(tmp_path: Path) -> None:
    held = as_app(tmp_path)
    named = commit(held, "Add the first part", TRAILER)
    bare = commit(held, "Add the second part")
    found = refusal(held)
    assert (found["code"], found["rule"]) == ("COMMIT_WITHOUT_SESSION", "S-118-12")
    assert f"{bare[:7]} Add the second part" in found["message"] and named[:7] not in found["message"]
    fix = f"git rebase origin/main feat/x --exec 'git commit --amend --no-edit --trailer \"{TRAILER}\"'"
    assert found["fix"] == f"{fix} && git push origin feat/x"


def test_3964_each_bare_commit_is_listed_and_a_dry_run_is_refused_the_same(tmp_path: Path) -> None:
    held = as_app(tmp_path)
    first, second = commit(held, "One"), commit(held, "Two")
    found = refusal(held, "--dry-run")
    assert found["code"] == "COMMIT_WITHOUT_SESSION"
    assert f"{first[:7]} One" in found["message"] and f"{second[:7]} Two" in found["message"]


def test_3964_the_fix_names_the_gates_session_in_a_gate_session(tmp_path: Path) -> None:
    held = as_app(tmp_path)
    held.environ |= GATE
    commit(held, "Add it")
    assert f'"Shipmill-Session: {GATE_SESSION}"' in refusal(held, session=None)["fix"]


def test_3964_commits_that_each_name_a_session_open(tmp_path: Path) -> None:
    held = as_app(tmp_path)
    commit(held, "Add it", TRAILER)
    commit(held, "Add more", "Co-Authored-By: t <t@example.com>", TRAILER.lower())
    assert opened(held).code == 0
    assert sent(held)["head"] == "feat/x"


def test_3964_a_merge_commit_needs_no_session(tmp_path: Path) -> None:
    held = as_app(tmp_path)
    git = Git(held.root, "t", "t@example.com")
    commit(held, "Add it", TRAILER)
    git.run("switch", "-q", "-c", "side", "origin/HEAD")
    commit(held, "Add the side", TRAILER)
    git.run("switch", "-q", "feat/x")
    git.run("merge", "-q", "--no-ff", "-m", "Merge side", "side")
    assert opened(held).code == 0


def test_3964_where_the_rule_is_off_a_bare_commit_opens_as_today(tmp_path: Path) -> None:
    held = directed(tmp_path)
    commit(held, "Add it")
    assert opened(held).code == 0


def test_3964_the_rule_is_on_where_the_hooks_app_writes_rule_is(tmp_path: Path) -> None:
    app, plain, home = as_app(tmp_path / "app").root, directed(tmp_path / "plain").root, tmp_path / "home"
    key, session_rule = {APP_KEY: "/a/key.pem"}, pr_open.session_rule
    assert [session_rule(app, key, home), session_rule(app, {APP_KEY: ""}, home)] == [True, False]
    assert session_rule(plain, key, home) is False
    default_key(APP_ID, home).parent.mkdir(parents=True)
    default_key(APP_ID, home).write_text("a key\n", encoding="utf-8")
    assert [session_rule(app, {}, home), session_rule(plain, {}, home)] == [True, False]


def test_3964_a_stacked_pull_request_reads_the_commits_over_its_own_base(tmp_path: Path) -> None:
    held = as_app(tmp_path)
    bare = commit(held, "The lower pull request's work")
    Git(held.root).run("update-ref", "refs/remotes/origin/lower", "HEAD")
    commit(held, "Add it on top", TRAILER)
    assert bare[:7] in refusal(held)["message"]
    assert opened(held, base="lower").code == 0
    assert sent(held)["base"] == "lower"


def test_3964_a_read_that_fails_is_refused_before_any_write(tmp_path: Path) -> None:
    def failing(top: Path, head: str, base: str) -> Sequence[object]:
        raise ShipmillError("git log failed")

    held = as_app(tmp_path)
    held.given["pr_open"] = {"commits": failing}
    found = refusal(held)
    assert found["code"] == "FAILED" and "git log failed" in found["message"]


def test_3964_a_persons_pull_request_with_no_session_opens(tmp_path: Path) -> None:
    held = as_app(tmp_path)
    commit(held, "Add it by hand")
    done = opened(held, session="none")
    assert done.code == 0, done.out
    assert "Shipmill-Origin: hand" in sent(held)["body"]


def test_3964_the_pushed_branch_is_read_beside_the_local_one(tmp_path: Path) -> None:
    held = as_app(tmp_path)
    git = Git(held.root, "t", "t@example.com")
    bare = commit(held, "Add it")
    git.run("update-ref", "refs/remotes/origin/feat/x", "HEAD")
    git.run("commit", "-q", "--amend", "--no-edit", "--trailer", TRAILER)
    found = refusal(held)
    assert f"{bare[:7]} Add it" in found["message"]
    assert found["fix"].endswith(f" && git push --force-with-lease=feat/x:{bare} origin feat/x")


def test_3964_the_fix_mends_the_head_named_not_the_branch_checked_out(tmp_path: Path) -> None:
    held = as_app(tmp_path)
    bare = commit(held, "Add it")
    Git(held.root).run("switch", "-q", "-c", "elsewhere", "origin/HEAD")
    found = refusal(held, head="feat/x")
    assert f"{bare[:7]} Add it" in found["message"]
    assert found["fix"].startswith("git rebase origin/main feat/x --exec ")
    assert found["fix"].endswith(" && git push origin feat/x")


def test_3964_the_fix_quotes_a_branch_name_for_the_shell(tmp_path: Path) -> None:
    held = as_app(tmp_path)
    Git(held.root).run("switch", "-q", "-c", "feat/a&b")
    commit(held, "Add it")
    fix = refusal(held)["fix"]
    assert fix.startswith("git rebase origin/main 'feat/a&b' --exec ")
    assert fix.endswith(" && git push origin 'feat/a&b'")


def test_3964_the_fix_pins_its_lease_as_the_delivery_hook_asks(tmp_path: Path) -> None:
    """D-36: the hook's force-push rule refuses a lease not pinned to a commit, so the fix pins it to the
    pushed head's commit, quoted for the shell with the ref"""
    held = as_app(tmp_path)
    Git(held.root).run("switch", "-q", "-c", "feat/a&b")
    pushed = commit(held, "Add it")
    Git(held.root).run("update-ref", "refs/remotes/origin/feat/a&b", "HEAD")
    fix = refusal(held)["fix"]
    assert fix.endswith(f" && git push '--force-with-lease=feat/a&b:{pushed}' origin 'feat/a&b'")


def test_3964_the_rule_off_reads_no_commit(tmp_path: Path) -> None:
    def unread(top: Path, head: str, base: str) -> Sequence[object]:
        raise AssertionError("the commits were read")

    held = directed(tmp_path)
    held.given["pr_open"] = {"commits": unread}
    assert opened(held).code == 0
