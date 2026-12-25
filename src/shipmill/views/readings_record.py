"""How `readings record` prints: as every operation whose text is a comment"""

from shipmill.commands.readings_record import ReadingRecorded
from shipmill.views.base import RECORDED, View

VIEWS = (View(ReadingRecorded, text=RECORDED.text, exception=RECORDED.exception),)
