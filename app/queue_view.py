"""The album queue pane, and the generic file-list pane it is built from.

The queue is ordered: the album summary reports the change at each gap, so
"track 3 follows track 2" is data, not decoration. Rows can be moved.
"""

import re
import webbrowser
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk

from core.audio import READABLE_EXTENSIONS

# Status colours describe where a file is in the pipeline. Nothing here is a
# judgement about the audio - this app does not have opinions about audio.
STATE_COLORS = {
    "pending": "#7c8798",
    "analyzing": "#ffb454",
    "rendering": "#ffb454",
    "done": "#8bd48b",
    "error": "#e07a7a",
}

# Patterns go in as a tuple, not one space-separated string: Tk on macOS does
# not split a multi-pattern string the way the Windows dialog does, and the
# filter would silently match nothing.
FILETYPES = [
    ("Audio files", tuple(f"*{e}" for e in READABLE_EXTENSIONS)),
    ("All files", "*"),
]


_FONTS = {}


def font(size: int, weight: str = "normal"):
    """Shared CTkFont objects, created once and never released.

    A CTkFont is a tkinter.font.Font, and Font.__del__ calls into Tcl. If a
    row is destroyed its fonts become garbage, and whichever thread happens to
    run the collector then makes that Tcl call - which, from the analysis
    thread, blocks for about a second each time. Sharing the fonts means there
    is never a font to finalise.
    """
    key = (size, weight)
    if key not in _FONTS:
        _FONTS[key] = ctk.CTkFont(size=size, weight=weight)
    return _FONTS[key]


def elide(text: str, limit: int, keep_end: bool = False) -> str:
    """Shorten a label. Paths keep their tail; filenames keep their head."""
    text = str(text)
    if len(text) <= limit:
        return text
    return ("…" + text[-(limit - 1):]) if keep_end else (text[: limit - 1] + "…")


def natural_key(path: Path):
    """Sort '2 - Song' before '10 - Song' the way a track listing reads."""
    return [int(part) if part.isdigit() else part.lower()
            for part in re.split(r"(\d+)", path.name)]


def folder_audio(folder):
    """Every readable audio file directly inside FOLDER, in track order."""
    return sorted(
        (p for p in Path(folder).iterdir()
         if p.is_file() and p.suffix.lower() in READABLE_EXTENSIONS),
        key=natural_key)


def open_in_browser(path):
    """Open a finished report in the system's default browser.

    webbrowser.open on a file:// URI works the same on macOS, Windows and
    Linux. Deliberately not os.startfile: that exists only on Windows, and
    this app is run from source on a Mac.
    """
    webbrowser.open(Path(path).resolve().as_uri())


