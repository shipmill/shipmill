"""v2's generic renderer (spec 166 section 9), the package `present.py` became in 4.0's eleventh
pull request: JSON and text for any result, knowing no field of one. It imports only its own
`Result` and `views.View` (P-2).

What `present.py` held besides moved out of it: the graph's filters into `domain.items.graph_filter`
(P-4, build 4), the graph's text trees into its view, `views.GRAPH` (P-3), and the still-open
list `progress N --holds` writes into `progress` (P-5)"""

from shipmill.present.render import CONTROL as CONTROL
from shipmill.present.render import SHORT as SHORT
from shipmill.present.render import Format as Format
from shipmill.present.render import chosen as chosen
from shipmill.present.render import escaped as escaped
from shipmill.present.render import json_of as json_of
from shipmill.present.render import key_of as key_of
from shipmill.present.render import labelled as labelled
from shipmill.present.render import plain as plain
from shipmill.present.render import printed as printed
from shipmill.present.render import render as render
from shipmill.present.render import shown as shown
from shipmill.present.result import Result as Result
