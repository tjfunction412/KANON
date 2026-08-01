"""GUI smoke test: drive the real window without touching the mouse.

Builds short synthetic files, puts them in the two panes, presses Run, and
pumps the Tk event loop until the worker finishes - which is also the check
that the mainloop stays responsive while analysis runs::

    python tests/test_gui_smoke.py

Needs a desktop session (it really does open a window, briefly).
"""

import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SR = 44100
TIMEOUT_S = 180
FAILURES = []


def check(name, condition, detail=""):
    print(f"  [{'ok  ' if condition else 'FAIL'}] {name}"
          f"{'  ' + detail if detail else ''}")
    if not condition:
        FAILURES.append(name)


def make_wav(path: Path, seconds=6.0, gain=0.3, seed=0):
    rng = np.random.default_rng(seed)
    n = int(SR * seconds)
    x = rng.normal(0, 1, n)
    x = np.convolve(x, np.ones(24) / 24, mode="same")
    x = x / np.max(np.abs(x)) * gain
    x[: n // 3] *= 0.3
    sf.write(str(path), np.column_stack([x, np.roll(x, 7) * 0.95]), SR,
             subtype="PCM_24")
    return path


def check_thin_imports():
    """app.main must stay cheap to import.

    The loading screen only buys anything because getting a window on screen
    costs a tkinter import and nothing else; one stray module-scope import of
    core, report or a view module puts the four-second wait back in front of
    a blank desktop. Checked in a fresh interpreter, since this one has
    already imported the lot.
    """
    heavy = ("scipy", "matplotlib", "numpy", "soundfile", "pyloudnorm")
    code = ("import app.main, sys;"
            f"print(' '.join(m for m in {heavy!r} if m in sys.modules))")
    found = subprocess.run([sys.executable, "-c", code], cwd=ROOT,
                           capture_output=True, text=True).stdout.strip()
    check("  importing app.main does not load the measurement stack",
          not found, found or "nothing heavy imported")


def main():
    import customtkinter as ctk
    from app.main import KanonApp

    check_thin_imports()

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        tracks = [make_wav(tmp / f"{i + 1:02d} track.wav", gain=0.2 + 0.1 * i,
                           seed=i) for i in range(2)]
        ref = make_wav(tmp / "reference.wav", gain=0.25, seed=9)

        ctk.set_appearance_mode("dark")
        app = KanonApp()
        app.update()
        check("  window built", app.winfo_exists() == 1)

        app.queue_pane.add_paths(tracks)
        app.refs_pane.add_paths([ref])
        app.update()
        check("  queue holds both tracks in order",
              [p.name for p in app.queue_pane.paths()]
              == [p.name for p in tracks])
        check("  references pane separate",
              [p.name for p in app.refs_pane.paths()] == ["reference.wav"])

        # Reordering is what makes the album sequence meaningful.
        from app.fonts import _FONTS
        fonts_before = len(_FONTS)
        row_before = app.queue_pane._rows[str(tracks[1])]
        app.queue_pane.move(tracks[1], -1)
        app.update()
        check("  rows can be reordered",
              app.queue_pane.paths()[0].name == tracks[1].name)
        # Regression guard: rows used to be destroyed and rebuilt on every
        # move, and collecting the orphaned CTkFont objects on the analysis
        # thread stalled rendering for tens of seconds per run.
        check("  reordering reuses row widgets",
              app.queue_pane._rows[str(tracks[1])] is row_before)
        check("  fonts are shared, not per row", len(_FONTS) == fonts_before,
              f"{fonts_before} -> {len(_FONTS)}")
        app.queue_pane.move(tracks[1], 1)
        app.update()

        app._run()
        started = time.time()
        ticks = 0
        while app.worker is not None and time.time() - started < TIMEOUT_S:
            app.update()
            ticks += 1
            time.sleep(0.01)

        elapsed = time.time() - started
        check("  worker finished", app.worker is None, f"{elapsed:.1f}s")
        check("  analysis was not stalled by the GUI thread", elapsed < 20,
              f"{elapsed:.1f}s for 3 short files")
        check("  mainloop kept running during analysis", ticks > 50,
              f"{ticks} event-loop turns")

        reports = [t.with_name(t.stem + "__report.html") for t in tracks]
        check("  per-track reports written",
              all(r.exists() and r.stat().st_size > 20000 for r in reports),
              ", ".join(f"{r.name} {r.stat().st_size // 1024}kB"
                        for r in reports if r.exists()))
        album = tmp / f"{tmp.name}__album.html"
        check("  album summary written",
              album.exists() and album.stat().st_size > 20000)
        check("  album button enabled",
              str(app.album_button.cget("state")) == "normal")

        rows = app.queue_pane._rows
        states = [row.status_label.cget("text") for row in rows.values()]
        check("  rows report their own status", all(s for s in states),
              str(states))
        check("  report buttons enabled",
              all(str(r.report_button.cget("state")) == "normal"
                  for r in rows.values()))
        check("  status line reports completion",
              "Done" in app.status_label.cget("text"),
              app.status_label.cget("text"))

        # Drag-and-drop, driven through the handler a real drop calls: there
        # is no way to ask the window manager for a drag from a test. What is
        # not covered here is tkdnd itself delivering the event.
        from app import dnd
        print(f"  [info] drag-and-drop "
              f"{'active' if app.drag_and_drop else 'inactive'}: {dnd.status()}")

        dropped = tmp / "dropped"
        dropped.mkdir()
        second = make_wav(dropped / "02 second.wav", seconds=1.0, seed=3)
        first = make_wav(dropped / "01 first.wav", seconds=1.0, seed=4)
        (dropped / "sleeve notes.txt").write_text("not audio", encoding="utf-8")

        fonts_before = len(_FONTS)
        # tkdnd hands over a Tcl list; a path with spaces in it arrives braced.
        payload = app.tk.call("list", str(second), str(first))
        dnd.drop(app.queue_pane, payload, app.queue_pane.add_dropped)
        app.update()
        check("  dropped files land in the queue, in track order",
              [p.name for p in app.queue_pane.paths()[-2:]]
              == [first.name, second.name],
              ", ".join(p.name for p in app.queue_pane.paths()))
        # Same trap as the reorder guard above: rows built for dropped files
        # must not mint fonts for the collector to finalise mid-analysis.
        check("  a drop makes no new fonts", len(_FONTS) == fonts_before,
              f"{fonts_before} -> {len(_FONTS)}")
        check("  dropping a file already in the pane adds nothing",
              app.queue_pane.add_dropped([first]) == 0)
        check("  non-audio drops are ignored",
              app.queue_pane.add_dropped([dropped / "sleeve notes.txt"]) == 0)

        dnd.drop(app.refs_pane, app.tk.call("list", str(dropped)),
                 app.refs_pane.add_dropped)
        app.update()
        check("  a dropped folder adds its audio to the pane it landed on",
              [p.name for p in app.refs_pane.paths()]
              == ["reference.wav", first.name, second.name],
              ", ".join(p.name for p in app.refs_pane.paths()))

        third = make_wav(dropped / "03 third.wav", seconds=1.0, seed=5)
        app.queue_pane.set_enabled(False)
        check("  drops are refused while an analysis is running",
              app.queue_pane.add_dropped([third]) == 0)
        app.queue_pane.set_enabled(True)
        check("  and accepted again once it is over",
              app.queue_pane.add_dropped([third]) == 1)

        app.destroy()

    print()
    if FAILURES:
        print(f"{len(FAILURES)} check(s) failed:")
        for f in FAILURES:
            print(f"  - {f.strip()}")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
