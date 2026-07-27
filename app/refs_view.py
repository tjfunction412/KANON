"""The references pane.

References are a separate list on purpose: they are measured with the same
ruler as the album but they are not part of it. They never appear in the
sequence, they never get their own report page, and their order is irrelevant
- so this pane has no move buttons.
"""

from .queue_view import FileListPane


class RefsPane(FileListPane):
    """Reference tracks: measured for comparison, not part of the album."""

    reorderable = False
    show_report = False

    def __init__(self, master, on_change=None):
        super().__init__(
            master,
            title="References",
            subtitle="Your own reference tracks, measured with this same "
                     "ruler. Every per-track report shows the delta against "
                     "their median.",
            accent="#5fb3d4", on_change=on_change)
