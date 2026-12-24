"""The product's direction, docs/product.md (spec 024): the mission, users, goals, non-goals,
and quality bar the agents work toward. Its grammar is fixed so code reads it without a model:
a level-one heading naming the product, then the five sections in order, the four list
sections holding only `- <prefix>-<n>: <text>` items. A section may move to its own file
under docs/product/ through a single `See [<section>](product/<file>.md).` line. A goal may
carry one measure on the line right after it, `  measure: <metric> <comparison> <target>`
(spec 027), and in a component repo one serves line naming the product goals it serves,
`  serves: G-n[, G-n ...]`, right under its item line or its measure line (spec 071). Only
the maintainer merges a change to it (D-34); the edit commands at the end write one item
line, or a goal's measure or serves line, in the working tree, never a commit. `check` and
`read` also read it as committed at a git ref (spec 034), so the watch checks the default
branch's direction rather than whatever the checkout holds. A goal's text is of one of two
kinds (spec 105), a goal, `<outcome>. Check: <check>. By: <horizon>`, or a standing measure,
`Held: <statement>. Threshold: <threshold>. Source: <source>`, or of neither, as written
before spec 105"""

import functools
import posixpath
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath

from shipmill import cli_command
from shipmill.agents import ProductConfig
from shipmill.domain.items.goal import GoalEnd as GoalEnd
from shipmill.errors import ReleaseError
from shipmill.gitrepo import Git
from shipmill.lineedit import Document, LineText, history_numbers
from shipmill.policy import direction as grammar
from shipmill.policy.direction import DIRECTION as DIRECTION
from shipmill.policy.direction import Body as Body
from shipmill.policy.direction import Comparison as Comparison
from shipmill.policy.direction import Direction as Direction
from shipmill.policy.direction import DirectionItem as DirectionItem
from shipmill.policy.direction import DirectionReading as DirectionReading
from shipmill.policy.direction import GoalForm as GoalForm
from shipmill.policy.direction import GoalKind as GoalKind
from shipmill.policy.direction import Horizon as Horizon
from shipmill.policy.direction import ItemId as ItemId
from shipmill.policy.direction import Measure as Measure
from shipmill.policy.direction import MeasureForm as MeasureForm
from shipmill.policy.direction import Metric as Metric
from shipmill.policy.direction import OutsideRepo as OutsideRepo
from shipmill.policy.direction import Prefix as Prefix
from shipmill.policy.direction import Problem as Problem
from shipmill.policy.direction import Section as Section
from shipmill.policy.direction import Serves as Serves
from shipmill.policy.direction import Text as Text
from shipmill.policy.direction import Unit as Unit
from shipmill.policy.direction import end_day as end_day
from shipmill.policy.direction import read_goal as read_goal
from shipmill.store.checkout import working_tree

_MOVED_DIR = "product"  # moved sections live in docs/product/, linked relative to docs/


@dataclass(frozen=True, slots=True)
class GitRef:
    """A git ref of the checkout, as given, and the commit it resolved to (spec 034)"""

    name: str
    commit: str

    @classmethod
    def resolve(cls, root: Path, name: str) -> GitRef:
        """The ref's commit; refused (exit 2) when git can't resolve it to one, which is never
        read as a direction absent at it"""
        if not name or name.startswith("-") or name != name.strip():
            raise ReleaseError(f"a git ref names a commit, such as origin/main; got {name!r}")
        git = Git(root)
        if not git.ok("rev-parse", "--git-dir"):
            raise ReleaseError(
                f"{root} is not a git checkout, so it holds no ref {name}; run it in a checkout of the repo, "
                "or pass --repo PATH"
            )
        if not git.ok("rev-parse", "--verify", "-q", f"{name}^{{commit}}"):
            raise ReleaseError(
                f"git can't resolve {name} to a commit in {root}; fetch it, or name a branch, tag, or commit it holds"
            )
        return cls(name, git.sha(name))

    def __str__(self) -> str:
        return self.name


