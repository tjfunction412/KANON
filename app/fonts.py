"""Shared font objects for the whole UI.

Its own module because it has to be cheap to import: the loading screen needs
fonts before the measurement stack is loaded, and everything else in ``app``
drags scipy in behind it.
"""

import customtkinter as ctk

_FONTS = {}


def font(size: int, weight: str = "normal"):
    """Shared CTkFont objects, created once and never released.

    A CTkFont is a tkinter.font.Font, and Font.__del__ calls into Tcl. If a
    widget is destroyed its fonts become garbage, and whichever thread happens
    to run the collector then makes that Tcl call - which, from the analysis
    thread, blocks for about a second each time. Sharing the fonts means there
    is never a font to finalise. This applies to the loading screen too: its
    widgets are destroyed the moment the real UI is built.
    """
    key = (size, weight)
    if key not in _FONTS:
        _FONTS[key] = ctk.CTkFont(size=size, weight=weight)
    return _FONTS[key]
