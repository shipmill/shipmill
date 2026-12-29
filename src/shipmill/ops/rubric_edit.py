"""The edits of a REVIEW.md, the review rubric (spec 024): an agent changes a structured line only
through them, so an id is never reused, a glob keeps its backticks, and Nits keeps one `cap:` line.
Each refuses a file `review check` refuses, writes a section the file lacks in its fixed place
(Important, then Nits, then Protected areas), and leaves every other line as it was"""

from dataclasses import dataclass
from pathlib import PurePosixPath

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.reserved import Series
from shipmill.domain.grammar import LARGEST, PROTECTED_AREA
from shipmill.domain.items.plan_section import Section, sections
from shipmill.ops.direction_edit import listed
from shipmill.ops.ids import Numbers
from shipmill.ops.line_edit import Act, Document, Files, LineAdded, LineEdited, LineText
from shipmill.policy import rubric
from shipmill.policy.rubric import CAP, IMPORTANT, NITS, PROTECTED, RULE, STRUCTURED, Glob, Rubric, RuleId


@dataclass(frozen=True, slots=True)
class RubricEdit:
    """The edits one command makes in one REVIEW.md of a checkout, `file` relative to its top"""

    command: str
    files: Files
    file: str

    def add_rule(self, text: LineText, numbers: Numbers) -> LineAdded:
        """Append `- I-n: <text>` to Important, n above any id the file ever held"""
        document, found = self._editable()
        held = self.files.numbers((PurePosixPath(self.file),), "I") | {rule.id.number for rule in found.important}
        self.files.ready(self.file)
        taken = numbers.take(Series.RULE, held)
        edited = self._append(document, IMPORTANT, f"- {RuleId(taken.id.number)}: {text}")
        return LineAdded.of(edited, taken.reserved)

    def protect(self, glob: Glob, why: LineText) -> LineEdited:
        """Append ``- `<glob>`: <why>`` to Protected areas; a glob already listed is refused"""
        document, found = self._editable()
        if any(area.glob == str(glob) for area in found.protected):
            raise ShipmillError(f"`{glob}` is already in {self.file}'s {PROTECTED}; nothing was written")
        return self._append(document, PROTECTED, f"- `{glob}`: {why}")

    def set_cap(self, cap: int) -> LineEdited:
        """Rewrite Nits' `cap:` line, or write one at the top of Nits"""
        line = f"cap: {cap}"
        if not 0 <= cap <= LARGEST:
            raise ShipmillError(f"the Nits cap is a whole number from 0; got {cap}")
        document, _ = self._editable()
        section = _section(document, NITS)
        if section is None:
            return self._create(document, NITS, line)
        for number, text in section.lines:
            if CAP.fullmatch(text) is not None:
                document.replace(number - 1, line)
                return self._write(document, Act.WRITTEN, number, line)
        index = document.insert(document.section_start(section.line - 1), [line], pad=True)
        return self._write(document, Act.WRITTEN, index + 1, line)

    def retire(self, target: str) -> LineEdited:
        """Remove an Important rule by its id (I-n) or a Protected areas item by its glob; a rule's
        id is never handed out again"""
        if self.files.text(self.file) is None:
            raise ShipmillError(f"no {self.file} in the repository; nothing to retire")
        document, _ = self._editable()
        if RuleId.names(target):
            name, pattern, key = IMPORTANT, RULE, target
        else:
            name, pattern, key = PROTECTED, PROTECTED_AREA, str(Glob(target))
        section = _section(document, name)
        for number, line in () if section is None else section.lines:
            item = pattern.fullmatch(line)
            if item is not None and item[1] == key:
                document.delete(number - 1)
                return self._write(document, Act.REMOVED, number, line)
        raise ShipmillError(f"no {target} in {self.file}'s {name}; nothing was written")

    def _editable(self) -> tuple[Document, Rubric]:
        """The file's lines and rubric, empty for a file that doesn't exist yet; refused when `review
        check` refuses it, so nothing is written over a broken file"""
        text = self.files.text(self.file) or ""
        found, problems = rubric.parse(text, self.file)
        if problems:
            raise ShipmillError(
                f"{self.file} doesn't pass `{cli_command()} review check`, so nothing was written; fix it first:\n"
                f"{listed(problems)}"
            )
        return Document(text), found

    def _append(self, document: Document, name: str, line: str) -> LineEdited:
        """The line after the section's last one, or the section, written in its place"""
        section = _section(document, name)
        if section is None:
            return self._create(document, name, line)
        filled = [number for number, text in section.lines if text.strip()]
        if filled:
            index = document.insert(filled[-1], [line])
        else:
            index = document.insert(document.section_start(section.line - 1), [line], pad=True)
        return self._write(document, Act.WRITTEN, index + 1, line)

    def _create(self, document: Document, name: str, line: str) -> LineEdited:
        """Write `## <name>` holding the line in its fixed place: before the first structured section
        that comes after it, else after the last that comes before it, else at the end"""
        found = sections(document.text())
        rank = STRUCTURED.index(name)
        ranks = [STRUCTURED.index(s.title) if s.title in STRUCTURED else None for s in found]
        later = next((s.line - 1 for s, at in zip(found, ranks, strict=True) if at is not None and at > rank), None)
        earlier = [i for i, at in enumerate(ranks) if at is not None and at < rank]
        if later is not None:
            index = later
        elif earlier and earlier[-1] + 1 < len(found):
            index = found[earlier[-1] + 1].line - 1  # the heading of the section after it
        else:
            index = len(document.lines)
        first = document.insert(index, [f"## {name}", "", line], pad=True)
        return self._write(document, Act.WRITTEN, first + 3, line)

    def _write(self, document: Document, act: Act, line: int, text: str) -> LineEdited:
        self.files.write(self.file, document.text())
        return LineEdited(self.command, act, self.file, line, text)


def _section(document: Document, name: str) -> Section | None:
    return next((s for s in sections(document.text()) if s.title == name), None)
