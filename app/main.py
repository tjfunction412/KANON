"""KANON desktop shell (customtkinter).

    python -m app.main

Two panes: the album queue and your references. Analysis runs on a worker
thread; this module only pumps its message queue and moves labels around.

Imports here are deliberately thin. Loading the measurement stack costs about
three and a half seconds, almost all of it scipy.signal, and everything that
reaches it is imported after the window is on screen instead - see
_load_modules. Nothing in this module may import core, report or the sibling
view modules at module scope without undoing that.
"""

import importlib
import queue
import sys
from pathlib import Path
from tkinter import filedialog, messagebox

# Running the file directly (PyInstaller does exactly that) puts app/ on the
# path rather than the project root, so make the sibling packages importable.
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import customtkinter as ctk

from core import TOOL_NAME, TOOL_TAGLINE, TOOL_VERSION
from app import dnd
from app.fonts import font

POLL_MS = 120

# What the loading screen loads, in the order it loads it, with the words it
# shows while doing so. app.worker pulls in the whole measurement core;
# report.album pulls in matplotlib. Both are named rather than guessed at, so
# the status line is a statement of what is happening, not a decorative one.
LOADING_STEPS = (
    ("Loading the measurement core…", "app.worker"),
    ("Loading the report renderer…", "report.album"),
    ("Building the window…", "app.queue_view"),
)

TAGLINE = ("Measurements only. Every metric comes with a plain-English note "
           "explaining what it measures. Nothing here recommends a move.")


class KanonApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(f"{TOOL_NAME} {TOOL_VERSION}")
        self.geometry("1180x760")
        self.minsize(940, 620)
        self.configure(fg_color="#0f1216")

        self.worker = None
        self.out_dir = None
        self.album_report = None

        self._show_loading()
        self._load_modules()
        self._build_ui()

    # ------------------------------------------------------------ loading
    def _show_loading(self):
        """Get a window on screen before the slow imports start.

        Importing the measurement stack takes seconds, and a desktop launcher
        gives no feedback of its own while it happens - so without this the
        app looks like it did not start, and gets started again. And again.
        Placed rather than gridded: the real layout is built into the same
        window afterwards and should not have to work around this.
        """
        self._loading = ctk.CTkFrame(self, fg_color="transparent")
        self._loading.place(relx=0.5, rely=0.5, anchor="center")
        ctk.CTkLabel(self._loading, text=TOOL_NAME, text_color="#ffb454",
                     font=font(34, "bold")).pack()
        ctk.CTkLabel(self._loading, text=TOOL_TAGLINE, text_color="#6c7686",
                     font=font(13)).pack(pady=(2, 0))
        # Fixed width: the card is centred, and letting it shrink-wrap each
        # status line in turn would make it jump sideways on every step.
        self._loading_status = ctk.CTkLabel(
            self._loading, text="Starting…", text_color="#7c8798",
            font=font(12), width=320)
        self._loading_status.pack(pady=(20, 0))
        self.update()

    def _load_modules(self):
        """Import the slow half of the app, naming the part being waited on.

        Real steps rather than a timed bar: each one names the module it is
        actually blocked on, so a launch that stalls says where. Repainting
        with update_idletasks and not update() is deliberate - a click landing
        mid-load should not be queued up and acted on later.
        """
        # Agg before any import chain can reach a Tk backend: figures render on
        # the worker thread and pyplot's global registry is not thread-safe.
        import matplotlib
        matplotlib.use("Agg")

        for text, module in LOADING_STEPS:
            self._loading_status.configure(text=text)
            self.update_idletasks()
            importlib.import_module(module)

    def _build_ui(self):
        # Imported here, not at module scope: both reach the measurement core,
        # and the loading screen above exists precisely so that cost is paid
        # with a window already up.
        from app.queue_view import QueuePane
        from app.refs_view import RefsPane

        self._loading.destroy()
        self.grid_columnconfigure(0, weight=3)
        self.grid_columnconfigure(1, weight=2)
        self.grid_rowconfigure(1, weight=1)

        self._build_header()
        self.queue_pane = QueuePane(self, on_change=self._refresh_run_state)
        self.queue_pane.grid(row=1, column=0, sticky="nsew",
                             padx=(16, 8), pady=8)
        self.refs_pane = RefsPane(self, on_change=self._refresh_run_state)
        self.refs_pane.grid(row=1, column=1, sticky="nsew",
                            padx=(8, 16), pady=8)
        self._build_controls()
        self.drag_and_drop = self._enable_drag_and_drop()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._refresh_run_state()

    # ------------------------------------------------------------ layout
    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, columnspan=2, sticky="ew",
                    padx=16, pady=(14, 0))
        # Brand and descriptor sit side by side; the empty third column takes
        # the slack so they stay together on the left.
        header.grid_columnconfigure(2, weight=1)
        ctk.CTkLabel(header, text=TOOL_NAME, anchor="w",
                     font=ctk.CTkFont(size=22, weight="bold"),
                     text_color="#ffb454"
                     ).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(header, text=TOOL_TAGLINE, anchor="w",
                     text_color="#6c7686", font=ctk.CTkFont(size=11)
                     ).grid(row=0, column=1, sticky="sw", padx=(10, 0),
                            pady=(0, 3))
        ctk.CTkLabel(header, text=TAGLINE, anchor="w", text_color="#7c8798",
                     font=ctk.CTkFont(size=12), justify="left"
                     ).grid(row=1, column=0, columnspan=3, sticky="w",
                            pady=(2, 0))

    def _build_controls(self):
        bar = ctk.CTkFrame(self, fg_color="#12161c", corner_radius=10)
        bar.grid(row=2, column=0, columnspan=2, sticky="ew",
                 padx=16, pady=(4, 14))
        bar.grid_columnconfigure(3, weight=1)

        options = ctk.CTkFrame(bar, fg_color="transparent")
        options.grid(row=0, column=0, rowspan=2, sticky="w", padx=(14, 18),
                     pady=12)
        self.album_var = ctk.BooleanVar(value=True)
        self.json_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(options, text="Album summary page",
                        variable=self.album_var, font=ctk.CTkFont(size=12),
                        checkbox_width=18, checkbox_height=18
                        ).pack(anchor="w", pady=(0, 6))
        ctk.CTkCheckBox(options, text="Also write metrics JSON",
                        variable=self.json_var, font=ctk.CTkFont(size=12),
                        checkbox_width=18, checkbox_height=18
                        ).pack(anchor="w")

        location = ctk.CTkFrame(bar, fg_color="transparent")
        location.grid(row=0, column=1, rowspan=2, sticky="w", padx=(0, 18),
                      pady=12)
        self.out_button = ctk.CTkButton(
            location, text="Output folder…", width=132, height=28,
            fg_color="#242a33", hover_color="#2f3742",
            font=ctk.CTkFont(size=12), command=self._choose_out_dir)
        self.out_button.pack(anchor="w")
        self.out_label = ctk.CTkLabel(
            location, text="beside the source files", text_color="#6c7686",
            font=ctk.CTkFont(size=10), anchor="w")
        self.out_label.pack(anchor="w", pady=(4, 0))

        self.status_label = ctk.CTkLabel(
            bar, text="Add tracks to begin.", anchor="w",
            text_color="#9fb4c4", font=ctk.CTkFont(size=12))
        self.status_label.grid(row=0, column=3, sticky="ew", padx=(0, 18))
        self.progress = ctk.CTkProgressBar(bar, height=10,
                                           progress_color="#ffb454")
        self.progress.grid(row=1, column=3, sticky="ew", padx=(0, 18),
                           pady=(0, 4))
        self.progress.set(0)

        self.album_button = ctk.CTkButton(
            bar, text="Album report", width=118, height=34, state="disabled",
            fg_color="#2a3a45", hover_color="#35505f",
            command=self._open_album)
        self.album_button.grid(row=0, column=4, rowspan=2, padx=(0, 10))

        self.run_button = ctk.CTkButton(
            bar, text="Run analysis", width=148, height=40,
            fg_color="#ffb454", hover_color="#e0983c", text_color="#1a1206",
            font=ctk.CTkFont(size=14, weight="bold"), command=self._run)
        self.run_button.grid(row=0, column=5, rowspan=2, padx=(0, 14),
                             pady=12)

    def _enable_drag_and_drop(self):
        """Let files dragged in from the desktop land in either pane.

        Entirely optional (see app/dnd.py): without tkinterdnd2 installed
        this does nothing and the Add buttons remain the only way in, so the
        panes only advertise dropping once it is known to work.
        """
        if not dnd.enable(self):
            return False
        panes = [self.queue_pane, self.refs_pane]
        if not all(dnd.register(pane, pane.add_dropped) for pane in panes):
            return False
        for pane in panes:
            pane.mention_drag_and_drop()
        return True

    # ------------------------------------------------------------ actions
    def _choose_out_dir(self):
        folder = filedialog.askdirectory(title="Where should reports be written?")
        if folder:
            self.out_dir = Path(folder)
            self.out_label.configure(text=str(self.out_dir)[-42:])
        else:
            self.out_dir = None
            self.out_label.configure(text="beside the source files")

    def _refresh_run_state(self):
        if self.worker and self.worker.running:
            return
        count = len(self.queue_pane.paths())
        self.run_button.configure(state="normal" if count else "disabled")
        if count:
            refs = len(self.refs_pane.paths())
            self.status_label.configure(
                text=f"{count} track(s), {refs} reference(s) ready.")
        else:
            self.status_label.configure(text="Add tracks to begin.")

    def _run(self):
        # Already imported by the loading screen; this is a cached lookup.
        from app.worker import AnalysisWorker, Job, Options, REFERENCE, TRACK

        if self.worker and self.worker.running:
            self.worker.cancel()
            self.run_button.configure(text="Stopping…", state="disabled")
            return

        jobs = ([Job(p, REFERENCE) for p in self.refs_pane.paths()]
                + [Job(p, TRACK) for p in self.queue_pane.paths()])
        if not jobs:
            return

        self.queue_pane.reset_statuses()
        self.refs_pane.reset_statuses()
        self.album_report = None
        self.album_button.configure(state="disabled")
        self.progress.set(0)
        self._set_busy(True)

        options = Options(write_album=self.album_var.get(),
                          write_json=self.json_var.get(),
                          out_dir=self.out_dir)
        self.worker = AnalysisWorker(jobs=jobs, options=options).start()
        self.after(POLL_MS, self._poll)

    def _set_busy(self, busy: bool):
        self.queue_pane.set_enabled(not busy)
        self.refs_pane.set_enabled(not busy)
        self.run_button.configure(
            text="Stop" if busy else "Run analysis", state="normal",
            fg_color="#5a2f2f" if busy else "#ffb454",
            hover_color="#743a3a" if busy else "#e0983c",
            text_color="#f0dede" if busy else "#1a1206")

    # ------------------------------------------------------------ polling
    def _poll(self):
        # Hold a local reference: handling the "finished" message clears
        # self.worker, and the drain loop must not trip over that.
        worker = self.worker
        if worker is None:
            return
        self._drain(worker)
        if worker.running:
            self.after(POLL_MS, self._poll)
            return
        # The thread has exited; pick up anything it posted on its way out.
        self._drain(worker)
        if self.worker is worker:
            self._finish({"ok": 0, "failed": 0, "cancelled": True})

    def _drain(self, worker):
        try:
            while True:
                self._handle(worker.messages.get_nowait())
        except queue.Empty:
            pass

    def _handle(self, message):
        kind = message.get("type")
        if kind == "status":
            key = message["key"]
            for pane in (self.queue_pane, self.refs_pane):
                pane.set_status(key, message["state"],
                                message.get("detail", ""),
                                message.get("report"))
        elif kind == "overall":
            total = max(message.get("total", 1), 1)
            self.progress.set(min(message.get("done", 0) / total, 1.0))
        elif kind == "album":
            self.album_report = message["report"]
            self.album_button.configure(state="normal")
        elif kind == "log":
            self.status_label.configure(text=message.get("text", "")[:110])
        elif kind == "finished":
            self._finish(message)

    def _finish(self, message):
        self._set_busy(False)
        self.progress.set(0 if message.get("cancelled") else 1.0)
        if message.get("cancelled"):
            text = "Stopped. Finished reports were kept."
        else:
            failed = message.get("failed", 0)
            text = f"Done. {message.get('ok', 0)} file(s) measured."
            if failed:
                text += f"  {failed} could not be read."
        self.status_label.configure(text=text)
        self.worker = None

    # ------------------------------------------------------------ misc
    def _open_album(self):
        if self.album_report:
            from app.queue_view import open_in_browser
            open_in_browser(self.album_report)

    def _on_close(self):
        if self.worker and self.worker.running:
            if not messagebox.askokcancel(
                    "Analysis running",
                    "An analysis is still running. Close anyway?"):
                return
            self.worker.cancel()
        self.destroy()


