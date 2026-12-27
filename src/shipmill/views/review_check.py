"""`review check`'s view: each broken rule on a line, nothing when there is none, and its exit"""

from shipmill.commands.review_check import ReviewCheck
from shipmill.views.base import Exits, View

VIEWS = (
    View(
        ReviewCheck,
        text=("well_formed", "files", "problems"),
        exception=lambda answer, asked: list(answer.problems),
        exits=Exits("well_formed", {True: 0, False: 1}),
    ),
)
