"""Spec 103, Part 1: a gate tick first runs a cheap pre-check, conditional REST reads each
reduced to a digest, and runs the GraphQL change check only on a move, a change due on the
gate's side (the sweep the floor), or, while the last change check found a wait on another
repo's item, 60 minutes after it (#2483), on the tick that sees it (spec 138). A fake forge answers
the pre-check's reads with ETags and counts them; the fake source of test_gate_walk logs the
change check and every tier read, each a GraphQL request or a watch_state.py run"""

import datetime as dt

from shipmill.forge import precheck

MINUTE = dt.timedelta(minutes=1)


# -- what it reads


def test_s103_3_gh_api_i_output_reads_as_its_status_etag_and_body() -> None:
    """gh exits 1 on a 304 or a 404, so the status comes from what `gh api -i` printed"""
    ok = 'HTTP/2.0 200 OK\r\nEtag: W/"abc"\r\nX-Other: 1\r\n\r\n{"tag_name": "v1"}'
    assert precheck.parse_include(ok) == (200, 'W/"abc"', '{"tag_name": "v1"}')
    assert precheck.parse_include('HTTP/2.0 304 Not Modified\nETag: "x"\n\n') == (304, '"x"', "")
    assert precheck.parse_include("gh: not logged in")[0] == 0  # no answer: a failed read, so a move
