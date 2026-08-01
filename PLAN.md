# mastering-suite — V1 Build Plan

New silo, scoped 2026-06-11 in the lets-make-dnb writing room. This project is
independent: its own folder, its own mandate. Cross-silo contact via @postit
(post-it-village protocol).

## Mission

A lightweight Windows desktop app that analyzes tracks and produces
measurement reports to **inform** a mastering chain. Built for a mentee
mastering engineer working an **album of live-instrument pop-folk/rock
(Nashville-style)** material.

**Measurements only — no recommendations.** The report states facts and
deltas; the human (or a qualified pro/LLM they consult) decides what to do.
Every metric carries a one-line plain-English "what this measures / why it
matters" teaching note — the mentorship layer.

**Reference-relative from day one.** Users load their own reference tracks;
reports show deltas against them. Single-ruler discipline applies (lesson
inherited from the sibling studio): compare only readings produced by THIS
tool; never mix in absolute figures from other analyzers.

## Non-goals (V1)

- No mastering-chain recommendations, no auto-EQ curves, no "fix" buttons
- No DAW integration, no realtime/streaming analysis
- No macOS/Linux builds (WIN only)
- No genre-specific rhythm analysis (tempo, onset epoching, duck/bloom —
  that stays in the DnB studio's instrument)

## Source material to port

`D:\CLAUDELAB\lets-make-dnb\tools\recovery_analysis.py` is the proven core:
band-splitting (butter SOS), 5 ms RMS envelopes, percentile depth metrics,
low-end mono correlation, Welch band energies, matched-scale spectrograms,
pyloudnorm LUFS. Port the math, strip the genre opinions (drop-window
detection, onset epoching, duck/bloom, tempo). Keep the envelope-depth
metric — temporal depth is a differentiator no free tool reports.

## Metric set

### Loudness
- Integrated LUFS, max short-term (3 s), max momentary (400 ms), LRA (BS.1770 gating)
- **Macro-dynamics curve**: short-term loudness over time, plotted — shows the
  verse/chorus arc. Folk/pop lives or dies on this and new engineers crush it.
- PLR (true peak minus integrated), PSR (true peak minus max short-term)

### Peaks & integrity
- Sample peak and **true peak** (>=4x oversampled, per channel)
- Clipping detection (consecutive full-scale samples), DC offset
- **Noise floor estimate**: RMS + spectrum of the quietest percentile windows
- **Hum detection**: narrowband energy at 50/60 Hz and harmonics (120/180/240)
  vs neighboring bins — live-tracked material's classic disease

### Spectral (the multiband core — biggest need per TJ)
Fixed band set (mastering-oriented, not the DnB bands):
  sub 20-60 | low 60-150 | lowmid 150-400 ("mud" window) | mid 400-2k |
  presence 2k-5k ("harshness" window) | high 5k-10k (sibilance lives here) |
  air 10k-20k
- Per-band: energy rel total, crest factor, temporal envelope depth (p95-p5
  and p99-p1), stereo width (S/M energy ratio), L/R correlation
- Long-term average spectrum (1/6-octave smoothed) overlaid on reference LTAS
- Spectral tilt (dB/octave fit)
- **Sibilance metric**: short-term 5-10k peaks vs track average (de-ess intel)

### Stereo
- Overall correlation, low-band (<150 Hz) correlation
- Width by band (see above); mono-fold level delta (what dies in mono)
- Per-band correlation matters extra here: multi-mic'd live sources
  (drum kits, acoustic guitar pairs) hide phase smear in the low-mids

### Album mode (the queue's real purpose)
- Per-track full reports PLUS an album summary page:
  every track x every headline metric in one table, with deltas between
  ADJACENT tracks in sequence and vs album median (LUFS, tilt, width, depth,
  true peak). Flags nothing; states deltas. Sequencing consistency is the
  product's quiet killer feature.

## Architecture

```
mastering-suite/
  core/        # pure measurement functions: wav in -> dict out. No UI imports.
    audio.py       # load/resample/mono-fold helpers (soundfile)
    loudness.py    # LUFS/LRA/PLR/PSR/macro curve (pyloudnorm + own gating)
    peaks.py       # true peak, clip, DC, noise floor, hum
    spectral.py    # bands, LTAS, tilt, per-band depth/crest/width/corr
    analyze.py     # orchestrates: analyze(path) -> metrics dict (JSON-able)
  report/
    render.py      # metrics dict(s) -> self-contained HTML (inline CSS/plots)
    teaching.py    # metric -> one-line explanation strings
    album.py       # cross-track summary page
  app/
    main.py        # customtkinter shell
    queue_view.py  # album queue list w/ status (pending/analyzing/done/open)
    refs_view.py   # separate references list
    worker.py      # analysis on worker thread; progress via queue.Queue
  build/
    build.ps1      # PyInstaller invocation + smoke-test notes
  PLAN.md
```

## GUI spec (customtkinter 5.2.2 — confirmed installed)

- Window: two list panes (Queue | References), add/remove buttons per pane,
  Run button, per-row status, per-row "Report" button when done
- Analysis runs on a worker thread (never the Tk mainloop); progress posted
  through queue.Queue, GUI polls with .after()
- Reports written next to source files (<track>__report.html + album summary
  <folder>__album.html); "Report" button opens in default browser
- No drag-drop in V1 (tkinterdnd2 is a V2 nicety); file dialogs are fine

## Packaging (WIN)

- `pip install pyinstaller` (NOT yet installed on this machine; everything
  else confirmed: numpy/scipy/soundfile/pyloudnorm/matplotlib/customtkinter)
- matplotlib forced to Agg backend before any import chain reaches Tk
- librosa is deliberately NOT a dependency — keeps the build lean
- Prefer --onedir (onefile unpacks to temp each launch = slow start)
- customtkinter needs its theme assets collected (--collect-data customtkinter)
- Smoke-test the built exe on a machine without Python before handing over

## Milestones

1. `core/` ported + new metrics, CLI entry (`python -m core.analyze file.wav`)
   printing the JSON — testable without any UI
2. `report/` per-track HTML with plots (LTAS overlay, macro-dynamics curve,
   band table) + teaching notes
3. Album summary page
4. customtkinter shell with queue/refs/worker
5. PyInstaller build + smoke test

Each milestone independently testable; stop-and-ship possible after any of
2-5. Reference WAVs for dev testing: any of the user's own files; the DnB
studio's references at D:\CLAUDELAB\lets-make-dnb\references\ work for
pipeline testing (genre mismatch irrelevant to correctness).

## ADDENDUM (2026-06-11, mid-build): end user is on macOS

The mentee runs a Mac. This changes DELIVERY, not code:

- **Code must stay 100% cross-platform** (it already should be): pathlib for
  all paths, no backslash literals, no Windows-only APIs (winreg, os.startfile
  → use webbrowser.open for reports), UTF-8 encoding explicit on file I/O.
- The PyInstaller WIN build (milestone 5) remains for TJ's own use, but the
  primary delivery is now **run-from-source on macOS**: ship requirements.txt
  and a README setup section (note: Homebrew Python needs `brew install
  python-tk`; python.org installer bundles Tcl).
- Optional milestone 6: GitHub Actions workflow with a macOS runner producing
  a PyInstaller .app artifact (plus the Windows exe from a windows runner).
  Unsigned app note: first launch via right-click Open (Gatekeeper).

## Acceptance (V1 done means)

- Analyze a 45-min album (10-12 tracks) + 3 refs without freezing the GUI
- Every metric in this plan present in per-track HTML with teaching note
- Album summary with adjacent-track deltas
- Built .exe runs on a clean Windows machine
- Zero recommendations anywhere in the output

## ADDENDUM 2 (2026-08-01, at v1.1.0): two non-goals above are now false

This document is the V1 scoping record and is kept as written. Two of its
constraints have since been lifted, so read them as history, not as current
scope:

- **"No macOS/Linux builds (WIN only)"** (Non-goals) — superseded by the
  optional milestone 6 in ADDENDUM 1, which shipped. GitHub Actions builds
  Windows x64, Apple silicon and Intel macOS bundles on every push, and all
  three attach to releases. Linux is still not built.
- **"No drag-drop in V1 (tkinterdnd2 is a V2 nicety)"** (GUI spec) — shipped
  in v1.1.0. Files and folders drop onto either pane; `app/dnd.py` imports
  tkinterdnd2 defensively, so the dependency stays optional and the app is
  unchanged without it.

Current behaviour lives in README.md; build-time decisions and their reasons
live in BUILD-NOTES.md (drag-and-drop is §7). Neither is superseded by this
plan.
