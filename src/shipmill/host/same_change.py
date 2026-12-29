"""Whether a pull request's change at one head is its change at another, read from the checkout's git: the
answered head's change against the judged one's, byte for byte, by git's own merge, by the spec's text,
or with only main's changes and moved pins between them. What git can't read covers nothing"""

import functools
import json
import os
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import patch
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.gate.renumbering import log_change, moved_ids
from shipmill.domain.gate.same_spec import TEMPLATE, SpecComparison, SpecTexts, compared
from shipmill.domain.grammar import SPEC_NAME
from shipmill.domain.items.triage_text import spec_status_of
from shipmill.host.decision_file import committed
from shipmill.host.merge_base import git, quiet

LINE_DIFF = ("diff", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames", "--unified=0")
PLUGIN_JSON = ".claude-plugin/plugin.json"


def has_commit(checkout: str, sha: str) -> bool:
    """Whether the checkout holds the commit, fetched from origin when it doesn't yet"""
    if quiet(checkout, "cat-file", "-e", f"{sha}^{{commit}}") is not None:
        return True
    quiet(checkout, "fetch", "--quiet", "origin", sha)
    return quiet(checkout, "cat-file", "-e", f"{sha}^{{commit}}") is not None


def own_change(checkout: str, base_ref: str, sha: str, leaving: tuple[str, ...] = ()) -> str:
    """The pull request's own change at a head: the patch from its merge-base with the base to it,
    leaving out the files named"""
    merge_base = git(checkout, "merge-base", base_ref, sha).strip()
    paths = ("--", ".", *(f":(exclude,literal){path}" for path in leaving)) if leaving else ()
    return git(checkout, "diff", "--no-color", "--no-ext-diff", merge_base, sha, *paths)


def log_in(checkout: str) -> Callable[[str], Mapping[str, str]]:
    """A reader of the decisions log at a commit of the checkout, each commit read once"""

    @functools.cache
    def read(commit: str) -> Mapping[str, str]:
        try:
            return committed(Path(checkout), commit)
        except ShipmillError as error:
            raise GateError(str(error)) from error

    return read


def file_in(checkout: str) -> Callable[[str, str], str | None]:
    """A reader of a file's text at a commit of the checkout, None when the commit hasn't it"""

    def read(commit: str, path: str) -> str | None:
        if quiet(checkout, "cat-file", "-e", f"{commit}:{path}") is None:
            return None
        return git(checkout, "show", f"{commit}:{path}")

    return read


def spec_comparison(checkout: str, base_ref: str, spec: str, answered: str, head: str) -> SpecComparison | None:
    """The spec's change at the answered head against its change at the judged one, each head and base_ref
    a commit the checkout holds (D-81); None for a path that is no spec, or a head without the file"""
    name = SPEC_NAME.fullmatch(PurePosixPath(spec).name)
    if name is None or PurePosixPath(spec).is_absolute():
        return None
    read = file_in(checkout)
    then, now = read(answered, spec), read(head, spec)
    if then is None or now is None:
        return None
    answered_base = git(checkout, "merge-base", base_ref, answered).strip()
    head_base = git(checkout, "merge-base", base_ref, head).strip()
    texts = SpecTexts(read(answered_base, spec) or "", then, read(head_base, spec) or "", now)
    template = read(base_ref, (PurePosixPath(spec).parent / "TEMPLATE.md").as_posix()) or TEMPLATE
    return compared(
        int(name.group().split("-")[0]),
        texts,
        template,
        moved_ids(log_in(checkout), answered_base, answered, head_base, head),
    )


def same_approval(checkout: str, base_ref: str, spec: str, answered: str, head: str) -> bool:
    """Whether the maintainer's answer at one head covers the spec at another (D-81)"""
    try:
        found = spec_comparison(checkout, base_ref, spec, answered, head)
    except GateError:  # a git read that fails covers nothing
        return False
    return found is not None and found.same


def same_change(checkout: str, base_ref: str, answered: str, head: str, specs: tuple[str, ...]) -> bool:
    """Whether the answered head's own change is the judged head's, each against its own merge-base:
    a spec PR's spec files by same-approval (D-81), the decisions log by entry, every other file's
    patch byte for byte, or, when main changed one of those files since, the judged head being what
    git itself makes of the answered head on its new base (own_merge, #2074). A D-n the PR claims
    (a heading its change to the log adds) renumbered by a
    rebase (D-49) is format, matched by its title as same-approval matches it: the one id mapping
    old to new is applied to the answered side's log and other files, so an entry that differs
    only in its id, and the lines citing it, read the same, while a changed entry, a second new
    one, or a line citing another decision differs; when main changed a file citing it too, git's
    merge reads the same once the lines the PR added citing it are renumbered (#2389). A head the
    checkout can't read isn't"""
    if not has_commit(checkout, answered) or not has_commit(checkout, head):
        return False
    if not all(same_approval(checkout, base_ref, spec, answered, head) for spec in specs):
        return False
    read = log_in(checkout)
    answered_base = git(checkout, "merge-base", base_ref, answered).strip()
    head_base = git(checkout, "merge-base", base_ref, head).strip()
    moved = moved_ids(read, answered_base, answered, head_base, head)
    if log_change(read, answered_base, answered, moved) != log_change(read, head_base, head, {}):
        return False
    logged = dict.fromkeys(path for sha in (answered_base, answered, head_base, head) for path in read(sha))
    leaving = (*specs, *logged)
    if patch.same_patches(
        own_change(checkout, base_ref, answered, leaving), own_change(checkout, base_ref, head, leaving), moved
    ):
        return True
    return own_merge(checkout, head_base, answered, head, leaving, moved)


def own_merge(
    checkout: str,
    head_base: str,
    answered: str,
    head: str,
    leaving: tuple[str, ...],
    moved: Mapping[int, int] | None = None,
) -> bool:
    """Whether the judged head is what git itself makes of the answered head on the judged head's
    base (#2074): `git merge-tree --write-tree` merges the answered head into head_base, the judged
    head's merge-base with the base, without a conflict, and the tree it writes has every file as
    the judged head has it, the files named aside, which same_change reads its own way. So a
    rebase or a merge of the base that git did on its own keeps the same own change, whatever
    main changed in the pull request's files since, and a line, a file, or a place in a file that
    differs from git's merge doesn't. With moved, the D-n ids the rebase moved (D-49), two
    things more read the same (#2389), since main took the id the PR claimed: a conflict only in
    the files named, the decisions log both appended an entry to, and a file that differs from
    git's merge only where a line the answered head's own change put there cites a moved id,
    written there as the id it moved to (only_renumbered). Any other
    conflict, which someone resolved (S-055-20's case), a git that can't write the tree (before
    2.38), or any other failure reads as a difference. The names are read as bytes, as git wrote
    them: quiet() strips white space, and a file named as one of the files named after a space
    would pass for it"""
    moved = moved or {}
    aside = {path.encode() for path in leaving}
    cmd = ["git", "-C", checkout, "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z"]
    merging = subprocess.run([*cmd, head_base, answered], capture_output=True)
    tree, *conflicted = merging.stdout.split(b"\0")
    # a conflict only in the files same_change reads its own way, over a claim main took
    spared = merging.returncode == 1 and bool(moved) and all(path in aside for path in conflicted if path)
    if not tree or not (merging.returncode == 0 or spared):
        return False
    cmd = ["git", "-C", checkout, "diff", "--no-renames", "--name-only", "-z", tree.decode(), head]
    differing = subprocess.run(cmd, capture_output=True)
    if differing.returncode != 0:
        return False
    left = [path for path in differing.stdout.split(b"\0") if path and path not in aside]
    if not left:
        return True
    if not moved:
        return False

    def between(old: str, new: str, path: bytes, lines_only: bool) -> list[patch.Hunk] | None:
        found = _lines(checkout, old, new, os.fsdecode(path))
        return None if found is None else patch.hunks(found, lines_only)

    merged = tree.decode()
    return all(
        patch.only_renumbered(between(merged, head, p, True), between(head_base, merged, p, False), moved) for p in left
    )


def _lines(checkout: str, old: str, new: str, *paths: str) -> bytes | None:
    """The change between two commits as lines, without context; None when git fails"""
    done = subprocess.run(["git", "-C", checkout, *LINE_DIFF, old, new, "--", *paths], capture_output=True)
    return done.stdout if done.returncode == 0 else None


def line_changes(checkout: str, old: str, new: str) -> dict[bytes, patch.LineChange] | None:
    """The lines git diff removes and adds from old to new (`patch.line_changes`); None when git fails"""
    found = _lines(checkout, old, new)
    return None if found is None else patch.line_changes(found)


def main_change_only(checkout: str, base_ref: str, answered: str, head: str, specs: tuple[str, ...]) -> bool:
    """Whether the change from the answered head to the judged head is exactly main's change
    between their merge-bases with the base, file by file on the lines git diff removes and adds
    (line_changes), and every spec named passes specs.py same-approval between the two heads
    (S-055-20, D-108): a rebase that only resolved conflicts with main. same-approval alone
    carries nothing, and a git read that fails, or a binary file, reads as a difference"""
    if not has_commit(checkout, answered) or not has_commit(checkout, head):
        return False
    answered_base = quiet(checkout, "merge-base", base_ref, answered)
    head_base = quiet(checkout, "merge-base", base_ref, head)
    if not answered_base or not head_base:
        return False
    if not all(same_approval(checkout, base_ref, spec, answered, head) for spec in specs):
        return False
    ours = line_changes(checkout, answered, head)
    return ours is not None and ours == line_changes(checkout, answered_base, head_base)


def plugin_version(checkout: str, commit: str) -> str | None:
    """The version .claude-plugin/plugin.json names at commit; None when the file is missing,
    isn't a JSON object, or names no version as a string"""
    if quiet(checkout, "cat-file", "-e", f"{commit}:{PLUGIN_JSON}") is None:
        return None
    try:
        found = json.loads(git(checkout, "show", f"{commit}:{PLUGIN_JSON}"))
    except ValueError:
        return None
    version = found.get("version") if isinstance(found, dict) else None
    return version if isinstance(version, str) and version else None


def pins_moved(checkout: str, base_ref: str, answered: str, head: str, specs: tuple[str, ...]) -> str | None:
    """The plugin version when the change from the answered head to the judged head is main's
    change between their merge-bases plus pin pairs moving a pin to the version
    .claude-plugin/plugin.json names at the judged head's merge-base, and every spec named passes
    specs.py same-approval between the two heads (S-122-1, D-136); None otherwise: a line in no
    pin pair, a pin moved to another version, a line moved, a binary file, a git read that fails,
    a base with no plugin version"""
    if not has_commit(checkout, answered) or not has_commit(checkout, head):
        return None
    answered_base = quiet(checkout, "merge-base", base_ref, answered)
    head_base = quiet(checkout, "merge-base", base_ref, head)
    if not answered_base or not head_base:
        return None
    version = plugin_version(checkout, head_base)
    if version is None:
        return None
    if not all(same_approval(checkout, base_ref, spec, answered, head) for spec in specs):
        return None
    mains = line_changes(checkout, answered_base, head_base)
    lines = _lines(checkout, answered, head)
    ours = None if lines is None else patch.line_blocks(lines)
    if mains is None or ours is None or not patch.pins_only(ours, mains, version):
        return None
    return version


def own_lines(checkout: str, base_ref: str, sha: str) -> dict[bytes, patch.LineChange] | None:
    """A head's own change as line_changes reads it, from its merge-base with the base; None when
    git can't read it or a file is binary (fail closed)"""
    if not has_commit(checkout, sha):
        return None
    merge_base = quiet(checkout, "merge-base", base_ref, sha)
    return line_changes(checkout, merge_base, sha) if merge_base else None


def since(checkout: str, base_ref: str, answered: str, head: str) -> patch.Since | None:
    """Since between two heads, None when either can't be read"""
    then, now = own_lines(checkout, base_ref, answered), own_lines(checkout, base_ref, head)
    return None if then is None or now is None else patch.Since(then, now)


@dataclass(frozen=True)
class HeadChange:
    """The judged head's change against the one at an answered head (`ops.gate_answer.Coverage`). Its base
    and its specs are read when a question first needs them"""

    checkout: str
    head: str
    base_ref: Callable[[], str]
    added: Callable[[], tuple[str, ...]]
    edited: Callable[[], tuple[list[str], list[str]]]
    """The approved specs the pull request changes, and the ones it renames, which carry nothing"""

    def same(self, answered: str) -> bool:
        return same_change(self.checkout, self.base_ref(), answered, self.head, self.added())

    def carried(self, answered: str) -> str | None:
        edited, renamed = self.edited()
        if renamed:
            return None
        specs, base_ref = (*self.added(), *edited), self.base_ref()
        if main_change_only(self.checkout, base_ref, answered, self.head, specs):
            return ""
        return pins_moved(self.checkout, base_ref, answered, self.head, specs)

    def readable(self, answered: str) -> bool:
        return has_commit(self.checkout, answered) and has_commit(self.checkout, self.head)

    def approved(self, answered: str, spec: str) -> bool:
        return spec_status_of(file_in(self.checkout)(answered, spec) or "") == "approved"

    def same_spec(self, answered: str, spec: str) -> bool:
        return same_approval(self.checkout, self.base_ref(), spec, answered, self.head)


def pull_base(checkout: str, branch: str) -> str:
    """origin/<branch>, which a head's own change is read against; one the checkout lacks stops the gate"""
    ref = f"origin/{branch}"
    if quiet(checkout, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}") is None:
        raise GateError(f"{ref} is not in {checkout}: run `git -C {checkout} fetch origin`")
    return ref