class FileRow(ctk.CTkFrame):
    """One file in a pane: position, name, status, and its buttons."""

    def __init__(self, master, path: Path, index: int, pane):
        super().__init__(master, fg_color="#1a1e25", corner_radius=6)
        self.path = path
        self.pane = pane
        self.report_path = None

        self.grid_columnconfigure(1, weight=1)

        self.index_label = ctk.CTkLabel(self, text=f"{index}", width=26,
                                        text_color="#6c7686",
                                        font=font(12))
        self.index_label.grid(row=0, column=0, rowspan=2, padx=(8, 2), pady=6)

        self.name_label = ctk.CTkLabel(
            self, text=elide(path.name, 40), anchor="w",
            font=font(13, "bold"))
        self.name_label.grid(row=0, column=1, sticky="ew", padx=4, pady=(6, 0))

        self.path_label = ctk.CTkLabel(
            self, text=elide(path.parent, 38, keep_end=True), anchor="w",
            text_color="#6c7686", font=font(10))
        self.path_label.grid(row=1, column=1, sticky="ew", padx=4, pady=(0, 6))

        self.status_label = ctk.CTkLabel(
            self, text="pending", width=96, anchor="e",
            text_color=STATE_COLORS["pending"], font=font(11))
        self.status_label.grid(row=0, column=2, rowspan=2, padx=6)

        column = 3
        self.buttons = []
        if pane.reorderable:
            for text, delta in (("▲", -1), ("▼", 1)):
                btn = ctk.CTkButton(
                    self, text=text, width=26, height=24, fg_color="#242a33",
                    hover_color="#2f3742", font=font(11),
                    command=lambda d=delta: pane.move(self.path, d))
                btn.grid(row=0, column=column, rowspan=2, padx=1)
                self.buttons.append(btn)
                column += 1

        if pane.show_report:
            self.report_button = ctk.CTkButton(
                self, text="Report", width=62, height=24, state="disabled",
                fg_color="#2a3a45", hover_color="#35505f",
                font=font(11), command=self._open_report)
            self.report_button.grid(row=0, column=column, rowspan=2, padx=3)
            self.buttons.append(self.report_button)
            column += 1
        else:
            self.report_button = None

        self.remove_button = ctk.CTkButton(
            self, text="✕", width=26, height=24, fg_color="#242a33",
            hover_color="#5a2f2f", font=font(11),
            command=lambda: pane.remove(self.path))
        self.remove_button.grid(row=0, column=column, rowspan=2,
                                padx=(1, 8))
        self.buttons.append(self.remove_button)

    # ------------------------------------------------------------ state
    def set_index(self, index: int):
        self.index_label.configure(text=str(index))

    def set_status(self, state: str, detail: str = "", report=None):
        text = detail or state
        self.status_label.configure(
            text=text[:22], text_color=STATE_COLORS.get(state, "#7c8798"))
        if report:
            self.report_path = report
            if self.report_button is not None:
                self.report_button.configure(state="normal")

    def reset(self):
        self.report_path = None
        self.status_label.configure(text="pending",
                                    text_color=STATE_COLORS["pending"])
        if self.report_button is not None:
            self.report_button.configure(state="disabled")

    def set_enabled(self, enabled: bool):
        for button in self.buttons:
            if button is self.report_button:
                continue
            button.configure(state="normal" if enabled else "disabled")

    def _open_report(self):
        if self.report_path:
            open_in_browser(self.report_path)


