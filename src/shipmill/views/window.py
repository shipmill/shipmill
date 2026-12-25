"""`window`'s views: a labelled line per field, or that no window is configured"""

from shipmill.commands.window import NoWindow, Window
from shipmill.views.base import View

VIEWS = (
    View(NoWindow, ("configured", "refused")),
    View(
        Window,
        (
            "configured",
            "timezone",
            "open",
            "opens",
            "closes",
            "labels",
            "bypass_labels",
            "queued_label",
            "spacing_minutes",
            "last_held_merge",
            "next_merge",
            "refused",
        ),
    ),
)
