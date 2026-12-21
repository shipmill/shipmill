"""Spec 160: the text of shipmill's markers. The codec moved into `domain.codec` beside the
registry it reads (spec 166, M-3); this module imports each of its names back, so its importers
keep working until each moves.
"""

from shipmill.domain.codec import AGENT_LINE as AGENT_LINE
from shipmill.domain.codec import OPEN as OPEN
from shipmill.domain.codec import marker_like as marker_like
from shipmill.domain.codec import marker_line as marker_line
from shipmill.domain.codec import opening as opening
from shipmill.domain.codec import opening_lines as opening_lines
from shipmill.domain.codec import own as own
from shipmill.domain.codec import parse as parse
from shipmill.domain.codec import past_opening as past_opening
from shipmill.domain.codec import render as render
from shipmill.domain.codec import signed as signed
from shipmill.domain.codec import spelled as spelled
from shipmill.domain.codec import typed as typed
from shipmill.domain.codec import written as written
