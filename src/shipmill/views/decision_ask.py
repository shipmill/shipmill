"""`decision ask`'s view: the question's URL, or on a dry run the question it would write"""

from shipmill.ops.decision_ask import AskRecorded
from shipmill.views.base import RECORDED, View

VIEWS = (View(AskRecorded, (*RECORDED.text, "label_added", "head"), RECORDED.exception),)
