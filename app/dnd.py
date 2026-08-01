"""Optional drag-and-drop: audio dragged in from Explorer or Finder.

tkinterdnd2 is not required to run KANON. If it is missing, or if its Tcl
library will not load on this platform, every function here reports failure
and the app behaves exactly as it does without it - the Add buttons stay the
only way in. Nothing in this module raises into the caller: a window that
cannot accept a drop is a missing convenience, not a reason to fail launch.
"""

import sys
from pathlib import Path

try:
    from tkinterdnd2 import COPY, DND_FILES, TkinterDnD
except Exception:       # not installed, or installed and broken
    TkinterDnD = None
    COPY = "copy"
    DND_FILES = "DND_Files"


def enable(root) -> bool:
    """Load tkdnd into an existing Tk root. True if drag-drop is now live.

    The root is a customtkinter CTk, not tkinterdnd2's own Tk subclass, and
    replacing the root's class under CustomTkinter is not worth the risk.
    Requiring the Tcl package into the interpreter the root already owns is
    the supported way round that; the wrapper's per-widget methods are
    attached to tkinter.BaseWidget when the module is imported, so every
    widget in the window has them either way.
    """
    if TkinterDnD is None:
        return False
    try:
        # require() is the documented entry point for a root somebody else
        # built; older releases only have the private _require it wraps.
        loader = getattr(TkinterDnD, "require", None) or TkinterDnD._require
        loader(root)
    except Exception:
        return False    # no tkdnd for this platform, or it would not load
    return True


def register(widget, on_paths) -> bool:
    """Let WIDGET accept dropped files, handing the paths to ON_PATHS.

    tkdnd delivers a drop to the nearest registered widget at or above the
    one under the pointer, so registering a pane covers its rows and its
    scrolling list without either having to know about any of this.
    """
    if TkinterDnD is None:
        return False
    try:
        widget.drop_target_register(DND_FILES)
        widget.dnd_bind("<<Drop>>",
                        lambda event: drop(widget, event.data, on_paths))
    except Exception:
        return False
    return True


def drop(widget, data, on_paths) -> str:
    """Handle one drop.

    Kept separate from the binding in register() so the GUI smoke test can
    drive the whole path with a synthetic payload - there is no way to ask
    the window manager for a real drag from a test.
    """
    paths = split_payload(widget, data)
    if paths:
        on_paths(paths)
    return COPY


def split_payload(widget, data):
    """Turn tkdnd's payload into paths.

    The payload is a Tcl list and a path containing spaces arrives braced,
    so the interpreter takes it apart rather than str.split - which would
    mangle every "01 - Track.wav" ever dropped.
    """
    try:
        items = widget.tk.splitlist(data)
    except Exception:
        items = [data]
    return [Path(item) for item in items if item]


def status() -> str:
    """One line for --selftest: whether a build here could drag and drop.

    The packaged build is the case worth reporting. tkinterdnd2 locates its
    Tcl library relative to its own __file__, so a bundle that collected the
    Python module but not the tkdnd folder beside it imports cleanly and then
    never fires a drop. This states which libraries actually made it in.
    """
    if TkinterDnD is None:
        return "unavailable (tkinterdnd2 not installed)"
    folder = Path(TkinterDnD.__file__).resolve().parent / "tkdnd"
    if not folder.is_dir():
        return f"tkinterdnd2 present, but no tkdnd folder at {folder}"
    prefix = {"darwin": "osx-", "win32": "win-"}.get(sys.platform, "linux-")
    mine = sorted(p.name for p in folder.iterdir()
                  if p.is_dir() and p.name.startswith(prefix))
    if not mine:
        return f"tkinterdnd2 present, but no {prefix}* tkdnd library beside it"
    return "tkinterdnd2 + tkdnd " + ", ".join(mine)
