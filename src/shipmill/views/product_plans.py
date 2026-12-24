"""`product plans`' view: the lines `state intake` prints, and its exit"""

from shipmill.commands.product_plans import Plans
from shipmill.views.base import Exits, View
from shipmill.views.state_intake import SHOWN, lines

VIEWS = (View(Plans, text=SHOWN, exception=lines, exits=Exits("action", {True: 1, False: 0})),)
