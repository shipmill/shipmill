# S-172: Releases land as a GitHub App of their own

status: built
serves: G-2

## Problem

A repository that lands its releases as a GitHub App (spec 054) pushes them as the App in
`[agents] app_id`, the App its agents write as (shipmill/shipmill#3595). One App then has two
roles: it writes issues, comments and pull requests all day, and it is the ruleset's bypass
actor for the release commit. A release identity of its own is good practice: each App holds
only the permissions its role needs, and the ruleset names an App that does nothing but
release, so an agent's change reaches the default branch only through a pull request (G-2).

Spec 054 left a release-only App to its own issue. It also left a gap: a repository where
shipmill only cuts releases has no `[agents]` section, so it can't land as an App at all,
though the release side works without the agents (Q-6).

## Behaviour

Adds: `[release] app_id`, `land_app_id`, `shipmill-release`

### The setting

`.github/shipmill.toml` gains an optional top-level section, `[release]`, with one key, `app_id`:
the id of the GitHub App the release pushes protected branches as. The release commit's git
author stays in `[bot]` (`name`, `email`), which works as today.

```toml
[release]
app_id = 234567   # releases land as this App; unset: the App in [agents] app_id
```

- An integer of 1 or more; any other value exits 2 naming `[release]` and the key, as
  `[agents] app_id` does. A wrong value never reads as unset, and any other key in `[release]`
  exits 2 as an unknown key
- The landing App is `[release] app_id` when set, else `[agents] app_id`.
  `src/shipmill/policy/settings.py` answers it in one place, `land_app_id`, for every reader in
  the package. `move-major-tag.yml` reads the config before it has a shipmill to ask, so its key
  step applies the same rule itself
- It needs no `[agents]` section
- It changes nothing else: `shipmill gh`, `shipmill gate`, `shipmill operate`, the release
  commit's author and every other reader of `[agents] app_id` stay as they are
- Without it every command does what it does today, its output byte for byte (D-63), save the
  messages below that now name both keys, and the environment's name `init` keeps (below)

### Who takes the App from it

| Reader | Today | With `[release] app_id` |
|---|---|---|
| `shipmill land --app-key` (`src/shipmill/cli.py`) | mints as `[agents] app_id` | mints as `[release] app_id`, with the same two permissions, and never falls back to another App or to the workflow token |
| `.github/workflows/move-major-tag.yml` | reads `[agents] app_id` from the config | reads `[release] app_id`, else `[agents] app_id`; a `[release] app_id` that is no positive integer fails the step with nothing pushed |
| `shipmill ruleset` (`src/shipmill/ruleset.py`) | its one bypass actor is `[agents] app_id` | its one bypass actor is `[release] app_id` |
| `shipmill init --caller --land-as-app` (`src/shipmill/init.py`) | needs `[agents] app_id` | needs either |
| `shipmill doctor`'s `landing` row (`src/shipmill/doctor.py`, `src/shipmill/landing.py`) | judges the rules for `[agents] app_id` | judges them for `[release] app_id` |

Where neither is set, each still exits 2 or fails as today; its message names both keys,
`[release] app_id` and `[agents] app_id`.

`.github/workflows/land.yml` doesn't change: it hands `shipmill land` the key's path and names
no App, and `shipmill land` reads the config. Its text stays byte for byte, comments included,
because `doctor` compares its digest with each local land job (spec 121), so an edit here would
ask every such repository for a refresh. The key's secret keeps its name, `SHIPMILL_LAND_KEY`.

### When the key and the App id don't belong together

GitHub refuses the token, and nothing falls back to another App. Both writers stop before their
first push, with today's words, which now name the release App:

- `shipmill land` exits 2: `land can't push as the App <id>, so it pushed nothing: GitHub
  refused the JWT for app_id <id> (...); fix: ... or use App <id>'s own private key`
- `move-major-tag.yml` fails its dry-run push, before the major tag moves: `the App <id> can't
  push to <branch> with SHIPMILL_LAND_KEY ...; check the secret is that App's private key ...
  Nothing was pushed`

### `init` keeps the environment the land job names

`shipmill init --caller --land-as-app` writes `land-environment: shipmill-land` whatever the
release workflow named before. A repository that moves to a release App through a second
environment (below) would lose it at the next rewrite, and `doctor` asks for that rewrite. So
when `.github/workflows/release.yml` exists and names a `land-environment`, the rewrite keeps
that name, and the next step `init` prints names it. Otherwise it writes `shipmill-land`.

### `doctor` says when the agents' App still has the bypass

When `[release] app_id` is set and differs from `[agents] app_id`, the `landing` row adds a WARN for
each ruleset it reads whose bypass list names the agents' App, in any `bypass_mode`, and for a
classic protection whose bypass allowances or push restrictions name it. The WARN names the
branch, the ruleset, the agents' App and the fix: take it off the list once a release has landed
as the release App. It comes beside the row's PASS or FAIL for the release App, and never fails
`doctor`, since both Apps are listed while a repository moves over. The rulesets are those the
row reads today, and a list it can't read stays today's WARN.

### Moving a repository to a release App

`docs/release-lanes.md`, Protected default branch, gains a section with these steps. The key
goes into a second environment, so one commit switches the App's id and its key together, and
one revert switches them back:

1. Every place that reads the config runs a shipmill that knows the key: an older one refuses
   it. Set `requires` to that version in the same commit as the key
2. Create the App with Contents: read and write and Workflows: read and write, and install it on
   the repository alone
3. Create a second environment, `shipmill-release`, whose deployment branches are limited to the
   default branch, with the release App's private key as its `SHIPMILL_LAND_KEY`
4. Add the release App to the ruleset's bypass list with `bypass_mode` `always`, beside the
   agents' App
5. While no Release run is in progress, merge one pull request that sets `[release] app_id` and
   changes `land-environment` to `shipmill-release` in `.github/workflows/release.yml`, and in
   any other workflow that names it. A run started before the merge reads the old key and the
   new id: it stops before its first push, and the next run plans the release again
6. Let one release land, and check that the release commit was pushed by the release App
7. Take the agents' App off the bypass list. `doctor`'s `landing` row then passes with no WARN
8. Delete the `SHIPMILL_LAND_KEY` of the old environment

The way back: before step 7, revert the pull request of step 5. After it, first put the agents'
App back on the bypass list, and its key back in the old environment if step 8 deleted it.

`docs/install.md`'s prerequisites row and `skills/shipmill-setup/SKILL.md`'s Branch protection
row name the setting. `docs/release-lanes.md`'s config reference describes `[release]` and
`[bot]`, which has no description today.

## Acceptance criteria

- S-172-1: A config with `[release] app_id` loads with and without an `[agents]` section, and `land_app_id` is `[release] app_id` when set, `[agents] app_id` when only that is set, and none when neither is
- S-172-2: A `[release] app_id` that is 0, negative, a string, a boolean or a float, and any other key in `[release]`, exits 2 naming `[release]` and the key, though `[agents] app_id` is set
- S-172-3: `shipmill land --app-key <path>` with `[release] app_id` set mints its token as that App, with `contents: write` and `workflows: write` only, whether or not `[agents] app_id` is set, and when GitHub refuses the key for that App it exits 2 saying `land can't push as the App <id>, so it pushed nothing` and naming App <id>'s own private key as the fix, with no other App tried
- S-172-4: `shipmill land --app-key <path>` with only `[agents] app_id` set mints as that App, and with neither set exits 2 naming both keys and pushes nothing
- S-172-5: `.github/workflows/move-major-tag.yml`'s key step outputs `[release] app_id` when set, else `[agents] app_id`, and fails naming the key, writing no key file, when `[release] app_id` is no positive integer or neither is set
- S-172-6: `shipmill ruleset` prints `[release] app_id` as its one bypass actor when set, `[agents] app_id` when only that is set, and exits 2 naming both keys when neither is
- S-172-7: `shipmill init --caller --land-as-app` writes the release workflow with only `[release] app_id` set, and exits 2 naming both keys, writing nothing, when neither is set
- S-172-8: `shipmill init --caller --land-as-app --force` keeps the `land-environment` that `.github/workflows/release.yml` names and prints it in the next step, and writes `shipmill-land` when the file is missing or names none
- S-172-9: Under the opt-in, `shipmill doctor`'s `landing` row passes when every refusing ruleset lists `[release] app_id` with `bypass_mode` `always`, fails naming `[release] app_id`'s App when one lists only the agents' App, and fails naming both keys when neither is set
- S-172-10: With `[release] app_id` set and different from `[agents] app_id`, the `landing` row adds a WARN naming the ruleset and the agents' App for each ruleset it reads that lists that App in any `bypass_mode`, and for a classic protection that names it; `doctor` still exits 0 when nothing else fails
- S-172-11: With `[release] app_id` unset, or equal to `[agents] app_id`, the `landing` row prints no such WARN
- S-172-12: `.github/workflows/land.yml` is byte for byte what it was before this spec
- S-172-13: `docs/release-lanes.md` gives the steps in the order above with the way back, and `docs/install.md`'s prerequisites row and `skills/shipmill-setup/SKILL.md`'s Branch protection row name `[release] app_id`; `docs/release-lanes.md`'s config reference describes `[release]` and `[bot]`

## Out of scope

- Creating the App, storing its key and changing a ruleset: the maintainer's steps, with rights
  shipmill doesn't have. `shipmill app-create` keeps creating the agents' App
- Setting `[release] app_id` in this repository: it comes with those steps
- Checking that the environment's key belongs to `[release] app_id`: only the two jobs that
  push read the key, and each stops before its first push when it doesn't
- Two keys in one environment, or a second secret name: a second environment does the same with
  no change to `land.yml`
- The release tag, the work branch, the GitHub release and the dispatches: they stay with the
  workflow token (spec 054)

## Decisions relied on

- D-4: the setting is in `.github/shipmill.toml`
- D-9: the WARN shows only where a release App is set
- D-14: no fallback to another identity when the App's can't be set up
- D-50: the order of the publish and the references doesn't change
- D-54: agents still write as the App in `[agents] app_id`
- D-249 (supersedes D-63): a config without the key behaves as before
- D-90: `move-major-tag.yml` still asks for `contents: write` alone
- D-234: the key isn't in `[land]`, where any key but `window` stops the merge gate

## Issues

- shipmill/shipmill#3602: S-172-1, S-172-2, S-172-3, S-172-4, S-172-5, S-172-6, S-172-7, S-172-8, S-172-9, S-172-10, S-172-11, S-172-12, S-172-13

## Verification

- S-172-1: ran tests/test_s172_release_app.py's `test_s172_1_*`: `policy.load` and the checkout's reader both give `[release] app_id` first, with and without `[agents]`, holds
- S-172-2: ran tests/test_s172_release_app.py's `test_s172_2_*`: 0, -1, a string, true, a float and an unknown key are each refused naming `[release]` and the key beside a good `[agents] app_id`, holds
- S-172-3: ran tests/test_s172_release_app.py's `test_s172_3_*`: the JWT's issuer is the release App, one token with the two permissions; with GitHub answering 401, exit 2 with the words the criterion quotes, no other issuer tried and origin unchanged, holds
- S-172-4: ran tests/test_s172_release_app.py's `test_s172_4_*` and the `agents-alone` case, and tests/test_land_as_app.py's `test_s054_4_*` for the message, holds
- S-172-5: ran tests/test_s172_release_app.py's `test_s172_5_*`, which run the key step's own script with bash: the App's id for each config, and a failure with no key file for each bad value, a quoted number included; ran actionlint on the file, clean, holds
- S-172-6: ran tests/test_s172_release_app.py's `test_s172_6_*`; `shipmill ruleset` in this repository, which sets no `[release]`, prints the same bytes as `origin/main`'s, holds
- S-172-7: ran tests/test_s172_release_app.py's `test_s172_7_*`, holds
- S-172-8: ran tests/test_s172_release_app.py's `test_s172_8_*`: a second environment's name survives `--force` and is the one the next step names, a missing file or a commented line gives `shipmill-land`, holds
- S-172-9: ran tests/test_s172_release_app.py's `test_s172_9_*`, and tests/test_doctor_landing.py for a config without `[release]`, holds
- S-172-10: ran tests/test_s172_release_app.py's `test_s172_10_*`: a WARN beside the PASS for `always` and `pull_request`, one for a ruleset over two branches, and one for classic protection's reviews and restrictions; `doctor` exits 1 on a FAIL alone, holds
- S-172-11: ran tests/test_s172_release_app.py's `test_s172_11_*`, holds
- S-172-12: `git diff 4031e4fe7 -- .github/workflows/land.yml` prints nothing; `test_s172_12_*` pins that the file names no release App and hands over the key's path alone, holds
- S-172-13: ran tests/test_s172_release_app.py's `test_s172_13_*` and read the section, the config reference, and both rows, holds
