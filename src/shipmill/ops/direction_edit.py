"""The edits of the product's direction, docs/product.md (spec 024): an agent changes an item only
through them, so an id is never reused and a line never breaks the grammar. Each refuses a direction
`product check` refuses, or one it would leave so, writes only the item's line, in the file a moved
section moved to, and leaves every other line as it was"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.reserved import Series
from shipmill.domain.items.goal import GoalEnd, GoalKind, Horizon
from shipmill.ops.ids import Numbers
from shipmill.ops.line_edit import Act, Document, Files, LineAdded, LineEdited, LineText
from shipmill.policy import direction
from shipmill.policy.agents import ProductConfig
from shipmill.policy.direction import (
    DIRECTION,
    Body,
    Direction,
    DirectionItem,
    DirectionReading,
    GoalForm,
    ItemId,
    Measure,
    MeasureForm,
    Prefix,
    Problem,
    Section,
    Serves,
)

_MOVED = DIRECTION.with_suffix("")  # docs/product/, the files of the moved sections
_SECTION_OF = {section.prefix: section for section in Section if section.prefix is not None}


@dataclass(frozen=True, slots=True)
class DirectionEdit:
    """The edits one command makes in a checkout's direction. product is the config's [product]
    section, read only when a goal carries a serves line or is given one"""

    command: str
    files: Files
    product: Callable[[], ProductConfig | None]

    def add(self, section: Section, text: LineText, numbers: Numbers) -> LineAdded:
        """Append `- <id>: <text>` to the section with the next id, above the highest its prefix ever had
        in docs/product.md or under docs/product/ on the current branch, or has now. The number is taken
        once a trial of the edit passes, so a refused one uses none up"""
        prefix = section.prefix
        if prefix is None:
            raise ShipmillError(f"`## {section.value}` is prose, not items; edit it in {DIRECTION} by hand")
        found, bodies = self._editable()
        body = bodies[section]
        held = self.files.numbers((DIRECTION, _MOVED), prefix.value)
        held |= {item.id.number for item in found.all_items() if item.id.prefix is prefix}

        def placed(number: int) -> tuple[Document, int, str]:
            line = f"- {DirectionItem(ItemId(prefix, number), str(text))}"
            document = self._document(body)
            filled = body.filled()
            if filled:
                return document, document.insert(filled[-1][0], [line]), line  # right after the last item
            return document, document.insert(document.section_start(body.heading - 1), [line], pad=True), line

        self._vetted(body, placed(max(held, default=0) + 1)[0])
        self.files.ready(body.path.as_posix())
        taken = numbers.take(Series(prefix.value), held)
        document, index, line = placed(taken.id.number)
        return LineAdded.of(self._write(body, document, Act.WRITTEN, index + 1, line), taken.reserved)

    def edit(self, id: ItemId, text: LineText) -> LineEdited:
        """Rewrite one item's text; its id stays"""
        return self._rewrite(self._editable()[1], id, str(text))

    def goal(self, id: ItemId, checked: LineText, by: Horizon) -> LineEdited:
        """Rewrite a goal into the goal form, `<outcome>. Check: <check>. By: <horizon>` (S-105-6),
        keeping its outcome: the text before its `. Check: `, or the whole text of a goal of no kind.
        Refused for a measure, rewritten only with `product edit`, and for a goal with a measure
        line, which a goal of kind goal never carries"""
        item, bodies = self._goal(id, "only a goal is written in a goal's or a measure's form")
        match item.form:
            case MeasureForm():
                raise ShipmillError(
                    f"{id} is a measure, {GoalKind.MEASURE.form}; turn it into a goal by rewriting its whole text with "
                    f'`{cli_command()} product edit {id} "<outcome>. Check: <check>. By: <horizon>"`; '
                    "nothing was written"
                )
            case GoalForm(end=GoalEnd() as ended):
                raise ShipmillError(
                    f"{id} is {ended.state} on {ended.on.isoformat()}, the maintainer's record (spec 106); an ended "
                    f"goal is rewritten only with `{cli_command()} product edit`; nothing was written"
                )
            case GoalForm(outcome=outcome):
                pass
            case None:
                outcome = item.text
        if item.measure is not None:
            raise ShipmillError(
                f"{id} carries a measure line, `{item.measure.text}`, and a goal ends on its check, so it carries none;"
                f" remove the line with `{cli_command()} product measure {id} --clear`, or keep it and write {id} as a "
                f"measure with `{cli_command()} product held {id} --threshold <threshold> --source <source>`; "
                "nothing was written"
            )
        return self._rewrite(bodies, id, str(GoalForm(outcome, str(checked), by)))

    def held(self, id: ItemId, threshold: LineText, source: LineText) -> LineEdited:
        """Rewrite a goal into the measure form, `Held: <statement>. Threshold: <threshold>. Source:
        <source>` (S-105-7), keeping its statement: the text between `Held: ` and its `. Threshold: `,
        or the whole text of a goal of no kind, and its measure line. Refused for a goal of kind
        goal, rewritten only with `product edit`"""
        item, bodies = self._goal(id, "only a goal is written in a goal's or a measure's form")
        match item.form:
            case GoalForm():
                raise ShipmillError(
                    f"{id} is a goal, {GoalKind.GOAL.form}; turn it into a measure by rewriting its whole text with "
                    f'`{cli_command()} product edit {id} "Held: <statement>. Threshold: <threshold>. Source: '
                    '<source>"`; nothing was written'
                )
            case MeasureForm(held=statement):
                pass
            case None:
                statement = item.text
        return self._rewrite(bodies, id, str(MeasureForm(statement, str(threshold), str(source))))

    def end(self, id: ItemId, ended: GoalEnd) -> LineEdited:
        """S-106-2: end a goal of kind goal, met or dropped, by appending its sentence to its text;
        refused for a measure, a goal of kind none, and a goal that already ended. The id stays"""
        item, bodies = self._goal(id, "only a goal ends met or dropped")
        form = item.form
        if not isinstance(form, GoalForm):
            kind = "a standing measure" if isinstance(form, MeasureForm) else "a goal of kind none"
            raise ShipmillError(f"{id} is {kind}; only a goal of kind goal, {GoalKind.GOAL.form}, ends met or dropped")
        if form.end is not None:
            raise ShipmillError(f"{id} is already {form.end.state} on {form.end.on.isoformat()}; nothing was written")
        return self._rewrite(bodies, id, str(replace(form, end=ended)))

    def retire(self, id: ItemId) -> LineEdited:
        """Remove one item with its measure and serves lines; its id is never handed out again. The
        last item of a section that needs one is refused"""
        found, bodies = self._editable()
        section = _SECTION_OF[id.prefix]
        body, number = _located(bodies, id)
        if section.required and len(found.items(section)) == 1:
            raise ShipmillError(
                f"{id} is the only item of `## {section.value}`, which needs at least one; add the item that"
                f" replaces it with `{cli_command()} product add {section.option}`, then retire {id}"
            )
        document = self._document(body)
        removed = document.content(number - 1)
        item = next(item for item in found.items(section) if item.id == id)
        for _ in range(1 + (item.measure is not None) + (item.serves is not None)):
            document.delete(number - 1)
        return self._write(body, document, Act.REMOVED, number, removed)

    def measure(self, id: ItemId, written: Measure | None) -> LineEdited:
        """Write a goal's measure line right under its item line, replacing the one it has, or
        remove it when `written` is None (spec 027)"""
        item, bodies = self._goal(id, "only a goal carries a measure")
        body, number = _located(bodies, id)
        return self._under(id, body, number, "measure", item.measure is not None, written)

    def serves(self, id: ItemId, written: Serves | None) -> LineEdited:
        """Write a goal's serves line right under its measure line, or its item line without one,
        replacing the one it has, or remove it when `written` is None (spec 071). Only a component
        writes one"""
        item, bodies = self._goal(id, "only a goal serves a product goal")
        body, number = _located(bodies, id)
        reason = None if written is None else direction.unserved(self.product())
        if reason is not None:
            raise ShipmillError(f"{reason}; nothing was written")
        return self._under(id, body, number + (item.measure is not None), "serves", item.serves is not None, written)

    def _under(
        self, id: ItemId, body: Body, index: int, kind: str, had: bool, written: Measure | Serves | None
    ) -> LineEdited:
        """A goal's line of the kind, line `index` (from 0) of its file, written, replaced or removed"""
        document = self._document(body)
        if written is None:
            if not had:
                return LineEdited(self.command, Act.NOTHING, None, None, f"{id} has no {kind} line; nothing written")
            removed = document.content(index)
            document.delete(index)
            return self._write(body, document, Act.REMOVED, index + 1, removed)
        line = str(written)
        if had:
            document.replace(index, line)
        else:
            document.insert(index, [line])
        return self._write(body, document, Act.WRITTEN, index + 1, line)

    def _editable(self) -> tuple[Direction, Mapping[Section, Body]]:
        """The direction and each section's lines; refused when `product check` refuses it, so
        nothing is written over a broken file"""
        reading = direction.read_own(self.files.text, self.product)
        return _well_formed(
            reading, f"{DIRECTION} doesn't pass `{cli_command()} product check`, so nothing was written; fix it first"
        ), reading.bodies

    def _goal(self, id: ItemId, rule: str) -> tuple[DirectionItem, Mapping[Section, Body]]:
        """The goal `id` and each section's lines; refused by the rule for an id that is not a goal's,
        and for one the direction doesn't hold"""
        if id.prefix is not Prefix.GOAL:
            raise ShipmillError(f"{rule}; {id} is not a G-n id")
        found, bodies = self._editable()
        _located(bodies, id)  # an unknown id is refused naming `product ids`
        return next(item for item in found.goals if item.id == id), bodies

    def _rewrite(self, bodies: Mapping[Section, Body], id: ItemId, text: str) -> LineEdited:
        """Rewrite one item's line, in the file its section lives in; the lines under it stay"""
        body, number = _located(bodies, id)
        line = f"- {DirectionItem(id, text)}"
        document = self._document(body)
        document.replace(number - 1, line)
        return self._write(body, document, Act.WRITTEN, number, line)

    def _document(self, body: Body) -> Document:
        return Document(self.files.text(body.path.as_posix()) or "")

    def _write(self, body: Body, document: Document, act: Act, line: int, text: str) -> LineEdited:
        """Write the edited file, once `_vetted`"""
        self._vetted(body, document)
        path = body.path.as_posix()
        self.files.write(path, document.text())
        return LineEdited(self.command, act, path, line, text)

    def _vetted(self, body: Body, document: Document) -> None:
        """Refuse an edited file that leaves a direction failing `product check`, with the lines `check` would
        give (S-105-8)"""
        path, pending = body.path.as_posix(), document.text()
        after = direction.read_own(lambda name: pending if name == path else self.files.text(name), self.product)
        _well_formed(
            after, f"the edit would leave {DIRECTION} failing `{cli_command()} product check`, so nothing was written"
        )


def _well_formed(reading: DirectionReading, why: str) -> Direction:
    if reading.direction is None:
        raise ShipmillError(f"{why}:\n{listed(reading.problems)}")
    return reading.direction


def listed(problems: tuple[Problem, ...]) -> str:
    """Each problem on a line of its own, as a refusal quotes them"""
    return "\n".join(f"  {problem}" for problem in problems)


def _located(bodies: Mapping[Section, Body], id: ItemId) -> tuple[Body, int]:
    """The body holding the item and the item's line number in its file"""
    body = bodies[_SECTION_OF[id.prefix]]
    number = body.line_of(id)
    if number is None:
        raise ShipmillError(f"no {id} in {DIRECTION}; `{cli_command()} product ids` lists its ids")
    return body, number
