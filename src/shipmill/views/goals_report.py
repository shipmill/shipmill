"""`goals report`'s view: the lines `script retro gather --goals` prints"""

from shipmill.commands.goals_report import Goals
from shipmill.views.base import View
from shipmill.views.script_retro_gather import SHOWN, lines

VIEWS = (View(Goals, text=SHOWN, exception=lines),)