def check(root: Path, at: GitRef | None = None, home: Callable[[], Inherited] | None = None) -> tuple[Problem, ...]:
    """Every rule docs/product.md and the files its sections moved to break; none when well
    formed. A missing docs/product.md is a problem too. Read from the working tree, or from
    the commit `at` names. A serves line is a problem in a repo whose config sets no
    `[product] home` (spec 071); the config is read only when a goal carries one. With home,
    the product's direction, a well-formed serves line naming a goal its Goals don't list is a
    problem too; home is called only when a goal carries one (S-071-3, S-071-4)"""
    reading = grammar.read(_texts(root, at), None if at is None else str(at))
    problems = (*reading.problems, *_misplaced(root, reading))
    if home is None or problems or not reading.served:
        return problems
    return _unlisted(reading, home())


def _misplaced(root: Path, reading: DirectionReading) -> tuple[Problem, ...]:
    """S-071-2: a serves line only in a component; the config is read only when one is there"""
    return grammar.misplaced(reading, lambda: ProductConfig.load(root))


def _unlisted(reading: DirectionReading, inherited: Inherited) -> tuple[Problem, ...]:
    """S-071-3: each id a serves line names that is no goal of the product's home direction"""
    goals = {item.id for item in inherited.direction.goals}
    return tuple(
        Problem(
            served.path,
            served.line,
            f"{goal} is not a goal of the product's direction, {inherited.home}:{DIRECTION} on its "
            f"default branch; name a goal its Goals list, or remove {goal}",
        )
        for served in reading.served
        for goal in served.serves.goals
        if goal not in goals
    )


def read(root: Path, at: GitRef | None = None) -> Direction:
    """The direction, moved sections resolved; refused (exit 2) when it isn't well formed"""
    reading = grammar.read(_texts(root, at), None if at is None else str(at))
    problems = (*reading.problems, *_misplaced(root, reading))
    if problems or reading.direction is None:
        listed = "\n".join(f"  {p}" for p in problems)
        raise ReleaseError(
            f"{DIRECTION} is not well formed; fix it, then run `{cli_command()} product check`:\n{listed}"
        )
    return reading.direction


_SYMLINK = "120000"  # the git mode of a symbolic link, whose blob is the link's target
_MAX_LINKS = 40  # symlinks followed for one path before it reads as missing, as the kernel's ELOOP


@dataclass(frozen=True, slots=True)
class _Entry:
    mode: str
    kind: str  # blob, tree, or commit (a submodule)
    object: str


@dataclass(slots=True)
class _RefTree:
    """The tree of the commit a ref names (spec 034): the files as committed there, symlinks
    followed inside that tree by the same containment rules as the working tree's"""

    git: Git
    ref: GitRef
    _entries: dict[PurePosixPath, _Entry | None] = field(default_factory=dict)

    def text(self, relative: str) -> str | None:
        """The file's text as `direction.Text` gives it; a link out of its folder is never read"""
        path = self._resolve(PurePosixPath(relative))
        if path is None:
            return None
        if not _outside(path):
            entry = self._entry(path)
            if entry is None or entry.kind != "blob":
                return None
            folder = self._resolve(PurePosixPath(relative).parent)
            if folder is not None and not _outside(folder) and path.is_relative_to(folder):
                try:
                    return self.git.run_bytes("cat-file", "blob", entry.object).decode("utf-8")
                except UnicodeDecodeError as exc:
                    raise ReleaseError(f"{self.ref}:{relative} is not UTF-8 text: {exc}") from None
        raise OutsideRepo(f"{self.ref}:{relative} is a link out of its folder")

    def _entry(self, path: PurePosixPath) -> _Entry | None:
        """The commit tree's entry at path, None when there is none; path holds no symlink"""
        if path not in self._entries:
            out = self.git.run_bytes("ls-tree", "-z", "--full-tree", self.ref.commit, "--", path.as_posix())
            found = None
            for record in out.decode("utf-8", errors="replace").split("\0"):
                meta, _, name = record.partition("\t")
                if name == path.as_posix():
                    mode, kind, obj = meta.split(" ")
                    found = _Entry(mode, kind, obj)
            self._entries[path] = found
        return self._entries[path]

    def _resolve(self, relative: PurePosixPath) -> PurePosixPath | None:
        """The path with each symlink in it followed within the commit's tree; None when a part
        is missing or the links loop. A link out of the repo gives a path outside it"""
        done = PurePosixPath()
        parts = list(relative.parts)
        links = 0
        while parts:
            current = done / parts.pop(0)
            entry = self._entry(current)
            if entry is None:
                return None
            if entry.mode != _SYMLINK:
                done = current
                continue
            links += 1
            if links > _MAX_LINKS:
                return None
            target = self.git.run_bytes("cat-file", "blob", entry.object).decode("utf-8", errors="replace")
            if target.startswith("/"):
                return PurePosixPath(target)
            joined = PurePosixPath(posixpath.normpath(posixpath.join(done.as_posix(), target)))
            if _outside(joined):
                return joined
            parts = [p for p in joined.parts if p != "."] + parts
            done = PurePosixPath()
        return done


