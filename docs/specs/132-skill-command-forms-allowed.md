# S-132: Every command form a skill prescribes to a headless session passes the gate's allowlist and the delivery hook

status: built
serves: G-2

## Problem

A headless gate session can't prompt, so a command its allowlist doesn't match, or the
delivery hook refuses, is denied, and the session either finds another way or hands the work
to the maintainer through the needs-decision protocol. In 41 gate sessions, 40 of the 147
denied commands were the shipmill plugin's own scripts and forms: commands a shipmill skill
told the session to run. Nothing checks the skills' text against the allowlist and the hook,
so a session learns of the gap from the denial, after the release that shipped it.

Spec 064 checks a repository's declared `[agents] verify` commands through the same two
steps; the forms the skills themselves prescribe are checked nowhere. This is W-2 of the
accepted plan #2000 for G-2, filed as #2041; its check issue is #2459.

## Behaviour

Adds: `src/shipmill/command_forms.py`, `tests/test_command_forms.py`, `skills/command-forms.toml`

### The prescribed forms

A new module, `src/shipmill/command_forms.py`, reads the command forms of every skill a
headless gate session runs: each Markdown file under `skills/` (a `SKILL.md`, its
`references/`, its `agents/`) of every skill but `skills/shipmill-setup/`, which a person runs.
A form is:

- each line of a fenced code block tagged `bash` or `sh`, past a leading `$ `, skipping blank
  lines and `#` comment lines; a line ending in `\` is joined with the next
- each inline code span whose first word is `gh`, `git`, `uv`, `uvx`, or `shipmill` and that
  holds at least one more word

Each form is kept with its file and line. Before the check, a form is made runnable:

- each `<...>` and each `{...}` placeholder becomes the word `x`, and a `...` word is dropped
- a form whose program is `shipmill` is checked as `uvx shipmill==<version> <the rest>`, the
  pinned call the skills tell every session to make (spec 031), `<version>` being the package's
  version in `pyproject.toml`

### The check

Each form goes through steps 1 and 2 of spec 064's check, reusing `src/shipmill/verify.py`
(`Allowlist`, `DeliveryHook`, the parts and substitutions it reads), and is never run:

1. The allowlist: each part matches an allow rule of `HEADLESS_TOOLS` in
   `src/shipmill/gate.py`, the allowlist every headless gate session has with no
   `--claude-arg` flag and no settings file
2. The delivery hook: the repository's own `hooks/hooks.json` and `hooks/delivery.py` judge
   each part with `SHIPMILL_GATE=1` (D-82), in a temporary git checkout whose
   `.github/shipmill.toml` sets `[agents] app_id` and with `SHIPMILL_APP_KEY` set, the setup
   under which the hook applies its App rules (D-14), so a form passes under the strictest gate.
   A refusal by the hook's `leaks` rule (spec 081, D-94) counts as a pass: that rule judges the
   commits a `git push` sends, through `shipmill leaks push`, and refuses a push whose ref
   doesn't exist, while a form names no commits, so every `git push <remote> x` would fail it

A form fails when a part fails either step. Its failure names the file and line, the form as
written, and the detail spec 064's `Entry` gives (`no allow rule matches ...`, or the hook's
rule and its Instead line).

### Exempt forms

Some code spans quote a form the text forbids (`gh issue close --comment`, a `--body "..."`
call) or one a person runs. `skills/command-forms.toml` lists them, one table each with the
`file`, the `form` as written, and a `reason`; an exempt form is not checked. An entry whose
form no longer appears in its file fails the check, so the list doesn't outlive its text.

### Where it runs

`tests/test_command_forms.py` runs the check over the repository's skills as a pytest test, so
CI's test job fails on a pull request that adds or changes a skill's form the allowlist or
the hook refuses, and on one that changes `HEADLESS_TOOLS` or `hooks/delivery.py` so that a
prescribed form fails. The release workflow cuts a release from the default branch, where
every merge passed that job, so no release ships a refused form.

## Acceptance criteria

- S-132-1: `src/shipmill/command_forms.py` reads, from each Markdown file under `skills/` except `skills/shipmill-setup/`, every line of a `bash` or `sh` fenced block (blank and `#` lines skipped, a trailing `\` joined, a leading `$ ` dropped) and every code span whose first word is `gh`, `git`, `uv`, `uvx`, or `shipmill` with at least one more word, each with its file and line; a span whose only word is the program, and any code span starting with another word, is not a form
- S-132-2: a form's `<...>` and `{...}` placeholders become `x` and a `...` word is dropped before the check, and a form whose program is `shipmill` is checked as `uvx shipmill==<version> <rest>` with the version in `pyproject.toml`
- S-132-3: a form a part of which no allow rule of `HEADLESS_TOOLS` matches fails with its file, line, form, and the `no allow rule matches` detail; a test proves it with a form such as `cd x && gh issue view x`
- S-132-4: a form a part of which the delivery hook refuses under `SHIPMILL_GATE=1`, in a checkout whose config sets `[agents] app_id` with `SHIPMILL_APP_KEY` set, fails with its file, line, form, the hook's rule, and its Instead line; a test proves it with a form such as `uv run env x` (D-82) and one such as `gh issue comment x --body-file x` (the App rule)
- S-132-5: no form is executed: the check runs only the allowlist match and the hook, and a test proves a form whose run would write a file leaves no file
- S-132-6: a form listed in `skills/command-forms.toml` with its file, form, and reason is not checked; an entry whose form its file no longer holds fails the check naming the entry; an entry missing `file`, `form`, or `reason` fails the check naming it
- S-132-7: `tests/test_command_forms.py` runs the check over the repository's own `skills/` and passes on the default branch, so CI's test job holds every prescribed form
- S-132-8: a form whose only refusal is the hook's `leaks` rule passes, and a test proves it with a form such as `git push -u origin x`, which that rule refuses since the checkout has no ref `x`

