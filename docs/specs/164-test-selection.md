# S-164: A pull request's CI runs the tests its change can reach

status: built
serves: G-24

## Problem

shipmill's CI runs the whole suite on every pull request: about 20,500 tests in 4 parallel
shards (`tests/shards.py`, #2510), 100 to 140 s of pytest each, about 3 minutes of wall time
with checkout, `uv sync` and mypy. G-24 holds pull-request CI at a median of 3 minutes, and an
agent waits on every run, again after each rebase D-119 asks for.

Most of that time tests code the pull request didn't touch. A per-test coverage analysis
(2026-12-19, at 1c310c4c0) found no duplicate tests to delete: 86% of test time is spent
waiting on subprocesses, and most tests are table-driven cases of shared paths. #3136 (cases
in process) and #3137 (repositories from the template) make each test cheaper. This spec
stops running the tests a change can't reach: a pull request's CI runs the tests whose
recorded behaviour its diff touches, plus a set that always runs, and every push to main and
every release still run the full suite, which catches what a selection missed.

This is shipmill's own CI, in `.github/workflows/` and `tests/`. It adds no shipmill command,
flag, or config key, and changes nothing a connected repository runs.

## Behaviour

### 1. The test map

The map records, for one commit of main, what each test reached when the full suite ran
there. It is built by a pytest plugin in `tests/testmap.py`, loaded by
`tests/conftest.py`, and active only under its build option.

Adds: `tests/testmap.py`, `tests/selection.py`, `.github/workflows/test-map.yml`, `--test-map-build`, `--test-map-select`, `test-map.json.gz`

**What it records, per test id** (setup, call and teardown together):

