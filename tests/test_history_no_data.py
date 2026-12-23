"""Spec 115 (S-115-12 to S-115-14): a span no journal covers reads no data, the shares are of the
journalled span, and view B's quick no-op ticks are faint"""

from shipmill.domain import gate_chart as chart

from .test_history_chart import SVG, at, ended, gate, root, tick, titled, window


def classes_titled(svg: str, ending: str) -> list[str]:
    return [c for c, t in titled(svg) if t.endswith(ending)]


# -- S-115-12: no data ---------------------------------------------------------------------------


def test_s115_12_before_the_first_tick_and_a_gap_over_an_hour_are_no_data() -> None:
    ticks = [tick(30, 31), tick(45, 46), tick(120, 121), tick(181, 182)]
    found = chart.missing(gate(ticks), window(240))
    assert found == [(at(0), at(30)), (at(46), at(120))]  # 74 minutes; 59 from 121 to 181 is no gap
    assert chart.missing(gate([]), window(60)) == [(at(0), at(60))]  # no journal at all
    assert chart.missing(gate([tick(0, 1), tick(61, 62)]), window(90)) == []  # exactly an hour: covered


def test_s115_12_no_data_is_never_idle_and_a_journal_that_covers_the_gap_wins() -> None:
    # a session from 1 runs to 100, over a 90-minute gap between ticks: its journal covers it
    ticks = [tick(0, 1, "LAUNCH", "w", "s1", "ISSUES NEW o/r"), tick(91, 92)]
    pieces = chart.pieces_of(gate(ticks, {"s1": ended("s1", 1, 100)}), window(120))
    assert chart.Uncovered.NO_DATA not in {p.state for p in pieces}
    pieces = chart.pieces_of(gate([tick(10, 11), tick(91, 92)]), window(120))
    assert [(p.start, p.end, p.state) for p in pieces if p.state is not chart.State.READING] == [
        (at(0), at(10), chart.Uncovered.NO_DATA),
        (at(11), at(91), chart.Uncovered.NO_DATA),
        (at(92), at(120), chart.State.IDLE),
    ]


def test_s115_12_view_a_draws_no_data_as_a_dashed_outline_on_each_lane() -> None:
    svg = chart.svg([gate([tick(60, 61)])], window(120), fleet=False)
    assert classes_titled(svg, "12-02 02:00-03:00 no data") == ["nodata"] * len(chart.Lane)
    style = root(svg).find(f"{SVG}style")
    assert style is not None and style.text is not None
    assert ".nodata{fill:none;" in style.text and "stroke-dasharray" in style.text.split(".nodata{")[1]
    texts = [t.text for t in root(svg).iter(f"{SVG}text")]
    assert "no data" in texts  # the legend names it


def test_s115_12_view_b_draws_no_data_and_a_stopped_gate_keeps_its_hatch() -> None:
    loaded = chart.Gate("o/a", [tick(60, 61)], {}, True)
    stopped = chart.Gate("o/b", [tick(60, 61)], {}, False)
    svg = chart.svg([loaded, stopped], window(120), fleet=True)
    assert classes_titled(svg, "12-02 02:00-03:00 no data") == ["nodata", "nodata"]
    assert classes_titled(svg, "12-02 03:01-04:00 stopped") == ["stopped"]  # after its last tick


def test_s115_12_view_c_draws_an_hour_no_journal_covers_as_no_data() -> None:
    w = window(3 * 24 * 60)
    ticks = [tick(150, 151)]  # the journal begins at 04:30 EET
    first = chart.cells(gate(ticks), w)[0]
    assert first[2].no_data and first[3].no_data  # 02:00 and 03:00 EET: before the first tick
    assert not first[4].no_data and first[4].busy == 1 / 30  # half the hour journalled, a minute busy
    svg = chart.svg([gate(ticks)], w, fleet=False)
    assert classes_titled(svg, "12-02 02:00-03:00 no data") == ["nodata"]
    assert "no data" in [t.text for t in root(svg).iter(f"{SVG}text")]