def _outside(path: PurePosixPath) -> bool:
    """Whether a path resolved at a ref leaves the repo"""
    return path.is_absolute() or path.parts[:1] == ("..",)


def _texts(root: Path, at: GitRef | None) -> Text:
    return working_tree(root) if at is None else _RefTree(Git(root), at).text


Fetch = Callable[[str], str | None]  # a file's text on the home's default branch, None when it has none


@dataclass(frozen=True, slots=True)
class Inherited:
    """The product's direction as a component reads it (spec 071): the home repo, owner/name,
    and its direction, of which a component shows the goals and the non-goals"""

    home: str
    direction: Direction


def home_refusal(home: str, why: str, fix: str) -> ReleaseError:
    """S-071-7: the product's direction can't be read; the refusal names the home, why, and the
    fix, and says how to go on without the home"""
    return ReleaseError(
        f"{home}'s product direction can't be read, so nothing of this component's is given either: {why}; "
        f"fix: {fix}, or pass --local to read only this checkout's {DIRECTION} (spec 071)"
    )


def read_home(home: str, fetch: Fetch) -> Inherited:
    """The product's direction, docs/product.md on the home's default branch and the files under
    docs/product/ its moved sections link, parsed by the same grammar (spec 071). A home without
    docs/product.md, or whose direction breaks the grammar, exits 2 naming the home and the fix
    (S-071-7); the home serves no product above it, so a serves line there breaks it too"""
    texts = functools.cache(fetch)  # each file is read once
    if texts(DIRECTION.as_posix()) is None:
        raise home_refusal(
            home,
            f"GitHub has no {DIRECTION} on {home}'s default branch",
            f"ask the maintainer to write {home}'s {DIRECTION} (spec 024)",
        )
    reading = grammar.read(texts)
    above = "a serves line names a component's product goals; the product's home serves none"
    problems = (*reading.problems, *(Problem(s.path, s.line, above) for s in reading.served))
    if problems or reading.direction is None:
        listed = "".join(f"\n  {home}:{p}" for p in problems)
        refused = home_refusal(
            home,
            f"its {DIRECTION} on its default branch breaks the grammar of spec 024",
            f"ask the maintainer to fix it (`{cli_command()} product check` in {home}'s checkout names each line)",
        )
        raise ReleaseError(f"{refused}:{listed}")
    return Inherited(home, reading.direction)


def read_direction(repo: str, fetch: Fetch) -> Direction | None:
    """S-161 section 8: repo's own direction, docs/product.md on its default branch and the
    files under docs/product/ its moved sections link, as GitHub gives them through fetch and
    parsed by the grammar `product show` reads (spec 024), for the goals the item cache keeps.
    None when the default branch has no docs/product.md; refused naming each line when it breaks
    the grammar. A serves line stays as read: whether this repo may carry one is `product
    check`'s question in its checkout, not this read's"""
    texts = functools.cache(fetch)
    if texts(DIRECTION.as_posix()) is None:
        return None
    reading = grammar.read(texts)
    if reading.direction is None:
        listed = "".join(f"\n  {repo}:{p}" for p in reading.problems)
        raise ReleaseError(
            f"{repo}'s {DIRECTION} on its default branch breaks the grammar of spec 024; "
            f"`{cli_command()} product check` in its checkout names each line:{listed}"
        )
    return reading.direction