- **Functions it ran**: from coverage.py's per-test contexts (branch measurement on) over
  every `.py` file under `src/shipmill`, `skills` (the scripts and `skills/_shipmill_guard.py`
  alike) and `hooks`, reduced to the innermost function (`def`, decorators included, by `ast` at the
  map's commit) that holds each arc's ends. A file's arcs outside every function count for
  the file only
- **Files it read**: every path under the checkout, outside `.git` and `.venv`, that it
  opened (the `open` audit event, mode kept, so a `.py` read as text, such as a scan of
  `src/`, counts and an import's `rb` read doesn't), and every directory it listed
  (`os.listdir`, `os.scandir`, `glob.glob`), through `sys.addaudithook`. A hook is no patch:
  nothing the code under test calls is replaced (D-208)
- **Processes it spawned** (the `subprocess.Popen` audit event): whether it ran a Python
  interpreter, `shipmill`, `uv`, `uvx` or a `.py` file, and whether it ran `git` with a
  working directory, after `-C`, inside the checkout (save `init` and `clone`, which act on
  the path they are given)
- **Its outcome** in the map's run

**What runs outside a test.** Two kinds of code run for many tests at once, and the plugin
records each under its own context, which the map then gives to every test it serves:

- **Collection.** A test module's top-level code runs while pytest collects it, before any
  test id exists (`TEXT = WORKFLOW.read_text()`, a glob of fixtures, `Version.parse(...)` in
  a parametrize list, a module-level spawn). While a module is collected the plugin switches
  the coverage context and the audit hook's owner to that module, so the functions it ran
  and the reads, listings and spawns it made go to every test of the module
- **Shared fixtures.** A fixture of `class`, `module`, `package` or `session` scope sets up
  once, under the first test that asks for it. The plugin wraps `pytest_fixture_setup` and
  its finalizers in a context of the fixture's own (its name and the node that defines it),
  so the functions, reads and spawns of its setup and teardown go to every test whose
  `fixturenames` include it under that definition. When the fixture's setup ends, the context
  switches back to the test whose setup asked for it, so the rest of that setup is the test's

**Caches.** A function wrapped in `functools.cache` or `functools.lru_cache` runs its body
for the first test that calls it and serves the rest from the cache, so coverage would list
only that test, and under `--dist worksteal` which test that is changes from run to run.
Under `--test-map-build` the plugin finds, once after collection, every such wrapper in the
measured modules' namespaces and their classes, and clears each before every test: a test's
contexts then hold every body it reaches. This changes what a build run caches, not what any
function does, and is no patch (D-208). A hand-written memo (a module-level dict) is not
cleared; a miss it causes surfaces on main's full run (section 3).

The map is one file, `test-map.json.gz`: the map's format version, its commit, the
coverage.py and Python versions, the test ids, and per measured file its functions (qualified
name, first and last line at the map's commit, the tests that ran it) and the tests that ran
any of its lines; per path, the tests that read it; per directory, the tests that listed it;
the sets of spawning, git-in-checkout and failed tests. Measured on 1c310c4c0, the functions
part for 18,857 tests is 11.5 MiB of JSON, 1.1 MiB gzipped.

**Coverage on Python 3.14.** Per-test contexts need `COVERAGE_CORE=ctrace`: coverage.py's
default `sysmon` core on 3.14 disables a location after its first hit, so each arc goes to
the first test that ran it, and 8,300 of 20,500 tests got any data in the analysis. The map
job sets `COVERAGE_CORE=ctrace`. The plugin drives coverage.py through its API, not
pytest-cov: under `--test-map-build` each process (each xdist worker included) starts one
`coverage.Coverage` with its own data file and calls `switch_context` with the test id as each
test starts, and without the option it imports nothing of coverage. coverage.py joins the dev
dependencies in `pyproject.toml` and `uv.lock`; no pytest plugin is added, so no other run
loads it.

**Not pytest-testmon.** testmon (2.4.2) records the code each test runs with coverage.py,
keeps a checksum per code block in `.testmondata`, and deselects a test whose blocks are
unchanged. Its own pages say the file holds only the last result of each test as seen by one
job, that parallel jobs can't merge their results (its hosted service is its answer for
those), and that it doesn't track static files (txt, xml, other project assets); they name no
tracking of subprocesses. Here 4 shards must share one map, tests read `docs/`, skills and
fixtures, and 1,647 tests have no in-process arcs (about 695 run shipmill as a process, the
rest read text or scan `src/`, #3141), so each gap would need a rule
of its own beside testmon anyway. The own selector is two small modules beside
`tests/shards.py`, its rules are this section and section 2, and `--test-map-select` prints
why each test is in.

**Who builds it, and where it is kept.** A new workflow, `.github/workflows/test-map.yml`,
runs on every push to main and on `workflow_dispatch`. It runs the full suite in 4 shards
(`--shard N/4`, as CI does) with `--test-map-build`, then one job combines the shards' parts
into `test-map.json.gz` and saves it with `actions/cache/save` under the key
`test-map-v<format>-<sha>`. Its jobs pin uv and Python as `ci.yml`'s do (D-80). A pull request's run restores the newest with
`actions/cache/restore` and the restore key `test-map-v<format>-`: a cache main wrote is
readable from every pull request, forks included, and a pull request's own cache never
reaches main's. The workflow is apart from CI so main's proving run keeps its time and the
checks D-75 reads on main's head don't wait for coverage. Its jobs exit 0 when the map was
built, also when tests failed (pytest's exit 1: main's own CI run reports the failure, and
the map records the failed tests), and fail on any other exit or when a shard's part is
missing. A shard whose worker crashed records its tests with no data, which section 2 runs
always.

**How stale it may be.** Any age is sound: the selection diffs the pull request's checkout
against the map's own commit (section 2), so a change main made since the map counts as
changed, and a test added since has no data and runs. Staleness only adds tests. The
selection prints the map's commit and how many commits of main it is behind.

**When it is missing.** The full suite runs, and the run's summary line names why: no map
restored, a map whose format version isn't the selector's, a map that doesn't parse, or a
map whose commit is not an ancestor of the checked-out commit.

### 2. Selection

CI's pull-request run passes `--test-map-select test-map.json.gz` to pytest in `check` and
`pytest-2` to `pytest-4`. `tests/selection.py` reads the map, diffs the map's commit against
the checked-out commit (`git diff <map commit>`, the pull request's merge commit, with renames
detected), and keeps a test when any rule below holds; `--shard` then splits the kept tests as
before. Lines are the map commit's, the old side of each hunk; an insertion counts the lines
on both sides of it.

A test is kept when:

1. **A function it ran changed**: a changed line falls inside a function the test ran
   (innermost `def`, its decorators included)
2. **A name it uses changed at module level**: a changed line of a measured file falls
   outside every function body (an import, a constant, a class attribute, a decorator, a
   `def` line with its defaults and annotations). The changed top-level statements bind names
   (assignment targets, `def` and `class` names, imported names). A test is kept when it ran
   a function that loads one of those names (`NAME` or `module.NAME`) in its body, its
   defaults, its decorators or its annotations, in that file or in any measured or `tests/`
   module that imports the name or the module. Names derived from a changed one are followed
   the same way: a re-export (`from a import X` in `b`, then `from b import X`), a module-level
   name whose value loads it (`Y = X + 1`), and a class whose body, bases or decorators load
   it (a dataclass field default, `class Sub(Base)`). A changed or derived class also keeps
   every test that ran one of its methods. Every test of a test module that loads one of the
   names is kept. A deleted or renamed file, and a change that binds no name (a bare call run
   at import), keep every test that depends on the file or on a measured module importing it,
   directly or through other measured modules, where a test depends on a file when it ran a
   line of it or its test module imports it, directly or through measured modules. A name read
   only dynamically (`getattr(module, "X")`, `globals()`) is not followed; main's full run
   catches it (section 3)
3. **Its test module changed**: every test of a changed `tests/test_*.py`
4. **A helper of its module changed**: a `tests/` module that isn't a test module, through
   the test modules that import it directly or through other helpers
5. **It read the changed path**: any path, of any kind (`docs/`, `skills/**/*.md`,
   `changelog.d/`, `.github/workflows/` other than `ci.yml`, a fixture file), that the test
   opened in the map's run, its test module's collection included; for an added, deleted or
   renamed path, every test that listed or read anything in its directory
6. **It always runs**:
   - a test that spawned a Python interpreter, `shipmill`, `uv`, `uvx` or a `.py` file: the
     child's code is invisible to the parent's coverage. On 583dbbd that is 1,855 tests. Of
     the 1,647 tests with no in-process arcs, about 695 run a process and are here; the other
     950 run none and are selected by what they read (rule 5) or by their test module's
     imports (rule 2) (#3141). #3136 moves many of the spawning cases in process, and each one
     moved leaves this set at the next map
   - a test that ran `git` on the checkout itself (its working directory, after `-C`, inside
     the checkout, save `init` and `clone`, which act on the path they are given): it reads
     the repository through a process. On 583dbbd that is 15 tests (`show`, `ls-tree`,
     `ls-files`)
   - a test the map has no data for: added since the map, renamed, or with no function, read
     or spawn recorded (a worker crash included)
   - a test that failed or errored in the map's run

**Subprocess coverage is not used.** coverage.py measures a child process (`[run] patch =
subprocess`), and with `[run] context = ${COVERAGE_CONTEXT-}` its arcs carry the test id the
parent exports as `COVERAGE_CONTEXT` (checked with coverage.py 7.18 under
`COVERAGE_CORE=ctrace`, #3141); the test-level dynamic context alone leaves the child's empty.
Exporting the id per test is a hand-made edit of `os.environ`, which D-208 forbids, and it
still misses a test that passes its own `env=` to the process (about 100 test modules do), a
`uvx shipmill==` child and a `bash -c` workflow step. The always-run rule keeps these tests
safe, and #3136 makes them selectable by the ordinary rules.

**The full suite runs instead** (every test kept, the summary line naming the cause) when the
diff changes `pyproject.toml`, `uv.lock`, `.python-version`, `tests/conftest.py` or any
`tests/` module it imports, `tests/shards.py`, `tests/selection.py`, `tests/testmap.py`,
`.github/workflows/ci.yml` or `.github/workflows/test-map.yml`; when a changed `.py` file is
outside `src/`, `skills/`, `hooks/` and `tests/` (a measured root the map lacks); when the map
is missing (section 1); and on any CI run whose `github.event_name` isn't `pull_request`: a
push to main, `workflow_dispatch`, which is how a person runs a pull request's full suite by
hand, and a release's call of CI, whose event is the release workflow's own (a called
workflow sees its caller's event, never `workflow_call`).

**What it prints.** Before the tests, one summary line: the map's commit and age in commits,
the changed paths, the tests kept by each rule, the always-run count, and the kept share, or
`full suite: <cause>`. `--test-map-select` with `-v` also prints each kept test's first rule
and the path or function behind it. A shard that keeps no test passes, exit 0, with
`no test of this shard is affected` (pytest would exit 5).

**What stays whole.** ruff, `ruff format --check`, mypy, `specs check`, `specs coverage`,
`product check`, `review check` and actionlint run on the whole tree in every
run, as today: they take seconds.

### 3. What proves a pull request

`merge-checks` (spec 080) reads `check`'s commands and finds `pytest` there, so the context
still reads as proving `tests`, and `pr_gate.py` still waits for every check. What the green
means changes, and this section is that rule:

- A pull request's green proves the kept tests pass on its merge commit: every test whose
  recorded behaviour its diff can reach by sections 1 and 2, every test of the always-run
  set, and the whole lint, type and repository checks
- The full suite still runs on every push to main (CI's `push` run, unchanged) and on every
  release (`release.yml`'s `workflow_call` of CI, unchanged), so nothing reaches a release
  on a selected run alone
- **A miss surfaces on main's full run.** A failure a pull request's selected run left out
  turns main's CI red after the merge. D-75 holds: no pull request lands on a red main save
  the one that repairs it. The repair is a pull request with a `Repairs:` line, or the
  revert of the merged pull request (`shipmill revert open`), whichever is ready first. The
  test-map workflow's next run on that commit records the failed test, so later pull
  requests run it always until it passes on main again
- **A miss is a bug in the selector.** On a push to main, each of the 4 pytest jobs, when its
  pytest step failed, restores the map saved for the commit's parent exactly
  (`test-map-v<format>-<parent sha>`, no restore key), runs the selection for the parent to
  commit diff against it, and prints `selection miss: <test id>` for each of its own failed
  tests that selection would have left out, or `no selection miss`; with no map for the
  parent it prints `selection miss: unknown, no map for <parent sha>`. Whoever repairs main
  (a gate session working the red base, or the maintainer) files an issue for each miss,
  naming the test, the merged pull request and the rule that should have kept it

### 4. Measure

Estimated, not measured on Linux. Per-test seconds come from a local full run at 1c310c4c0
(Python 3.14.7, `-n auto` on 10 cores, 4,024 test-seconds summed over workers); the rules of
section 2 were applied to the functions coverage recorded there (`COVERAGE_CORE=ctrace`, one
process per module) and to the reads and spawns an audit-hook run recorded at 583dbbd, for
the diffs of the last 30 pull requests merged on main (#3056 to #3133, 2026-12-17 to
2026-12-19). The estimate leaves out rule 2's class-method term, so it reads a little low.

| | kept share of test-seconds |
|---|---|
| always-run set alone (1,855 spawning, 15 git-on-checkout, 301 without data) | 32% |
| median pull request | 72% |
| mean | 74% |
| best (#3111, `items_show.py` alone) | 34% |
| 25th / 75th percentile | 59% / 93% |
| full suite (`pyproject.toml`: #3070, #3077) | 2 of 30 |

Kept share by pull request: under 40% for 2, 40 to 60% for 6, 60 to 80% for 10, 80 to 95%
for 8, 95% or more for 4. The rules first tried were coarser: following a module-level change
to every test of every module importing the file kept a median of 92%, and to every test that
ran the file 99.9%, because these 30 pull requests mostly changed `state/triage.py`,
`model.py`, `items_show.py` and `cli.py`, which most tests run.

**In CI time.** Today a shard's pytest step takes 100 to 140 s: about 20 s to start and
collect, the rest running its quarter of the suite. Scaling the running part by the kept
share, the slowest shard takes about 107 s at the median (33 s less, the `check` job about
2:35 instead of 3:07), 61 s at the best case, and 131 s at the 75th percentile. Restoring
the map and selecting add a few seconds: unzipping the map, the diff, and parsing the changed
files and the import graph; pytest still collects the whole suite before it deselects, which
is inside the 20 s. The coverage analysis ran one process per module, so a cached function's
body went to one test per module rather than per worker; with the caches cleared per test
(section 1) a cached function lists more tests, so the shares here read somewhat low. So on this month's work selection saves about a quarter of the
pytest time at the median and little on a pull request that changes a core module: the floor
is the always-run set, a third of the suite, almost all of it the tests that spawn Python.
#3136 moves those cases in process, after which the ordinary rules select them: without the
always-run set the median kept share would be 52%, a projection that assumes every such
test becomes selectable with the reach it has today. The build is worth ordering after #3136
for that reason, and section 3's `selection miss` line and the summary line's kept share
measure the real saving once it runs.

## Acceptance criteria

- S-164-1: `pytest --test-map-build <dir>` with `COVERAGE_CORE=ctrace` writes a map part whose every test id lists the functions it ran across setup, call and teardown, each named by its innermost `def` with its first and last line at the map's commit, so a test that runs only `f` in a module with `f` and `g` is listed under `f` and not `g`; a test that calls a `functools.cache` function after another test already called it is listed under that function too; a function a test module's top-level code runs during collection, and one a `class`, `module`, `package` or `session` fixture's setup runs, is listed for every test of that module, or for every test that uses the fixture
- S-164-2: the map records a path a test opened under the checkout with its mode, a directory it listed through `os.listdir`, `os.scandir` or `glob.glob`, whether it spawned a Python interpreter, `shipmill`, `uv`, `uvx` or a `.py` file, and whether it ran `git` on the checkout itself (its working directory, after `-C`, inside the checkout, save `init` and `clone`); an import's read of a `.py` file is not recorded as a read; a read, listing or spawn made while a test module is collected is given to every test of that module, and one made by a `class`, `module`, `package` or `session` fixture's setup or teardown to every test that uses the fixture
- S-164-3: no part of the map's plugin replaces a function, attribute or environment variable the code under test reads; it observes through `sys.addaudithook` and coverage.py alone, and `tests/test_no_monkeypatch.py` passes over it; a run without `--test-map-build` imports no `coverage` module
- S-164-4: the test-map workflow runs on every push to main and on `workflow_dispatch`, builds the map in 4 shards, combines the parts into `test-map.json.gz` naming its commit, format version, coverage.py and Python versions, and saves it to the actions cache under `test-map-v<format>-<sha>`; it exits 0 when pytest exits 0 or 1 and fails on any other exit or a missing part
- S-164-5: a change inside a function's body keeps exactly the tests the map lists under that function, plus the always-run set, and no test that ran only other functions of the file; a line inserted between two lines of one function's body counts as a change to that function
- S-164-6: a change to a measured file's line outside every function keeps every test that ran a function loading a name the changed statements bind, in that file or in a module importing the name or the module, followed through re-exports and derived module-level names, and every test of a test module that loads one; a name loaded in a function's defaults, decorators or annotations counts as loaded by it, a class whose body, bases or decorators load a changed name is followed as a derived name, and a changed or derived class also keeps every test that ran one of its methods; so a changed constant `X` in module `a` keeps a test that ran `b.f`, where module `b` does `from a import X` and `f` reads `X`, and not a test that ran only `a.g`, which doesn't
- S-164-7: a deleted or renamed measured file, and a module-level change that binds no name, keep every test that ran a line of that file or of a measured module importing it, directly or transitively, and every test whose test module imports any of them
- S-164-8: a changed `tests/test_*.py` keeps all of its tests; a changed `tests/` helper keeps every test of the test modules importing it, directly or through other helpers
- S-164-9: a changed path of any kind keeps the tests that opened it in the map's run; an added, deleted or renamed path also keeps the tests that listed or read anything in its directory
- S-164-10: a test that spawned a Python interpreter, `shipmill`, `uv`, `uvx` or a `.py` file, one that ran `git` on the checkout itself, one with no data in the map, and one that failed or errored in the map's run is kept for every diff, an empty one included
- S-164-11: the full suite runs, with `full suite: <cause>` on the summary line, when the diff touches `pyproject.toml`, `uv.lock`, `.python-version`, `tests/conftest.py` or a `tests/` module it imports, `tests/shards.py`, `tests/selection.py`, `tests/testmap.py`, `.github/workflows/ci.yml` or `.github/workflows/test-map.yml`, or a `.py` file outside `src/`, `skills/`, `hooks/` and `tests/`
- S-164-12: the full suite runs, naming the cause, when no map is restored, when the map's format version differs from the selector's, when it doesn't parse, and when its commit is not an ancestor of the checked-out commit
- S-164-13: the selection diffs the map's commit against the checked-out commit, so a function main changed after the map's commit keeps its tests in a pull request that didn't touch it, and a test added after the map's commit is kept
- S-164-14: CI passes `--test-map-select` in `check` and `pytest-2` to `pytest-4`, after restoring the newest map, only when `github.event_name` is `pull_request`; a push to main, `workflow_dispatch` and a release's call of CI pass no selection and run the full suite; the job names stay `check`, `pytest-2`, `pytest-3` and `pytest-4`
- S-164-15: the selection prints one summary line before the tests naming the map's commit and how many commits it is behind, the changed paths, the count kept by each rule, the always-run count and the kept share; with `-v` each kept test's first rule and the path or function behind it
- S-164-16: `--shard N/M` splits the kept tests by the same crc32 rule as today, and a shard that keeps no test exits 0 printing `no test of this shard is affected`
- S-164-17: on a push to main, a pytest job whose pytest step failed restores the map saved for the commit's parent exactly, runs the selection for the parent to commit diff, and prints `selection miss: <test id>` for each of its failed tests that selection would have left out, `no selection miss`, or `selection miss: unknown, no map for <parent sha>` when no such map is saved
- S-164-18: `shipmill merge-checks` reads the `check` context as proving `tests`, type check and lint with the selection in place

## Out of scope

- Making each test cheaper: #3136 (cases in process) and #3137 (repositories from the
  template)
- Subprocess coverage (section 2 says why); the spawning tests become selectable as #3136
  moves them in process
- Line-level selection inside a function: a function's tests run when any line of it changes,
  so an added branch is never missed for lack of a neighbouring covered line
- Fewer or more shards for a selected run, and moving pytest out of `check`: the 4 jobs and
  their names stay as spec 054's ruleset names them
- Test selection for connected repositories: this is shipmill's own CI, not a shipmill
  feature (`docs/v2-architecture.md` section 5 admits no new command, flag or config key
  during the move, and this adds none)

## Decisions relied on

- D-28
- D-75
- D-253 (supersedes D-80)
- D-119
- D-151
- D-208
- D-215

## Issues

- shipmill/shipmill#3155: S-164-1, S-164-2, S-164-3
- shipmill/shipmill#3156: S-164-4
- shipmill/shipmill#3157: S-164-5, S-164-6, S-164-7, S-164-8, S-164-9, S-164-10, S-164-11, S-164-12, S-164-13, S-164-15, S-164-16
- shipmill/shipmill#3158: S-164-14, S-164-17, S-164-18

## Verification

- S-164-1: built in #3155, `tests/test_s164_testmap.py` runs a build over a fixture project and
  checks a test listed under `f` and not `g`, a `functools.cache` function listed for every
  caller, collection and shared fixtures given to the tests they serve, one part per xdist
  worker, and a function owning its body and not its def line; holds
- S-164-2: built in #3155, `tests/test_s164_testmap.py` checks the reads with their modes, the
  listings, the Python spawns and `git` on the checkout, a shell script read for each command, a
  glob listing the folder before its wildcards, and an import's read left out; holds
- S-164-3: built in #3155, `tests/test_s164_testmap.py` checks a run without `--test-map-build`
  imports no `coverage` module and that the plugin assigns no attribute but its own and no
  environment variable; `tests/test_no_monkeypatch.py` passes over it; holds
- S-164-4: built in #3156, `tests/test_s164_testmap_workflow.py` checks `test-map.yml`'s
  triggers, its 4 shards with the C tracer, the combine and its refusals, the save under
  `test-map-v<format>-<sha>`, and the shard step's exit for pytest's 0, 1 and other exits run
  under bash; holds
- S-164-5: built in #3157, `tests/test_s164_selection.py` runs `selection.select` on a git
  repository and a map built for it: a change in a function's body keeps its tests and no other,
  and a line inserted inside a body is a change to that function; holds
- S-164-6: built in #3157, `tests/test_s164_selection.py` checks a changed constant keeping the
  tests of every function loading it, a changed def line keeping the functions it decorates,
  the `from a import X` example, and a conftest fixture loading a changed name; holds
- S-164-7: built in #3157, `tests/test_s164_selection.py` checks a deleted, renamed or nameless
  change and a bare call loading a changed name keeping every test depending on the file; holds
- S-164-8: built in #3157, `tests/test_s164_selection.py` checks a changed test module keeping
  all its tests, and a changed helper, a test module another imports included, keeping the
  tests of the modules importing it; holds
- S-164-9: built in #3157, `tests/test_s164_selection.py` checks a changed path keeping the
  tests that opened it, and an added or deleted path, in a new folder too, keeping the tests
  that listed or read in its folder; holds
- S-164-10: built in #3157, `tests/test_s164_selection.py` checks the always-run set kept for an
  empty diff; holds
- S-164-11: built in #3157, `tests/test_s164_selection.py` checks each harness, dependency and
  CI path, and a `.py` file outside the measured folders, running the full suite naming it;
  holds
- S-164-12: built in #3157, `tests/test_s164_selection.py` checks a missing map, another format,
  one that doesn't parse, and one not at an ancestor running the full suite naming why; holds
- S-164-13: built in #3157, `tests/test_s164_selection.py` checks the diff runs from the map's
  commit, not the merge base; holds
- S-164-15: built in #3157, `tests/test_s164_selection.py` checks the summary line's map, age,
  changes, rules and share, and through a nested pytest the summary printed before the tests and
  each rule under `-v`; holds
- S-164-16: built in #3157, `tests/test_s164_selection.py` runs the plugin through a nested
  pytest: a shard splits the kept tests by crc32 and an empty one passes printing
  `no test of this shard is affected`, under xdist too; holds
- S-164-14: built in #3158, `tests/test_s164_ci.py` reads `ci.yml`: `check` and `pytest-2` to
  `pytest-4` keep their ids with no `name:`, each sets `SELECT_TESTS` from
  `github.event_name == 'pull_request' && !inputs.ref` (a release's call is the only run with
  `inputs.ref`), restores the newest map under `test-map.yml`'s path and restore key before
  pytest, and its pytest step run under bash passes `--test-map-select test-map.json.gz` only
  when selecting; a missing map runs the full suite; holds. The run on GitHub itself is CI's to
  show
- S-164-17: built in #3158, `tests/test_s164_ci.py` runs `selection.misses` and
  `python -m tests.selection miss` on a git repository: a failed test the parent-to-commit
  selection left out prints `selection miss: <test id>`, kept ones print `no selection miss`, a
  missing map prints `selection miss: unknown, no map for <parent sha>`, and a full-suite diff
  leaves no miss; it reads `ci.yml`'s two steps after each pytest step, run on a push's failed
  pytest step alone, under `continue-on-error`, restoring `test-map-v<format>-<parent sha>` with
  no restore key; holds
- S-164-18: built in #3158, `tests/test_s164_ci.py` reads `ci.yml`'s `check` job with
  `merge_checks.read`: `tests, type check, lint`, its pytest command carrying
  `--test-map-select`, the miss step `unknown`; `tests/test_merge_checks.py`'s S-080-7 test
  still passes; holds