def run_selftest(out_dir: Path) -> int:
    """Measure a generated file and write a report, then exit.

    This is how the packaged .exe gets verified. A windowed PyInstaller build
    has no console, so the result goes to a file: if numpy, scipy, soundfile,
    pyloudnorm or matplotlib failed to make it into the bundle, the exception
    lands in selftest.txt instead of vanishing into a silent crash.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    result = out_dir / "selftest.txt"
    try:
        import numpy as np
        import soundfile as sf
        from core.analyze import analyze
        from report.album import render_album_report
        from report.render import render_track_report

        sr = 44100
        rng = np.random.default_rng(4)
        x = np.convolve(rng.normal(0, 1, sr * 5), np.ones(32) / 32, mode="same")
        x = x / np.max(np.abs(x)) * 0.4
        wav = out_dir / "selftest_tone.wav"
        sf.write(str(wav), np.column_stack([x, np.roll(x, 11) * 0.9]), sr,
                 subtype="PCM_24")

        metrics = analyze(wav)
        page = render_track_report(metrics, [], out_dir / "selftest__report.html")
        render_album_report([metrics], [], out_dir / "selftest__album.html",
                            title="selftest")
        lines = [
            "ok",
            f"lufs_integrated {metrics['headline']['lufs_integrated']}",
            f"true_peak_dbtp {metrics['headline']['true_peak_dbtp']}",
            f"tilt {metrics['headline']['tilt_db_per_octave']}",
            f"report_bytes {len(page)}",
            f"plots {page.count('data:image/png;base64,')}",
            # Reported rather than exercised: loading tkdnd needs a real Tk
            # window, and this runs on build machines that may not have one.
            f"dragdrop {dnd.status()}",
        ]
        result.write_text("\n".join(lines), encoding="utf-8")
        return 0
    except Exception:
        import traceback
        result.write_text("FAILED\n" + traceback.format_exc(), encoding="utf-8")
        return 1


def main():
    if "--selftest" in sys.argv:
        index = sys.argv.index("--selftest")
        target = (sys.argv[index + 1] if len(sys.argv) > index + 1
                  else Path.cwd() / "selftest")
        raise SystemExit(run_selftest(Path(target)))
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("dark-blue")
    KanonApp().mainloop()


if __name__ == "__main__":
    main()