def read_checkout(root: Path, name: str = "origin/HEAD") -> Direction:
    """#3096: the checkout's own direction as committed at name, its default branch by default,
    read in-process by read_direction from the commit git resolves name to in root, never from
    the current folder's. Refused naming the read when name resolves to no commit, the commit has
    no docs/product.md, or it breaks the grammar"""
    try:
        at = GitRef.resolve(root, name)
    except ReleaseError as exc:
        raise ReleaseError(f"the direction of {root} can't be read: {exc}") from exc
    git = Git(root)
    found = read_direction(str(root), lambda path: git.show(at.commit, path))
    if found is None:
        raise ReleaseError(f"{root} has no {DIRECTION} at {name} ({at.commit[:12]}), so its direction can't be read")
    return found


# The edit commands (spec 024): an agent changes an item only through them, so an id is never
# reused and a line never breaks the grammar. Each refuses a direction `check` refuses, writes
# only the item's line, in the file a moved section moved to, and leaves every other line as it was


@dataclass(frozen=True, slots=True)
class Edited:
    """The line an edit wrote, or removed, and where: the file relative to the repo, and its line"""

    path: PurePosixPath
    line: int
    text: str


_SECTION_OF = {section.prefix: section for section in Section if section.prefix is not None}


def add(root: Path, section: Section, text: LineText) -> Edited:
    """Append `- <id>: <text>` to the section with the next id"""
    prefix = section.prefix
    if prefix is None:
        raise ReleaseError(f"`## {section.value}` is prose, not items; edit it in {DIRECTION} by hand")
    direction, bodies = _editable(root)
    body = bodies[section]
    line = f"- {DirectionItem(_next(root, prefix, direction), str(text))}"
    document = Document.read(root / body.path)
    filled = body.filled()
    if filled:
        index = document.insert(filled[-1][0], [line])  # right after the last item
    else:
        index = document.insert(document.section_start(body.heading - 1), [line], pad=True)
    _write_checked(root, body.path, document)  # S-105-8: a malformed goal's text is refused
    return Edited(body.path, index + 1, line)


def edit(root: Path, id: ItemId, text: LineText) -> Edited:
    """Rewrite one item's text; its id stays"""
    _, bodies = _editable(root)
    return _rewrite(root, bodies, id, str(text))


def goal(root: Path, id: ItemId, checked: LineText, by: Horizon) -> Edited:
    """Rewrite a goal into the goal form, `<outcome>. Check: <check>. By: <horizon>` (S-105-6),
    keeping its outcome: the text before its `. Check: `, or the whole text of a goal of no kind.
    Refused for a measure, rewritten only with `product edit`, and for a goal with a measure
    line, which a goal of kind goal never carries"""
    item, bodies = _goal_item(root, id)
    match item.form:
        case MeasureForm():
            raise ReleaseError(
                f"{id} is a measure, {GoalKind.MEASURE.form}; turn it into a goal by rewriting its whole text with "
                f'`{cli_command()} product edit {id} "<outcome>. Check: <check>. By: <horizon>"`; nothing was written'
            )
        case GoalForm(end=GoalEnd() as ended):
            raise ReleaseError(
                f"{id} is {ended.state} on {ended.on.isoformat()}, the maintainer's record (spec 106); an ended goal "
                f"is rewritten only with `{cli_command()} product edit`; nothing was written"
            )
        case GoalForm(outcome=outcome):
            pass
        case None:
            outcome = item.text
    if item.measure is not None:
        raise ReleaseError(
            f"{id} carries a measure line, `{item.measure.text}`, and a goal ends on its check, so it carries none; "
            f"remove the line with `{cli_command()} product measure {id} --clear`, or keep it and write {id} as a "
            f"measure with `{cli_command()} product held {id} --threshold <threshold> --source <source>`; "
            "nothing was written"
        )
    return _rewrite(root, bodies, id, str(GoalForm(outcome, str(checked), by)))


