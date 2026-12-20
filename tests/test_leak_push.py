"""Spec 081: `shipmill leaks push` refuses a push whose new commits or destination ref names
hold a private term (to a public repo), a secret's exact value, or a known token format, on
temporary git repos. No test reaches the network: the remote's tracking refs are set by hand
and gh's visibility read is a capture. Names are invented: `Acme`, `example` hosts"""

import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill.cli import main
from shipmill.errors import ReleaseError
from shipmill.gitrepo import Git
from shipmill.leak_push import PUSH_FIX, Push, outgoing
from shipmill.leaks import PRIVATE_FILE, LeakRefused

from .conftest import TEMPLATES, no_auto_maintenance

REPO = "acme/widgets"
TERMS = 'terms = ["Acme Rocket", "acmerocket"]\n'
TOKEN_VALUE = "acme-example-0123456789"
GITHUB_TOKEN = "ghp" + "_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"  # put together at run time
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
RANDOM = "".join(ALPHABET[(i * 7) % len(ALPHABET)] for i in range(40))  # a high-entropy string


@dataclass
class Visibility:
    """Stands in for `gh api repos/<r> --jq .visibility`"""

    answer: str = "public"
    calls: list[list[str]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        self.calls.append(list(argv))
        return 0, f"{self.answer}\n"


@dataclass(frozen=True)
class Box:
    root: Path
    home: Path
    fakes: Path  # a PATH folder holding a gh, never run: its reads go through the capture

    @property
    def git(self) -> Git:
        return Git(self.root, "t", "t@example.com")

    def env(self) -> dict[str, str]:
        return {"PATH": str(self.fakes)}

    def commit(self, files: Mapping[str, str | bytes | None], message: str = "change") -> str:
        """A commit writing files (None removes one); its SHA"""
        for name, text in files.items():
            path = self.root / name
            if text is None:
                self.git.run("rm", "-q", "--", name)
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(text, bytes):
                path.write_bytes(text)
            else:
                path.write_text(text, encoding="utf-8")
            self.git.run("add", "--", name)
        self.git.run("commit", "-q", "-m", message)
        return self.git.sha()

    def pushed(self, branch: str = "main") -> None:
        """origin's tracking ref at HEAD, as after a push"""
        self.git.run("update-ref", f"refs/remotes/origin/{branch}", "HEAD")


def _pushed_demo(root: Path) -> None:
    """box's checkout: one commit on main, pushed to its origin"""
    subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
    Git(root).run("remote", "add", "origin", f"https://github.com/{REPO}.git")
    no_auto_maintenance(root)
    made = Box(root, root, root)  # its home and fakes are the test's own
    made.commit({"README.md": "# demo\n\nAbout the Acme Rocket launch.\n", "notes.md": "one\ntwo\n"}, "init")
    made.pushed()


@pytest.fixture
def box(tmp_path: Path) -> Box:
    """A pushed checkout of the demo repo: a copy of the session's one (#3137)"""
    root = tmp_path / "demo"
    TEMPLATES.copy(root, "test_leak_push.box", _pushed_demo)
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    gh = fakes / "gh"
    gh.write_text("#!/bin/sh\nexit 9\n", encoding="utf-8")
    gh.chmod(0o700)
    home = tmp_path / "home"
    (home / PRIVATE_FILE).parent.mkdir(parents=True)
    return Box(root, home, fakes)


def private(box: Box, text: str = TERMS) -> None:
    (box.home / PRIVATE_FILE).write_text(text, encoding="utf-8")


def leaks_push(box: Box, *args: str, capture: Visibility | None = None) -> int:
    return main(
        ["leaks", "push", "--repo", str(box.root), *args],
        environ=box.env(),
        home=box.home,
        gh_capture=capture or Visibility(),
    )


def refused(box: Box, *args: str, capture: Visibility | None = None) -> list[str]:
    """`leaks push args` refused; its refusal's lines"""
    with pytest.raises(LeakRefused) as caught:
        leaks_push(box, *args, capture=capture)
    said = str(caught.value)
    assert said.endswith(PUSH_FIX)
    return said.splitlines()


# -- S-081-9 -------------------------------------------------------------------------------------


def test_s081_9_a_term_in_an_added_line_is_refused_naming_the_commit_path_and_line(box: Box) -> None:
    private(box)
    sha = box.commit({"notes.md": "one\ntwo\nthree, for acme  rocket\n"})
    lines = refused(box, "origin", "main")
    assert lines[0] == f"shipmill leaks push: refused, nothing was sent ({REPO} is public)"
    assert f'  term: commit {sha[:7]}, notes.md, line 3, names the private term "Acme Rocket"' in lines


def test_s081_9_a_term_in_a_path_it_adds_or_renames_to_is_refused(box: Box) -> None:
    private(box)
    added = box.commit({"docs/acmerocket-plan.md": "plain\n"})
    lines = refused(box, "origin", "main")
    assert f'  term: commit {added[:7]}\'s path names the private term "acmerocket"' in lines
    box.pushed()
    box.git.run("mv", "notes.md", "acmerocket.md")
    renamed = box.commit({})
    lines = refused(box, "origin", "main")
    assert f'  term: commit {renamed[:7]}\'s path names the private term "acmerocket"' in lines


def test_s081_9_a_term_in_a_message_is_refused(box: Box) -> None:
    private(box)
    sha = box.commit({"notes.md": "one\ntwo\nthree\n"}, "Plain title\n\nAs the Acme Rocket team asked")
    lines = refused(box, "origin", "main")
    assert f'  term: commit {sha[:7]}\'s message, line 3, names the private term "Acme Rocket"' in lines


def test_s081_9_a_term_in_the_destination_ref_is_refused(box: Box) -> None:
    private(box)
    box.commit({"notes.md": "one\ntwo\nthree\n"})
    lines = refused(box, "origin", "HEAD:feat/acmerocket-launch")
    assert '  term: the destination ref names the private term "acmerocket"' in lines


def test_s081_9_a_term_only_in_a_line_the_push_doesnt_add_passes(box: Box) -> None:
    """README.md names the term in a line the remote has; the push changes another line of it"""
    private(box)
    box.commit({"README.md": "# demo, renamed\n\nAbout the Acme Rocket launch.\n"})
    assert leaks_push(box, "origin", "main") == 0


def test_s081_9_a_term_in_a_commit_the_remote_has_passes(box: Box) -> None:
    private(box)
    box.commit({"notes.md": "one\ntwo\nacme rocket\n"}, "Acme Rocket notes")
    box.pushed()
    box.commit({"other.md": "plain\n"})
    assert leaks_push(box, "origin", "main") == 0


def test_s081_9_with_no_refspec_the_current_branch_is_read(box: Box) -> None:
    private(box)
    box.git.run("switch", "-q", "-c", "feat/x")
    sha = box.commit({"notes.md": "acme rocket\n"})
    assert f"commit {sha[:7]}, notes.md, line 1," in "\n".join(refused(box))
    assert f"commit {sha[:7]}" in "\n".join(refused(box, "origin"))


def test_s081_9_every_branch_and_tag_with_their_flags(box: Box) -> None:
    private(box)
    box.git.run("switch", "-q", "-c", "side")
    side = box.commit({"side.md": "acme rocket\n"})
    box.git.run("switch", "-q", "main")
    assert leaks_push(box, "origin", "main") == 0
    assert f"commit {side[:7]}" in "\n".join(refused(box, "--all", "origin"))
    assert f"commit {side[:7]}" in "\n".join(refused(box, "--branches", "origin"))
    assert f"commit {side[:7]}" in "\n".join(refused(box, "origin", "refs/heads/*:refs/heads/*"))
    box.git.run("tag", "v1", "side")
    box.git.run("branch", "-D", "side")
    assert f"commit {side[:7]}" in "\n".join(refused(box, "--tags", "origin"))
    assert f"commit {side[:7]}" in "\n".join(refused(box, "--mirror", "origin"))


def test_s081_11_the_hooks_arguments_parse(box: Box) -> None:
    """The hook passes the push's flags, then `--` and its remote and refspecs"""
    private(box)
    sha = box.commit({"notes.md": "acme rocket\n"})
    assert f"commit {sha[:7]}" in "\n".join(refused(box, "--", "origin", "main"))
    assert f"commit {sha[:7]}" in "\n".join(refused(box, "--all", "--", "origin"))
    assert leaks_push(box, "--", "origin", ":main") == 0


def test_s081_9_a_refspec_that_only_deletes_sends_nothing(box: Box) -> None:
    private(box)
    box.commit({"notes.md": "acme rocket\n"})
    assert leaks_push(box, "origin", ":refs/heads/old") == 0


def test_s081_9_a_binary_file_is_left_out(box: Box) -> None:
    private(box)
    box.commit({"logo.bin": b"\x00\x01acme rocket\x00"})
    assert leaks_push(box, "origin", "main") == 0


@pytest.mark.parametrize(
    ("where", "attributes"),
    [(".gitattributes", "*.md -diff"), (".gitattributes", "*.md binary"), (".git/info/attributes", "notes.md -diff")],
)
def test_s081_9_no_gitattributes_line_hides_a_text_files_added_lines(box: Box, where: str, attributes: str) -> None:
    """A text file an attributes file marks binary is still read: no file of the repo or the
    checkout turns the check off (D-94)"""
    private(box)
    (box.root / where).write_text(f"{attributes}\n", encoding="utf-8")
    sha = box.commit({"notes.md": "one\ntwo\nacme rocket\n"})
    assert f'  term: commit {sha[:7]}, notes.md, line 3, names the private term "Acme Rocket"' in refused(
        box, "origin", "main"
    )


def test_s081_9_the_visibility_is_read_once_and_only_with_a_term(box: Box) -> None:
    box.commit({"notes.md": "one\n"})
    capture = Visibility()
    assert leaks_push(box, "origin", "main", capture=capture) == 0
    assert capture.calls == []
    private(box)
    capture = Visibility()
    assert leaks_push(box, "origin", "main", capture=capture) == 0
    assert capture.calls == [[str(box.fakes / "gh"), "api", f"repos/{REPO}", "--jq", ".visibility"]]


def test_s081_9_a_remote_off_github_is_public(box: Box) -> None:
    private(box)
    box.git.run("remote", "add", "mirror", "https://git.example.com/acme/widgets.git")
    box.git.run("update-ref", "refs/remotes/mirror/main", "refs/remotes/origin/main")
    box.commit({"notes.md": "acme rocket\n"})
    lines = refused(box, "mirror", "main", capture=Visibility("private"))
    assert lines[0] == (
        "shipmill leaks push: refused, nothing was sent (it goes to no repo on github.com, so it is checked as public)"
    )


def test_s081_9_a_merge_is_read_against_its_first_parent(box: Box) -> None:
    """The side commit is read by itself, and the merge against main, its first parent, so the
    side's lines are its added lines too; main's own commit is no added line of the merge"""
    private(box)
    box.git.run("switch", "-q", "-c", "side")
    side = box.commit({"side.md": "acme rocket\n"})
    box.git.run("switch", "-q", "main")
    box.commit({"notes.md": "one\ntwo\nAcme Rocket\n"})
    box.pushed()
    box.git.run("merge", "-q", "--no-edit", "side")
    merge = box.git.sha()
    said = "\n".join(refused(box, "origin", "main"))
    assert f"commit {side[:7]}, side.md, line 1," in said
    assert f"commit {merge[:7]}, side.md, line 1," in said
    assert "notes.md" not in said


def test_a_source_that_names_no_commit_is_refused_naming_it_and_claims_no_leak(box: Box) -> None:
    """#1542: a ref the push names that doesn't exist yet, such as one an earlier part of the same
    Bash command creates, is a check that can't read the push, never a finding"""
    for source in ("new", "new:new", "refs/heads/new"):
        with pytest.raises(ReleaseError) as caught:
            leaks_push(box, "origin", source)
        assert not isinstance(caught.value, LeakRefused)
        said = str(caught.value)
        assert "`new`" in said or "`refs/heads/new`" in said
        assert "doesn't exist in this checkout yet" in said
        assert "unknown revision" not in said


def test_a_tag_on_a_tree_or_blob_still_lets_tags_and_mirror_pass(box: Box) -> None:
    """#1542: a ref that exists but names no commit, such as a tag on a tree, isn't missing;
    `--tags` and `--mirror` pass with it as they did before the ref check"""
    private(box)
    box.git.run("tag", "tree-tag", "HEAD^{tree}")
    assert leaks_push(box, "--tags", "origin") == 0
    assert leaks_push(box, "--mirror", "origin") == 0


@pytest.mark.parametrize(
    "refspec",
    ["main", "HEAD", "refs/heads/main", "main:feat/y", "HEAD:refs/heads/feat/y", "+main", "v2", "refs/tags/v2"],
)
def test_every_source_form_that_names_a_commit_is_still_read(box: Box, refspec: str) -> None:
    """#1542: a branch, HEAD, src:dst, a full ref name, and an annotated tag each resolve"""
    private(box)
    sha = box.commit({"notes.md": "acme rocket\n"})
    box.git.run("tag", "-a", "v2", "-m", "release", "HEAD")
    assert f"commit {sha[:7]}" in "\n".join(refused(box, "origin", refspec))


# -- S-081-10 ------------------------------------------------------------------------------------


def test_s081_10_a_secret_value_is_refused_in_a_private_repo_though_a_later_commit_removes_it(box: Box) -> None:
    private(box)
    (box.root / ".env").write_text(f"API_TOKEN={TOKEN_VALUE}\n", encoding="utf-8")
    added = box.commit({"config.py": f'TOKEN = "{TOKEN_VALUE}"\n'})
    box.commit({"config.py": "TOKEN = None\n"})
    capture = Visibility("private")
    lines = refused(box, "origin", "main", capture=capture)
    assert lines[0] == f"shipmill leaks push: refused, nothing was sent ({REPO} is private)"
    assert f"  secret-value: commit {added[:7]}, config.py, line 1, holds the value of API_TOKEN from .env" in lines
    assert TOKEN_VALUE not in "\n".join(lines)


def test_s081_10_a_known_format_is_refused_though_a_later_commit_removes_it(box: Box) -> None:
    added = box.commit({"deploy.sh": f"echo start\nexport GH={GITHUB_TOKEN}\n"})
    box.commit({"deploy.sh": None})
    lines = refused(box, "origin", "main", capture=Visibility("private"))
    assert f"  secret-format: commit {added[:7]}, deploy.sh, line 2, holds a GitHub token (ghp_…)" in lines
    assert GITHUB_TOKEN[4:] not in "\n".join(lines)


def test_s081_10_a_term_in_a_private_repo_passes(box: Box) -> None:
    private(box)
    box.commit({"notes.md": "acme rocket\n"}, "Acme Rocket")
    assert leaks_push(box, "origin", "main", capture=Visibility("private")) == 0


def test_s081_10_a_malformed_private_file_refuses_every_push(box: Box) -> None:
    private(box, "terms = [3]\n")
    box.commit({"notes.md": "plain\n"})
    with pytest.raises(ReleaseError, match="terms must be a list of strings") as caught:
        leaks_push(box, "origin", "main")
    assert not isinstance(caught.value, LeakRefused)


# -- S-081-8 on a push ---------------------------------------------------------------------------


def test_s081_8_a_high_entropy_line_warns_and_the_push_goes_on(box: Box, capsys: pytest.CaptureFixture[str]) -> None:
    sha = box.commit({"keys.txt": f"one\nvalue {RANDOM}\n", "uv.lock": f"hash = {RANDOM[::-1]}\n"})
    assert leaks_push(box, "origin", "main") == 0
    assert capsys.readouterr().err.splitlines() == [
        f"shipmill leaks: warning: high-entropy: commit {sha[:7]}, keys.txt, line 2, holds a high-entropy string"
        f" of 40 characters ({RANDOM[:4]}…)"
    ]


# -- what a push sends ---------------------------------------------------------------------------


def test_outgoing_reads_each_commit_by_itself(box: Box) -> None:
    first = box.commit({"notes.md": "one\ntwo\nadded\n"})
    second = box.commit({"notes.md": "one\ntwo\n", "new.md": "x\ny\n"})
    sent = outgoing(box.git, Push("origin", ("main",)))
    assert sent.repo == REPO
    texts = [(t.where, t.text) for t in sent.texts]
    assert (f"commit {first[:7]}, notes.md", "added") in texts
    assert (f"commit {second[:7]}, new.md", "x\ny") in texts
    assert (f"commit {second[:7]}'s path", "notes.md") in texts
    assert ("the destination ref", "main") in texts
    assert sent.lines[f"commit {first[:7]}, notes.md"] == (3,)


# -- #1931: a push that names a URL --------------------------------------------------------------

CREDENTIALS = "x-access-token:" + "${TOKEN}"  # a URL's userinfo, templated, put together at run time


class Offline(Git):
    """A Git whose `ls-remote` of a URL off this machine answers listing (None: it fails, as an
    unreachable host does), so no test reaches the network; a local path's is git's own"""

    def __init__(self, root: Path, listing: str | None = None) -> None:
        super().__init__(root, "t", "t@example.com")
        self.listing = listing
        self.listed: list[str] = []

    def run(self, *args: str, stdin: bytes | None = None) -> str:
        if args[:1] == ("ls-remote",):
            url = args[-1]
            self.listed.append(url)
            if not url.startswith(("/", "file://")):
                if self.listing is None:
                    raise ReleaseError(f"git {' '.join(args)} failed: fatal: unable to access '{url}': no network")
                return self.listing
        return super().run(*args, stdin=stdin)


def commits_read(git: Git, push: Push) -> set[str]:
    """The short SHAs of the commits outgoing reads for push"""
    return {t.where.removeprefix("commit ")[:7] for t in outgoing(git, push).texts if t.where.startswith("commit ")}


@pytest.mark.parametrize(
    "url",
    [
        f"https://github.com/{REPO}.git",
        f"https://github.com/{REPO}",
        f"https://github.com/{REPO}/",
        f"https://github.com/{REPO}.git/",
        f"http://GitHub.COM/{REPO}.git",
        f"git@github.com:{REPO}.git",
        f"git@GITHUB.com:{REPO}",
        f"ssh://git@github.com/{REPO}.git",
        f"https://{CREDENTIALS}@github.com/{REPO}.git",
        f"https://x-access-token@github.com/{REPO}",
    ],
)
def test_1931_a_url_push_to_a_configured_remotes_repo_reads_only_what_it_lacks(box: Box, url: str) -> None:
    """The URL names origin's repo in another form: origin's tracking refs are what it has, so
    its commits aren't read again, and the destination isn't asked"""
    new = box.commit({"notes.md": "one\ntwo\nthree\n"})
    git = Offline(box.root)
    for refspec in (f"{new}:refs/heads/feat/x", "main", "HEAD:feat/x"):
        assert commits_read(git, Push(url, (refspec,))) == {new[:7]}
    assert git.listed == []


def test_1931_a_url_push_to_a_remotes_push_url_reads_only_what_it_lacks(box: Box) -> None:
    box.git.run("remote", "add", "fork", "https://git.example.com/acme/fetch-only.git")
    box.git.run("remote", "set-url", "--push", "fork", "git@git.example.com:acme/fork.git")
    box.commit({"notes.md": "one\n"}, "on the fork")
    box.git.run("update-ref", "refs/remotes/fork/main", "HEAD")
    new = box.commit({"notes.md": "one\ntwo\n"})
    git = Offline(box.root)
    assert commits_read(git, Push("https://git.example.com/acme/fork", ("main",))) == {new[:7]}
    assert git.listed == []


def test_1931_a_url_push_reads_every_new_commit_and_a_named_remote_is_unchanged(box: Box) -> None:
    first = box.commit({"notes.md": "one\n"})
    second = box.commit({"notes.md": "one\ntwo\n"})
    git = Offline(box.root)
    want = {first[:7], second[:7]}
    assert commits_read(git, Push(f"https://github.com/{REPO}.git", (f"{second}:refs/heads/feat/x",))) == want
    assert commits_read(git, Push("origin", ("main",))) == want
    assert commits_read(git, Push(None, ())) == want
    assert outgoing(git, Push(f"https://{CREDENTIALS}@github.com/{REPO}.git", ("main",))).repo == REPO
    assert git.listed == []


def test_1931_a_url_no_remote_names_is_read_against_the_destinations_refs(box: Box, tmp_path: Path) -> None:
    """With no configured remote for the URL, the destination's ref tips that this checkout has
    are what it has; a tip this checkout lacks is skipped"""
    bare = tmp_path / "dest.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    box.git.run("push", "-q", str(bare), "main")
    other = tmp_path / "other"
    subprocess.run(["git", "init", "-q", "-b", "main", str(other)], check=True)
    Git(other, "t", "t@example.com").run("commit", "-q", "--allow-empty", "-m", "elsewhere")
    Git(other).run("push", "-q", str(bare), "main:refs/heads/elsewhere")
    pushed = box.git.sha()
    new = box.commit({"notes.md": "one\ntwo\nthree\n"})
    git = Offline(box.root)
    for url in (str(bare), f"file://{bare}", f"{bare}/"):
        assert commits_read(git, Push(url, ("main",))) == {new[:7]}
    assert pushed[:7] not in commits_read(git, Push(str(bare), ("main",)))
    assert len(git.listed) == 4


def test_1931_a_url_whose_refs_cant_be_read_refuses_without_its_credentials(box: Box) -> None:
    """A destination ls-remote can't read is a check that can't finish, never a finding, and the
    refusal doesn't repeat the URL's userinfo"""
    box.commit({"notes.md": "one\n"})
    url = f"https://{CREDENTIALS}@git.example.com/acme/elsewhere.git"
    with pytest.raises(ReleaseError) as caught:
        outgoing(Offline(box.root), Push(url, ("main",)))
    assert not isinstance(caught.value, LeakRefused)
    said = str(caught.value)
    assert "git.example.com/acme/elsewhere.git" in said
    assert "${TOKEN}" not in said
    assert "x-access-token" not in said


def test_1931_a_url_of_another_repo_with_nothing_there_reads_every_commit(box: Box) -> None:
    pushed = box.git.sha()
    new = box.commit({"notes.md": "one\n"})
    git = Offline(box.root, listing="")
    assert commits_read(git, Push("https://github.com/acme/other.git", ("main",))) == {pushed[:7], new[:7]}
    assert git.listed == ["https://github.com/acme/other.git"]


class Recording(Offline):
    """An Offline Git that keeps what each `rev-list --stdin` reads on its stdin"""

    def __init__(self, root: Path, listing: str | None = None) -> None:
        super().__init__(root, listing)
        self.fed: list[str] = []

    def run(self, *args: str, stdin: bytes | None = None) -> str:
        if args[:1] == ("rev-list",) and "--stdin" in args and stdin is not None:
            self.fed.append(stdin.decode())
        return super().run(*args, stdin=stdin)


def test_1931_destination_tips_reach_rev_list_as_negated_lines(box: Box) -> None:
    """S-081-9: each tip the destination has is a `^<sha>` line, which every git reads; a
    `--not` line on rev-list's stdin needs git 2.42, so no line starts with `--`"""
    pushed = box.git.sha()
    new = box.commit({"notes.md": "one\n"})
    git = Recording(box.root, listing=f"{pushed}\trefs/heads/main\n")
    assert commits_read(git, Push("https://github.com/acme/other.git", ("main",))) == {new[:7]}
    assert len(git.fed) == 1
    lines = git.fed[0].splitlines()
    assert f"^{pushed}" in lines
    assert not any(line.startswith("--") for line in lines)