class FileListPane(ctk.CTkFrame):
    """A titled, ordered list of audio files with add/remove controls."""

    reorderable = True
    show_report = True

    def __init__(self, master, title: str, subtitle: str, accent="#ffb454",
                 on_change=None):
        super().__init__(master, fg_color="#12161c", corner_radius=10)
        self.on_change = on_change
        self._paths = []
        self._rows = {}
        self._accepts_files = True
        self._subtitle = subtitle

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 0))
        header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(header, text=title, anchor="w", text_color=accent,
                     font=font(15, "bold")
                     ).grid(row=0, column=0, sticky="w")
        self.count_label = ctk.CTkLabel(header, text="0 files", anchor="e",
                                        text_color="#6c7686",
                                        font=font(11))
        self.count_label.grid(row=0, column=1, sticky="e")
        self.subtitle_label = ctk.CTkLabel(
            header, text=subtitle, anchor="w", text_color="#7c8798",
            font=font(11), justify="left", wraplength=380)
        self.subtitle_label.grid(row=1, column=0, columnspan=2, sticky="w",
                                 pady=(2, 0))
        self._wrap_width = 380
        self.bind("<Configure>", self._on_resize)

        controls = ctk.CTkFrame(self, fg_color="transparent")
        controls.grid(row=1, column=0, sticky="ew", padx=12, pady=(8, 6))
        self.control_buttons = []
        for text, command in (("Add files…", self.add_files),
                              ("Add folder…", self.add_folder),
                              ("Clear", self.clear)):
            btn = ctk.CTkButton(controls, text=text, width=96, height=28,
                                fg_color="#242a33", hover_color="#2f3742",
                                font=font(12), command=command)
            btn.pack(side="left", padx=(0, 6))
            self.control_buttons.append(btn)

        self.list_frame = ctk.CTkScrollableFrame(self, fg_color="#0f1216",
                                                 corner_radius=8)
        self.list_frame.grid(row=2, column=0, sticky="nsew", padx=12,
                             pady=(0, 12))
        self.list_frame.grid_columnconfigure(0, weight=1)

        self.empty_label = ctk.CTkLabel(
            self.list_frame, text="No files yet.", text_color="#4f5764",
            font=font(12))
        self.empty_label.grid(row=0, column=0, pady=18)

    # ------------------------------------------------------------ contents
    def paths(self):
        return list(self._paths)

    def add_paths(self, paths):
        added = 0
        for path in paths:
            path = Path(path)
            if path in self._paths or not path.exists():
                continue
            self._paths.append(path)
            added += 1
        if added:
            self._rebuild()
        return added

    def add_files(self):
        chosen = filedialog.askopenfilenames(title="Add audio files",
                                             filetypes=FILETYPES)
        if chosen:
            self.add_paths(Path(c) for c in chosen)

    def add_folder(self):
        folder = filedialog.askdirectory(title="Add every audio file in a folder")
        if folder:
            self.add_paths(folder_audio(folder))

    def add_dropped(self, paths):
        """Take what a file manager dropped on this pane.

        Same rules as the buttons: a folder contributes its audio files the
        way "Add folder…" does, anything unreadable is passed over the way
        the dialog's filter passes over it, and add_paths still de-duplicates.
        A drop arrives in whatever order the file manager happened to hand
        over, which is not a track listing, so the batch is sorted like a
        folder is - the arrows are there for the running order anyway.
        """
        if not self._accepts_files:
            return 0
        found = []
        for path in paths:
            path = Path(path)
            if path.is_dir():
                found.extend(folder_audio(path))
            elif path.suffix.lower() in READABLE_EXTENSIONS:
                found.append(path)
        return self.add_paths(sorted(found, key=natural_key))

    def remove(self, path):
        if path in self._paths:
            self._paths.remove(path)
            self._rebuild()

    def clear(self):
        self._paths.clear()
        self._rebuild()

    def move(self, path, delta):
        if path not in self._paths:
            return
        i = self._paths.index(path)
        j = min(max(i + delta, 0), len(self._paths) - 1)
        if i == j:
            return
        self._paths[i], self._paths[j] = self._paths[j], self._paths[i]
        self._rebuild()

    # ------------------------------------------------------------ status
    def set_status(self, key: str, state: str, detail: str = "", report=None):
        row = self._rows.get(key)
        if row is not None:
            row.set_status(state, detail, report)

    def reset_statuses(self):
        for row in self._rows.values():
            row.reset()

    def set_enabled(self, enabled: bool):
        # Drops follow the buttons: during a run the list is what the worker
        # is measuring, and it should not change under it.
        self._accepts_files = enabled
        for button in self.control_buttons:
            button.configure(state="normal" if enabled else "disabled")
        for row in self._rows.values():
            row.set_enabled(enabled)

    def mention_drag_and_drop(self):
        """Say the pane takes drops - called only once one would work."""
        self.subtitle_label.configure(
            text=self._subtitle + " Files and folders can be dragged in.")

    # ------------------------------------------------------------ internals
    def _on_resize(self, event):
        """Keep the pane's explanatory line wrapping to the pane's width.

        Guarded on a real change: re-wrapping a label re-lays the pane, which
        fires <Configure> again, and an unguarded handler would oscillate.
        """
        width = max(220, event.width - 36)
        if abs(width - self._wrap_width) > 8:
            self._wrap_width = width
            self.subtitle_label.configure(wraplength=width)

    def _rebuild(self):
        """Re-lay the list, keeping the widgets that are still needed.

        Reordering re-grids existing rows rather than destroying and
        recreating them: destroyed widgets leave objects for the garbage
        collector, and a collection that happens on the analysis thread
        turns into cross-thread Tcl calls.
        """
        wanted = {str(p) for p in self._paths}
        for key in [k for k in self._rows if k not in wanted]:
            self._rows.pop(key).destroy()

        self.empty_label.grid_remove()
        for i, path in enumerate(self._paths):
            key = str(path)
            row = self._rows.get(key)
            if row is None:
                row = FileRow(self.list_frame, path, i + 1, self)
                self._rows[key] = row
            row.set_index(i + 1)
            row.grid(row=i, column=0, sticky="ew", pady=3, padx=3)
        if not self._paths:
            self.empty_label.grid()

        self.count_label.configure(
            text=f"{len(self._paths)} file{'s' if len(self._paths) != 1 else ''}")
        if self.on_change:
            self.on_change()


class QueuePane(FileListPane):
    """The album queue: ordered, and every finished row opens its report."""

    reorderable = True
    show_report = True

    def __init__(self, master, on_change=None):
        super().__init__(
            master,
            title="Album queue",
            subtitle="Tracks in playing order. Each one gets its own report; "
                     "the album summary compares them in sequence.",
            accent="#ffb454", on_change=on_change)