## Out of scope

- The allowlist `--claude-arg` flags and settings files widen on one gate: a form every gate is told to run must pass the baseline every gate has
- Running the forms: whether a form works once allowed is each script's own tests' job, and step 3 of spec 064 stays with `[agents] verify`
- Commands a session composes itself (a `cd` before a command, a brace expansion): only the forms a skill's text prescribes are checked; the gates' `denied.json` reads the rest, as #2459's check does
- Changing a form or the allowlist to pass: the build fixes what the check finds on the default branch in the same pull request as S-132-7, or lists the form as exempt with its reason
- A `shipmill` command that runs the check outside the test suite

## Decisions relied on

- D-14
- D-82
- D-94

## Issues

- shipmill/shipmill#2643: S-132-1, S-132-2, S-132-3, S-132-4, S-132-5, S-132-6, S-132-7, S-132-8

## Verification

- S-132-1: `command_forms.read` on a file with `bash`, `sh`, nested `markdown`, and `text` fences, a code span across a line break, an escaped backtick, and spans of one word or another program, and `forms` over a tree with `references/`, `agents/`, and `skills/shipmill-setup/`; the forms and lines read match, and the setup skill's are left out (`test_s132_1_*`)
- S-132-2: `Form.runnable` turns `<n>` and `{owner/repo}` into `x` and drops `...`, and `shipmill claim <n> --holder <holder>` reads `uvx shipmill==<version> claim x --holder x` with the `pyproject.toml` version; a `shipmill gh` form passes the hook's bare-shipmill rule (`test_s132_2_*`)
- S-132-3: `cd <dir> && gh issue view <n>` fails naming its file, line 2, the form as written, and `no allow rule matches` for `cd x` (`test_s132_3_*`)
- S-132-4: `uv run env x` fails naming the hook's uv-run rule and its Instead line, and `gh issue comment <n> --body-file <file>` the app-writes rule with `Instead: uvx shipmill==<version> gh issue comment x --body-file x`; the hook runs with `SHIPMILL_GATE=1` and `SHIPMILL_APP_KEY` in a temporary `git init` checkout whose config sets `[agents] app_id`, gone after the check (`test_s132_4_*`)
- S-132-5: `git init <tmp>/made` and `gh issue list > <tmp>/written.txt` both pass the check and neither path exists after it (`test_s132_5_*`)
- S-132-6: a listed form isn't checked while the same file unlisted fails it; an entry whose form left its file, and one missing `file`, `form`, or `reason`, each fail naming the entry; an entry written `uvx shipmill==<version>` matches the form at any pinned version (`test_s132_6_*`)
- S-132-7: `check(ROOT)` over the repository's 630 skill forms returns no failure, after this build rewrote the refused forms in the skills and listed the rest in `skills/command-forms.toml` (`test_s132_7_*`)
- S-132-8: the hook refuses `git push -u origin x` with its leaks rule in the temporary checkout, and the form passes the check (`test_s132_8_*`)