def held(root: Path, id: ItemId, threshold: LineText, source: LineText) -> Edited:
    """Rewrite a goal into the measure form, `Held: <statement>. Threshold: <threshold>. Source:
    <source>` (S-105-7), keeping its statement: the text between `Held: ` and its `. Threshold: `,
    or the whole text of a goal of no kind, and its measure line. Refused for a goal of kind
    goal, rewritten only with `product edit`"""
    item, bodies = _goal_item(root, id)
    match item.form:
        case GoalForm():
            raise ReleaseError(
                f"{id} is a goal, {GoalKind.GOAL.form}; turn it into a measure by rewriting its whole text with "
                f'`{cli_command()} product edit {id} "Held: <statement>. Threshold: <threshold>. Source: <source>"`; '
                "nothing was written"
            )
        case MeasureForm(held=statement):
            pass
        case None:
            statement = item.text
    return _rewrite(root, bodies, id, str(MeasureForm(statement, str(threshold), str(source))))


def _goal_item(root: Path, id: ItemId) -> tuple[DirectionItem, Mapping[Section, Body]]:
    """The goal `id` of a direction `check` passes, and each section's lines; refused for an id
    that is not a goal's or that the direction doesn't hold"""
    if id.prefix is not Prefix.GOAL:
        raise ReleaseError(f"only a goal is written in a goal's or a measure's form; {id} is not a G-n id")
    direction, bodies = _editable(root)
    _located(bodies, id)  # an unknown id is refused naming `product ids`
    return next(item for item in direction.goals if item.id == id), bodies


def _rewrite(root: Path, bodies: Mapping[Section, Body], id: ItemId, text: str) -> Edited:
    """Rewrite one item's line, in the file its section lives in; the lines under it stay"""
    body, number = _located(bodies, id)
    line = f"- {DirectionItem(id, text)}"
    document = Document.read(root / body.path)
    document.replace(number - 1, line)
    _write_checked(root, body.path, document)
    return Edited(body.path, number, line)


def _write_checked(root: Path, path: PurePosixPath, document: Document) -> None:
    """Write the edited file only when the direction it leaves passes `check`; else refuse
    (exit 2) with the lines `check` would give, writing nothing (S-105-8)"""
    texts, pending = working_tree(root), document.text()
    reading = grammar.read(lambda relative: pending if relative == path.as_posix() else texts(relative))
    problems = (*reading.problems, *_misplaced(root, reading))
    if problems:
        listed = "\n".join(f"  {p}" for p in problems)
        raise ReleaseError(
            f"the edit would leave {DIRECTION} failing `{cli_command()} product check`, so nothing was written:\n"
            f"{listed}"
        )
    document.write()


def retire(root: Path, id: ItemId) -> Edited:
    """Remove one item; its id is never handed out again. The last item of a section that needs
    one is refused"""
    direction, bodies = _editable(root)
    section = _SECTION_OF[id.prefix]
    body, number = _located(bodies, id)
    if section.required and len(direction.items(section)) == 1:
        raise ReleaseError(
            f"{id} is the only item of `## {section.value}`, which needs at least one; add the item that"
            f" replaces it with `{cli_command()} product add {section.option}`, then retire {id}"
        )
    document = Document.read(root / body.path)
    removed = document.content(number - 1)
    item = next(item for item in direction.items(section) if item.id == id)
    # its measure line (spec 027) and its serves line (spec 071), right under its item line
    for _ in range((item.measure is not None) + (item.serves is not None)):
        document.delete(number)
    document.delete(number - 1)
    document.write()
    return Edited(body.path, number, removed)


def measure(root: Path, id: ItemId, written: Measure | None) -> Edited | None:
    """Write a goal's measure line right under its item line, replacing the one it has, or
    remove it when `written` is None (spec 027). None when there was nothing to remove. Refused,
    writing nothing, when the direction it would leave fails `check`, as a measure line under a
    goal of kind goal does (S-105-8)"""
    if id.prefix is not Prefix.GOAL:
        raise ReleaseError(f"only a goal carries a measure; {id} is not a G-n id")
    direction, bodies = _editable(root)
    body, number = _located(bodies, id)
    had = next(item.measure for item in direction.goals if item.id == id) is not None
    document = Document.read(root / body.path)
    if written is None:
        if not had:
            return None
        removed = document.content(number)
        document.delete(number)
        _write_checked(root, body.path, document)
        return Edited(body.path, number + 1, removed)
    line = str(written)
    if had:
        document.replace(number, line)  # the measure line, right under the item line
    else:
        document.insert(number, [line])
    _write_checked(root, body.path, document)
    return Edited(body.path, number + 1, line)