# -- S-115-13: the shares of the journalled span -------------------------------------------------


def test_s115_13_the_shares_sum_to_100_over_the_journalled_span_and_the_line_names_it() -> None:
    found = chart.totals(gate([tick(60, 70)]), window(120))
    assert found.shares == {"reading": 17, "session": 0, "error": 0, "paused": 0, "idle": 83}
    assert found.covered == (at(60), at(120)) and found.partial
    assert found.line("o/r", window(120)) == (
        "o/r: reading 17%, session 0%, paused 0%, errors 0%, idle 83%; 0 sessions, $0.00; "
        "shares over 2026-12-02 03:00 to now"
    )


def test_s115_13_a_gap_inside_the_span_counts_in_no_share() -> None:
    found = chart.totals(gate([tick(0, 10), tick(100, 110), tick(120, 120)]), window(120))
    # 10 to 100 is no data: 30 journalled minutes, 20 of them reading
    assert found.shares["reading"] == 67 and found.shares["idle"] == 33
    assert not found.partial and "shares over" not in found.line("o/r", window(120))


def test_s115_13_a_gate_with_no_journal_in_the_window_says_so() -> None:
    assert chart.totals(gate([]), window(60)).line("o/r", window(60)) == "o/r: no journal in this window"
    svg = chart.svg([gate([])], window(60), fleet=True)
    texts = [t.text for t in root(svg).iter(f"{SVG}text")]
    assert "o/r: no journal in this window" in texts and "no journal" in texts  # the row's end too


# -- S-115-14: view B's smaller points -----------------------------------------------------------


def test_s115_14_view_b_draws_a_quick_no_op_tick_at_a_third_of_the_opacity() -> None:
    ticks = [
        tick(0, 0.5),  # a quick read that found nothing: faint
        tick(10, 12),  # a two-minute read: not faint
        tick(20, 20.5, "ERROR", "boom"),  # a quick error: not faint
        tick(30, 30.5, "LAUNCH", "w", "s1", "ISSUES NEW o/r"),  # a quick launch: not faint
    ]
    g = gate(ticks, {"s1": ended("s1", 30.5, 40)})
    svg = chart.svg([g], window(60), fleet=True)
    assert classes_titled(svg, "12-02 02:00 tick read") == ["reading faint"]
    assert classes_titled(svg, "12-02 02:10-02:12 tick read") == ["reading"]
    assert classes_titled(svg, "12-02 02:20 error") == ["error"]
    assert classes_titled(svg, "12-02 02:30 tick read") == ["reading"]
    style = root(svg).find(f"{SVG}style")
    assert style is not None and style.text is not None and ".faint{opacity:0.333}" in style.text
    assert chart.totals(g, window(60)).shares["reading"] == 5  # still counts: 3 of 60 minutes, its 30 s too
    lanes = chart.svg([g], window(60), fleet=False)  # view A draws it as before
    assert not any("faint" in c for c, _ in titled(lanes))


def test_s115_14_view_b_names_its_row_end_shares_in_words() -> None:
    svg = chart.svg([gate([tick(0, 6)])], window(60), fleet=True)
    texts = [t.text for t in root(svg).iter(f"{SVG}text")]
    assert "reading 10%, session 0%, paused 0%, errors 0%" in texts


def test_s115_14_a_mark_in_one_minute_names_one_time() -> None:
    w = window(60)
    assert w.range(at(5), at(5.5)) == "12-02 02:05"
    assert w.range(at(5), at(6)) == "12-02 02:05-02:06"
    no_log = gate([tick(0, 1, "LAUNCH", "w", "s1", "ISSUES NEW o/r")], {"s1": ended("s1", 1, None)})
    [session] = [m for m in chart.marks(no_log, w) if m.lane is chart.Lane.SESSION]
    assert session.title.startswith("12-02 02:01 session s1")
