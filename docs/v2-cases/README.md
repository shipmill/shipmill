# v2's case lists

One file per command moved to `src/shipmill/commands/` (spec 169 section 7), named as its module:
`state_triage.md` for `state triage`. It is written before the move, v2's tests are written from it,
and the old tests go with the old code. `tests/test_v2_cases.py` checks each file; the folder goes in
phase 4.6 of `docs/v2-architecture.md`.

A file with a hyphen in its name, such as `text-readers.md`, is no command's: it lists the texts a
shared reader reads differently from the old ones, in tables whose last column names the test.

A command's file holds two tables, each row a name and what holds it now. `Held by` is one or more v2 tests as
`tests/<file>.py::<test>` in backticks, or `struck: <reason>`; in the second table it may be a line of
code instead, as `src/<file>.py` in backticks with a word on it. A section with no row says why, as
`None: <reason>`.

```markdown
# `state triage`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_triage.py::test_a_held_issue` | `tests/test_state_triage.py::test_a_held_issue` |
| `tests/test_triage.py::test_prose_wait` | struck: a v2 read takes waits from `ItemSource` alone (D-149) |

## Lost fixes

| Fix | Held by |
|---|---|
| #1234, a closed blocker read as open | `tests/test_state_triage.py::test_a_closed_blocker` |
| #1240, the label read twice | struck: v2 reads no such label |
```
