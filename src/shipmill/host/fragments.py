"""Where a repo's changelog fragments are read (spec 013): at a revision through git, as the planner
does; in the checkout, as prepare and doctor do; and what one merge added or removed, as a hotfix does"""

from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.fragments import Fragment, read
from shipmill.host.git import Git
from shipmill.policy.settings import Settings
from shipmill.policy.table import CONFIG_PATH, Table, loads


@dataclass(frozen=True, slots=True)
class AtRevision:
    git: Git
    rev: str

    def has(self, folder: str) -> bool:
        tree = f"{self.rev}:{folder}"
        return self.git.ok("cat-file", "-e", tree) and self.git.run("cat-file", "-t", tree).strip() == "tree"

    def files(self, folder: str) -> list[str]:
        tree = f"{self.rev}:{folder}"
        if not self.has(folder):
            raise ShipmillError(f"[changelog] fragments names {folder}, which is not a folder at {self.rev[:12]}")
        found = []
        for line in self.git.run("ls-tree", "-r", "-z", tree).split("\0"):
            if not line:
                continue
            meta, name = line.split("\t", 1)
            kind = meta.split()[1]
            if kind != "blob":
                raise ShipmillError(f"{folder}/{name}: a {kind} in the fragments folder; a fragment is a file")
            found.append(name)
        return found

    def text(self, path: str) -> str:
        found = self.git.show(self.rev, path)
        if found is None:
            raise ShipmillError(f"no {path} at {self.rev[:12]}")
        return found


@dataclass(frozen=True, slots=True)
class ChangedBy:
    """The files a commit changed under the folder against its first parent, on one side of
    the diff: after it, the ones it added or modified; before it, the ones it deleted or
    modified. A hotfix's merge ships the entries the first holds and the second lacks (spec
    013), so a renamed or edited fragment ships only what the merge added. Reading only the
    diff never needs the folder at the first parent."""

    git: Git
    rev: str
    before: bool

    def files(self, folder: str) -> list[str]:
        out = self.git.run(
            "diff",
            "--name-only",
            "-z",
            "--no-renames",
            f"--diff-filter={'DM' if self.before else 'AM'}",
            f"{self.rev}^1",
            self.rev,
            "--",
            f"{folder}/",
        )
        return [p[len(folder) + 1 :] for p in out.split("\0") if p]

    def text(self, path: str) -> str:
        return AtRevision(self.git, f"{self.rev}^1" if self.before else self.rev).text(path)


@dataclass(frozen=True, slots=True)
class InCheckout:
    root: Path

    def files(self, folder: str) -> list[str]:
        base = self.root / folder
        if not base.is_dir():
            raise ShipmillError(f"[changelog] fragments names {folder}, which is not a folder in {self.root}")
        return [p.relative_to(base).as_posix() for p in base.rglob("*") if not p.is_dir()]

    def text(self, path: str) -> str:
        return (self.root / path).read_text(encoding="utf-8")


def at_revision(git: Git, policy: Settings, rev: str) -> list[Fragment]:
    """The fragments at rev; none when the policy sets no fragments folder, or when rev
    predates the folder (D-27)"""
    if policy.fragments is None:
        return []
    source = AtRevision(git, rev)
    # HEAD is the revision shipmill runs on: a missing folder there fails whatever its config says
    if not source.has(policy.fragments) and git.sha(rev) != git.sha("HEAD") and not _sets_fragments(git, rev):
        return []
    return read(source, policy.fragments, policy.style)


def in_stamped_checkout(git: Git, policy: Settings) -> list[Fragment]:
    """The fragments a stable stamp releases, from the clean checkout at the release's base;
    none when the policy sets no fragments folder, or when that commit predates the folder:
    its tree has no folder and its own config doesn't set [changelog] fragments (D-27)"""
    if policy.fragments is None:
        return []
    if not AtRevision(git, "HEAD").has(policy.fragments) and not _sets_fragments(git, "HEAD"):
        return []
    return in_checkout(git.root, policy)


def _sets_fragments(git: Git, rev: str) -> bool:
    """Whether rev's own config, read through git, sets [changelog] fragments. Only that key
    is read: the rest of an older config may not pass today's schema, and needn't. A config
    there that isn't TOML, or whose [changelog] or fragments has the wrong type, fails (D-27)"""
    path = CONFIG_PATH.as_posix()
    text = git.show(rev, path)
    if text is None:
        return False
    where = f"{path} at {git.sha(rev)[:12]}"
    changelog = Table(loads(text, where), where).table("changelog", optional=True)
    if "fragments" not in changelog.raw:
        return False
    changelog.string("fragments")
    return True


def added_by(git: Git, policy: Settings, merge: str) -> list[Fragment]:
    """The fragments merge added or modified against its first parent, as merge has them;
    none when the policy sets no fragments folder"""
    return [] if policy.fragments is None else read(ChangedBy(git, merge, False), policy.fragments, policy.style)


def removed_by(git: Git, policy: Settings, merge: str) -> list[Fragment]:
    """The fragments merge deleted or modified against its first parent, as the parent has
    them; none when the policy sets no fragments folder"""
    return [] if policy.fragments is None else read(ChangedBy(git, merge, True), policy.fragments, policy.style)


def in_checkout(root: Path, policy: Settings) -> list[Fragment]:
    """The fragments in the checkout; none when the policy sets no fragments folder"""
    return [] if policy.fragments is None else read(InCheckout(root), policy.fragments, policy.style)
