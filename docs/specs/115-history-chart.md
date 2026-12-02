# S-115: shipmill history --chart: a gate's load as an SVG

status: built
serves: G-1

## Problem

`shipmill history` (spec 113) prints a gate's ticks and sessions as lines: it says what the gate
did, not how loaded it was, how much of an hour went to reading GitHub, to a session, to a
pause, and where the gate stood idle (shipmill/shipmill#2025). On 2026-12-02 a chart drawn by
hand from `history --json` showed shipmill/shipmill's gate reading 7 to 26 minutes per tick
before a launch and losing three ticks to errors in one night, which led to #2014, #2018, and
#2021. A command makes that a routine look instead of a one-off analysis. The design was agreed
with the maintainer on the issue (its comment of 2026-12-02 11:33).

## Behaviour

`shipmill history --chart FILE [--since WHEN] [--fleet]` (`src/shipmill/cli.py`,
`src/shipmill/history_chart.py`) reads the same journals `history` reads, `ticks.jsonl` and
`sessions.jsonl`, over `--since` (spec 113's forms) up to now, writes one SVG to `FILE`, and
prints `wrote FILE`. The SVG holds no script and no external reference: it opens offline in a
browser, and every mark carries a `<title>` tooltip. `--chart` with `--json` exits 2; `--json`
and the text lines are unchanged. It reads no GitHub; with `--fleet` it asks `launchctl print`
whether each gate job is loaded, and writes nothing but `FILE`.

### States

Every mark is coloured by its state, never by the item a session works on. Five states:

| State | Fill | What |
|---|---|---|
| reading | gray | a tick from its `at` to its `ended` |
| session | teal | a session from its LAUNCH tick's `ended`, when the gate starts it after the tick's read, to its end |
| error | red | a tick whose action is `ERROR` or `SESSION_DEAD` |
| paused | amber | a `PAUSED` tick, from its `at` to the next tick's `at` (to its own `ended` when it is the last) |
| idle | none | none of the above |

A session whose end `sessions.jsonl` doesn't hold yet runs to the newest journalled tick's
`ended`; one that left no log (an end of null) is a mark one pixel wide at its launch. Item kind
(issues, pull requests, plans), numbers, outcome, and cost go in the tooltip and, where the bar
is wide enough, its label. The fills come from CSS in the SVG, one set for light and one under
`prefers-color-scheme: dark`. A legend under the chart names the five states.

### The views

The call picks the view:

- **A, lanes** (one gate, `--since` up to 2 days): three lanes on one time axis, tick read,
  session, and pause. A tick that only found a session `RUNNING` is a thin mark on the read lane,
  a third of its height, so a read that overlaps a session stays visible
- **B, one row per gate** (`--fleet`, `--since` up to 2 days): each gate on this host in plist
  order, as `history --fleet` reads them, one lane with its states merged, the shares at the
  row's end. A gate whose launchd job isn't loaded reads `stopped` from its last tick's `ended`,
  hatched, not idle
- **C, heatmap** (`--since` over 2 days, one gate or `--fleet`): for each gate a block of one row
  per local day and one cell per hour, the cell's fill the busy share of that hour (reading,
  session, or error) in five steps of one hue, and a red outline on an hour holding an `ERROR`
  or `SESSION_DEAD` tick

### The axis

Times are in the host's local zone, named on the axis (`times in CET, UTC+01:00`); the journals
keep UTC. A label every hour up to 12 hours, every 3 hours up to a day, every 6 hours up to 2
days; view C labels its days and hours.

### The totals

Under each gate one line: its share of the window reading, in a session, paused, in errors, and
idle, summing to 100%, where an instant in two states counts once, by the order error, paused,
session, reading; then its number of sessions and their cost (`reading 18%, session 41%, paused
3%, errors 2%, idle 36%; 9 sessions, $8.12`). A stopped gate adds its stopped share and `stopped
since HH:MM`: its stopped time is not idle.

## Acceptance criteria

- S-115-1: `history --chart FILE` writes one SVG holding no `<script>` and no external reference, prints `wrote FILE`, and `--chart` with `--json` exits 2
- S-115-2: view A draws each tick on the read lane from `at` to `ended`, a RUNNING tick as a thin mark, each session on the session lane from its LAUNCH tick's end to its own (an unended one to the newest tick's end), and each PAUSED tick on the pause lane up to the next tick's start
- S-115-3: every mark carries a `<title>` with its local start and end and its outcome; a tick's names its reason, a session's its item, numbers, outcome, and cost
- S-115-4: a mark's fill is one of the five states' classes, never set by item kind; ERROR and SESSION_DEAD ticks read error; the SVG defines both a light and a `prefers-color-scheme: dark` palette and a legend naming the five states
- S-115-5: the axis is in the local zone, names it, and labels every hour up to 12 hours, every 3 hours up to a day, and every 6 hours up to 2 days
- S-115-6: each gate's totals line gives its shares of reading, session, paused, errors, and idle, summing to 100% with overlaps counted once in the order error, paused, session, reading, then its sessions and their cost
- S-115-7: `--fleet` up to 2 days draws one row per gate job in plist order with its states merged and its shares at the end, and a gate whose job isn't loaded reads stopped from its last tick's end, not idle
- S-115-8: `--since` over 2 days draws view C: per gate one row per local day and one cell per hour, filled by the hour's busy share, outlined red on an hour with an ERROR or SESSION_DEAD tick

## Out of scope

- An HTML or PNG file: the SVG opens in any browser, and an HTML wrapper adds nothing it lacks
- The host pause's own records (`host/github_limit/<bucket>.json`, one per bucket since spec 114) as the pause lane: each keeps only its bucket's latest pause, so the lane reads the journalled PAUSED ticks, which every pause leaves
- The tiers a tick read as a field: the journal keeps them only in the tick's reason (`read tiers 1-6`), which the tooltip shows
- A live or refreshing chart: it is a file of the window it was asked for

## Decisions relied on

- D-4: no new settings, so nothing goes in `.github/shipmill.toml`

## Issues

- shipmill/shipmill#2025: S-115-1, S-115-2, S-115-3, S-115-4, S-115-5, S-115-6, S-115-7, S-115-8

## Verification

- S-115-1: `test_s115_1_*` (tests/test_history_chart.py) runs `history --chart` on a journal and parses the SVG, and refuses `--chart` with `--json`; on the maintainer's host the three views were drawn from shipmill/shipmill's journal and the fleet's, holds
- S-115-2: `test_s115_2_*` reads the marks of a morning's ticks: a read before a launch, a thin RUNNING mark, a session from its launch tick's end, a pause to the next tick, holds
- S-115-3: `test_s115_3_*` reads every mark's `<title>`, holds
- S-115-4: `test_s115_4_*` charts a plan's and a pull request's sessions in one class, reads ERROR and SESSION_DEAD as error, and finds both palettes and the legend, holds
- S-115-5: `test_s115_5_*` reads the zone's name and the labels for 6, 12, 13, 20, and 25 hours, holds
- S-115-6: `test_s115_6_*` sums overlapping states once by precedence to 100%, holds
- S-115-7: `test_s115_7_*` runs `history --fleet --chart` over two gate jobs, one not loaded, holds
- S-115-8: `test_s115_8_*` reads a 3-day window's hour cells, their fill steps, and the error outline, holds
