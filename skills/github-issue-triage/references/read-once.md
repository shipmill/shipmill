# Read a person's prose once (spec 160, D-198)

A person's comment or body is prose. Only an agent reads it, once. The agent records what it read as a `read` marker in the item's one readings comment, and from then on shipmill's deterministic readers read that marker, never the text. This file is the one place github-issue-triage, github-pr-triage and product-intake take the step from.

## Which texts are owed a reading

Each body and comment on the item by an author D-16 trusts (OWNER, MEMBER or COLLABORATOR), or by the `--bot-login` without the agent marker (the maintainer's own account where no App is set), and on an issue, a comment by one of its assignees after the newest hand-off, trusted or not, since assigning trusts them with that issue and their `done` report counts (S-017-12); an untrusted assignee's reading counts for `done=yes` alone, and any other key in it counts for nothing. Three kinds of text are owed nothing:

- shipmill's own text: it carries the agent marker and, where the App is set, the App wrote it
- any other outsider's text
- another bot's text

An interactive session may still read an outsider's text, and its reading counts like any other.

A text is owed again when it is edited, since its reading is bound to the text's `lastEditedAt` (else its `createdAt`), and when the registry's readings version rises past the reading's `v`.

## The step

Run each `shipmill` command below as `uvx shipmill==0.448.3 <command>`, the release this plugin pins (spec 031).

1. Run `shipmill readings show <n>` (one JSON object where stdout is no terminal, `--text` for lines). It gives each owed text, `@<login>'s comment <id> of <date>` or `body`, with its reading's keys or `unread`
2. Read each `unread` text once, in full, as it stands now
3. Record what it says that a reader acts on, and nothing else: `shipmill readings record <n> --of <id|body> --edited <YYYY-MM-DDTHH:MM:SSZ> [key=value ...]`, with the text's `databaseId` or `body` and its `lastEditedAt`, else its `createdAt`. A reading with no key says the text holds nothing a reader acts on; record it all the same, so the text is read and owes nothing
4. To correct a reading, read the text again and record it again. The new reading replaces the old one of the same `--of`, and the visible line beside it changes with it

Record under your claim of the item, so two writers never edit the readings comment at once. The command refuses three things, each with a coded refusal: a key the registry doesn't allow for `read`, a text that isn't on the item (or is shipmill's own), and an `--edited` older than the text's last edit (`TEXT_EDITED`: read it again).

## The keys

| What the text says | Keys |
|---|---|
| A hold: "waits on #N", "blocked by", "on hold until" | `holds=#12,#13`, `until=<date>`, `release=yes` (until the next stable release) |
| A veto, a comment whose first word is veto (spec 030) | `veto=yes` |
| A person's done report, a first line starting `done` (spec 017) | `done=yes` |
| A direct answer to a needs-decision question (S-055-8) | `question=<comment id> option=<n>`, or `question=<comment id> own=yes` |
| A plan's answer: accept, decline, hold, edit, propose, answer by | `answer=accept\|decline\|hold\|edit\|propose`, `works=W-1,W-2`, `except=W-3`, `reason=N-n`, `until=<date>`, `item=#N`, `release=yes`, `answer_by=<date>` |
| A project's answer on its head (`continue`, `hold`, `stop: <reason>`), an opportunity's (`accept G-n`, `accept new goal`, a decline's reason) | `answer=continue\|hold\|stop\|accept\|decline`, `goal=G-n` or `new_goal=yes` with `accept` alone, `why=<the reason as written>`, `reason=N-n` for a non-goal it names |
| A body's `Depends on #N` | set the blocked-by relation with `shipmill link --blocked-by`; `depends=#N` only for a dependency the forge can't hold, a pull request's among them; where the forge refuses the relation, `chains.py link` records it itself, in the `item depends=` pair on shipmill's own issue or the App's `waits-on` comment on a person's |
| A body's `Part of #N` | set the sub-issue relation; `part_of=#N` only where the forge can't hold it, as on a pull request |
| A body's `## Check` section (spec 042) | `check=yes` |
| A body's `Serves: G-n` | `serves=G-1,G-2` |
| A pull request body's `Spec for #N`, `Repairs:` | `spec_for=#N`, `repairs=<the failed run's URL>` |
| An issue body saying it builds part of a spec, naming its file `docs/specs/NNN-<slug>.md` | `builds=docs/specs/NNN-<slug>.md`, only where the body says the issue builds that spec, not where it mentions it in passing: the merge gate allows the build the files that spec names (S-122-7) |

A pull request's closing keywords are GitHub's closing references, so they get no key; one in its title links nothing while the pull request is open, though a squash merge makes the title the commit's subject and closes the issue (D-96), so the merge gate reads it.

## The triage verdict's marker

A triage verdict comment opens with its `verdict` pair, the visible line and the marker line, and its `Triage:` text follows for people: the readers read the pair alone, and a verdict without it counts for nothing. `shipmill triage verdict <n> implement` writes an implement verdict, with its `Files:` line; `shipmill marker render` and `shipmill gh` refuse one by hand. For any other verdict you post through `shipmill gh`, print the pair with `shipmill marker render verdict word=<word> [key=value...]` and put it first, for example:

```
Triage verdict: postponed; revisit on src/shipmill/commands/gate.py.
<!-- shipmill:verdict word=postponed revisit=src/shipmill/commands/gate.py -->
```

The words are `opportunity`, `feature`, `clarify`, `needs-decision`, `plan`, `postponed`, `wont-fix`, `duplicate` and `upstream`. The other keys are optional:

- `serves=G-1,G-2` and `lead=G-1`: the goals it serves and the one it leads
- `plan=yes`
- `hits=N-n`: a won't fix's non-goal
- `grouped=#N`: the opportunity a request was grouped into
- `revisit=<path>,<path>`: the paths a postpone revisits on
- `kept=<condition>`: kept open until, in one line

Never spell the pair by hand: its visible line is the registry's rendering of the keys, and `shipmill gh` refuses a pair that doesn't parse or whose visible line differs (`MARKER_MALFORMED`).

## The item pair on a body you file

An issue or pull request body you file through `shipmill gh` with a `## Check` section, a `Serves:` line, an Evidence section or a `Repairs:` line opens with its `item` pair, and the prose follows for people: the readers read shipmill's own body by the pair alone, so a `## Check` under no `check=yes` counts for nothing. Print it with `shipmill marker render item [key=value...]` and put it first, for example:

```
Filed by shipmill; has a check.
<!-- shipmill:item check=yes -->
```

The keys, each optional:

- `check=yes`: the body has a `## Check` section (a person's step, an upstream report with a check)
- `serves=G-1,G-2`: the goals its `Serves:` line names (an opportunity, a plan's filed item)
- `evidence=#N,#M`: the requests an opportunity's Evidence section links
- `repairs=<run URL>`: the failed run a pull request repairs ([ci-failures.md](../../github-pr-triage/references/ci-failures.md))

`builds` and `spec_for` are written by commands: `specs.py split` prints a build issue's body with its pair, and `shipmill spec open` writes the spec pull request's (`shipmill spec adopt <PR>` writes it into one the App opened before the pair), so `shipmill marker render` and `shipmill gh` refuse `spec_for` by hand (`SPEC_FOR_BY_OPERATION`). The table above is for a person's body, which carries no pair.