def serves(root: Path, id: ItemId, written: Serves | None) -> Edited | None:
    """Write a goal's serves line right under its measure line, or its item line without one,
    replacing the one it has, or remove it when `written` is None (spec 071). Only a component
    writes one. None when there was nothing to remove"""
    if id.prefix is not Prefix.GOAL:
        raise ReleaseError(f"only a goal serves a product goal; {id} is not a G-n id")
    direction, bodies = _editable(root)
    body, number = _located(bodies, id)
    goal = next(item for item in direction.goals if item.id == id)
    index = number + (goal.measure is not None)  # from 0: the line right under the measure or item line
    document = Document.read(root / body.path)
    if written is None:
        if goal.serves is None:
            return None
        removed = document.content(index)
        document.delete(index)
        document.write()
        return Edited(body.path, index + 1, removed)
    reason = grammar.unserved(ProductConfig.load(root))
    if reason is not None:
        raise ReleaseError(f"{reason}; nothing was written")
    line = str(written)
    if goal.serves is not None:
        document.replace(index, line)
    else:
        document.insert(index, [line])
    document.write()
    return Edited(body.path, index + 1, line)


def end(root: Path, id: ItemId, ended: GoalEnd) -> Edited:
    """S-106-2: end a goal of kind goal, met or dropped, by appending its sentence to its text;
    refused for a measure, a goal of kind none, and a goal that already ended. The id stays"""
    if id.prefix is not Prefix.GOAL:
        raise ReleaseError(f"only a goal ends met or dropped; {id} is not a G-n id")
    direction, bodies = _editable(root)
    goal = next((item for item in direction.goals if item.id == id), None)
    if goal is None:
        raise ReleaseError(f"no {id} in {DIRECTION}; `{cli_command()} product ids` lists its ids")
    form = goal.form
    if not isinstance(form, GoalForm):
        kind = "a standing measure" if isinstance(form, MeasureForm) else "a goal of kind none"
        raise ReleaseError(f"{id} is {kind}; only a goal of kind goal, {GoalKind.GOAL.form}, ends met or dropped")
    if form.end is not None:
        raise ReleaseError(f"{id} is already {form.end.state} on {form.end.on.isoformat()}; nothing was written")
    return _rewrite(root, bodies, id, str(replace(form, end=ended)))


def _editable(root: Path) -> tuple[Direction, Mapping[Section, Body]]:
    """The direction and each section's lines; refused (exit 2) when `check` refuses it, so
    nothing is written over a broken file"""
    reading = grammar.read(working_tree(root))
    problems = (*reading.problems, *_misplaced(root, reading))
    if problems or reading.direction is None:
        listed = "\n".join(f"  {p}" for p in problems)
        raise ReleaseError(
            f"{DIRECTION} doesn't pass `{cli_command()} product check`, so nothing was written; fix it first:\n{listed}"
        )
    return reading.direction, reading.bodies


def _next(root: Path, prefix: Prefix, direction: Direction) -> ItemId:
    """One above the highest id of the prefix that docs/product.md, or a file under
    docs/product/, ever held on the current branch or holds now"""
    paths = (DIRECTION, DIRECTION.parent / _MOVED_DIR)
    held = history_numbers(root, paths, prefix.value)
    held |= {item.id.number for item in direction.all_items() if item.id.prefix is prefix}
    return ItemId(prefix, max(held, default=0) + 1)


def _located(bodies: Mapping[Section, Body], id: ItemId) -> tuple[Body, int]:
    """The body holding the item and the item's line number in its file"""
    body = bodies[_SECTION_OF[id.prefix]]
    number = body.line_of(id)
    if number is None:
        raise ReleaseError(f"no {id} in {DIRECTION}; `{cli_command()} product ids` lists its ids")
    return body, number
