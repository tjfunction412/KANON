# KANON — build notes

What actually happened between PLAN.md and the code, written for the scoping
room. V1, built 2026-07-26/27 on Windows 10 / Python 3.14.3.

**Read this first:** I read PLAN.md at the start of the build, when it was 146
lines. The macOS addendum (lines 139–152) was added mid-build and I did not
see it until it was pointed out. Two of its code-level requirements were
therefore missed and have now been fixed — see
[Addendum conformance](#addendum-conformance). Nothing else in it was
violated, but that section is the one to check hardest.

---

## 1. Metrics: plan vs built

**Every metric in the plan's metric set is implemented.** Nothing was dropped.

### Yes, clipping detection is in there

It is in `core/peaks.py` (`_clip_stats`), and it does exactly what the plan
asked: runs of consecutive samples at or above full scale, with the run-length
threshold at 3 samples. It reports run count, total clipped samples, the
longest run in samples and milliseconds, and a per-channel breakdown.

The word "clipping" is absent from the rendered report because I labelled the
rows **"Full-scale runs"** and **"Longest full-scale run"**. Two reasons:

1. "Clipped" is a verdict as much as a measurement — it implies something went
   wrong. "17 samples in a row sat at full scale" is the measurement; whether
   that is damage or a deliberate limiter ceiling is the engineer's call. The
   teaching note (`teaching.py`, key `clipping`) explains the concept in full
   and does use the word.
2. On the 17mm reference specifically, the count is enormous (20,833 runs)
   because **that MP3 decodes above 0 dBFS** — sample peak +3.25 dBFS. Lossy
   encoding of an already-flat-topped master overshoots on decode. The reading
   is correct; it is measuring a clipped master through a lossy codec.

If the room prefers the literal word in the row label, it is a one-line change
in `report/render.py`. I lean toward keeping the neutral label.

### Metrics added beyond the plan

Cheap to compute once the machinery existed, and each one answers a question
the planned set raised but did not close:

| Metric | Why |
|---|---|
| Band **presence fraction** | Fallout from the presence gate (§3). Makes "this band sits out for 15% of the record" visible instead of hidden inside depth. |
| Broadband crest factor + envelope depth | The plan had crest/depth per band but not for the whole mix. |
| Min short-term, short-term p10/p95 | LRA is a single spread; these show which end it came from. |
| Between-sample excess (true − sample peak) | The number that tells you how much of the true peak is invisible on a waveform display. |
| Noise-floor spectral shape (4 broad bands) | The plan asked for "RMS + spectrum"; this is the spectrum, summarised. |
| Sibilance bursts/min, and 5–10 kHz relative to the mix | Absolute band peaks alone read loud choruses as sibilance. |
| Low-band width, mid/side RMS, mono-fold LUFS pair | Supporting numbers for the mono-fold delta. |
| Tilt fit R² | A single dB/oct slope is meaningless if the curve is humped; this says how much to trust it. |
| Album spread row | Median alone does not show whether the record is tight or scattered. |

---

## 2. Things I added that were not in the plan

- **Queue reorder arrows (▲▼).** Adjacent-track deltas are the album page's
  reason to exist, and file-dialog order is alphabetical, not the running
  order. Without reordering the headline feature measures the wrong gaps.
- **`cli.py` at the project root.** The plan only specified
  `python -m core.analyze` (JSON). Milestones 2 and 3 needed to be testable
  before the GUI existed, and it is now also the fallback path if Tk is
  missing on the Mac. `core` stays pure — `cli.py` sits above it and imports
  both `core` and `report`.
- **Stop button.** The Run button becomes Stop during a run. An album pass is
  minutes long; cancellation is checked between files and inside the
  per-file progress callback, so it stops within a step, not a track. Reports
  already written are kept.
- **"Also write metrics JSON" checkbox** (off by default). The JSON is the
  machine-readable form of everything on the page — useful for diffing a
  remaster against an earlier pass later.
- **Output folder picker.** Reports default to sitting beside the sources as
  planned, but that fails on read-only or shared source folders. It is also
  how I kept every test run out of `lets-make-dnb` (verified: nothing was
  written there).
- **`--selftest` mode in `app/main.py`.** A windowed PyInstaller build has no
  console, so a missing DLL is a window that never appears. `--selftest`
  measures a generated file, renders a report, and writes the result (or the
  traceback) to a text file. `build.ps1` runs it and fails the build on it.
- **`tests/` with three suites.** The plan said each milestone should be
  independently testable but not how. `selftest.py` (synthetic signals with
  known answers + a cross-check against pyloudnorm), `test_reports.py` (HTML
  structure, self-containment, and the no-recommendations rule), and
  `test_gui_smoke.py` (drives the real window end to end).
- **The no-recommendations rule is enforced, not just intended.**
  `teaching.py` holds a `BANNED_PHRASES` list; `test_reports.py` strips the
  disclaimer banner and footer, then fails if any advice-shaped phrase
  survives anywhere in the rendered pages.

---

## 3. Where I changed the plan's method, and why

Four measurement decisions differ from a literal reading of PLAN.md. All are
commented at their definition sites.

**a. K-weighting is taken from pyloudnorm, not from the BS.1770 prototype.**
pyloudnorm designs its head-effect shelf at 1500 Hz / +4.0 dB; the standard's
analog prototype is 1681.97 Hz / +3.9998 dB. They disagree by ~0.2 LU on tonal
material. The plan says LUFS comes from pyloudnorm, but the short-term,
momentary, LRA and PSR series are computed here (calling a meter per 100 ms
window would be thousands of redundant filter passes). Deriving our filter
from pyloudnorm's own `Meter` means PLR and PSR are weighted identically to
the integrated value they are subtracted from. Single-ruler discipline applied
inside the tool, not just against other tools. Our gated integrated value now
matches pyloudnorm's to 0.00 LU on real material (checked in `selftest.py`).

**b. Band envelope windows are cycle-aware, not a fixed 5 ms.** The ported
core used a 5 ms RMS envelope. 5 ms is shorter than one cycle of a 25 Hz wave,
so on the sub band that envelope tracks the waveform's phase, not its level —
p5 lands on zero crossings. Bands now use ~2 cycles of their own bottom edge
(100 ms sub → 10 ms air), hop still 5 ms, window centred. The window is
printed per band in the report.

**c. Two gates on envelope statistics.** Raw percentile depth over a whole
file measures the arrangement, not the sound:

- *Activity gate* — frames within 40 dB of the track's own p95 count as
  playing. Without it, leading silence and fade tails became "dynamics"
  (sub depth read 74 dB on a real track).
- *Band presence gate* — a band more than 40 dB below its own loud level
  counts as **absent**, not quiet. Without it, a breakdown with no bass in it
  put 60+ dB into "sub dynamics". Presence fraction is reported separately so
  absence is stated rather than folded into depth.

After both, band depths land in a musical 15–37 dB range across real material.

**d. True peak runs at 4x, not 8x.** I first used ≥192 kHz (8x at 44.1). The
plan says ≥4x, BS.1770 says ≥4x at 44.1/48 kHz, and 8x doubled the cost of the
most expensive stage. 4x at 44.1/48, 2x at 88.2/96.

### Known cost of decision (c)

**`depth_p99_minus_p1_db` is bounded by the 40 dB presence gate** and
saturates near 40 for dense material, so it discriminates poorly between
tracks. `p95_minus_p5` is unaffected and is what the album table uses. The
plan asked for both, so both are reported, but a reviewer should know the p99
figure carries less information than it looks like it does. Any hard gate
truncates the low percentile — this is inherent, not a bug to fix.

---

## 4. Architecture as built

The planned `core/` → `report/` → `app/` split holds exactly, with a strict
one-way import rule (`core` imports nothing local; `report` imports `core`;
`app` imports both; nothing imports `app`). Two additions and one wrinkle:

```
core/      as planned (audio, loudness, peaks, spectral, analyze)
report/    as planned + plots.py   <- figure builders, shared by render.py
                                      and album.py; keeping them in render.py
                                      would have made album.py import it
app/       as planned (main, queue_view, refs_view, worker)
cli.py     NEW, project root — analyse + render without the GUI
tests/     NEW — three suites
```

**Wrinkle worth knowing:** the plan implies `queue_view.py` and `refs_view.py`
are peer modules. In practice they share almost everything, so the generic
`FileListPane` and `FileRow` live in `queue_view.py` and `refs_view.py` is 25
lines subclassing it with `reorderable = False` and `show_report = False`.
If that inversion bothers anyone, the base class should move to a third module.

---

## 5. Known gaps and rough edges

- **The clean-machine .exe test has not been run.** The build passes its own
  self-test and the GUI launches, but this machine has Python installed. The
  plan's acceptance line "built .exe runs on a clean Windows machine" is still
  open. (Lower priority now that macOS is the primary delivery.)
- **No macOS `.app` bundle.** `build/build.ps1` is Windows-only by design.
  That is the planned Actions matrix job (optional milestone 6).
- **References get no report page of their own.** They are measured with the
  same ruler and appear as deltas and LTAS overlays in every track report, but
  there is no `reference__report.html`. The plan scoped reports to tracks +
  album; easy to add if wanted.
- **"Noise floor" on a dense master is really "quietest-window level".** On a
  loud limited track it reads about −26 dBFS, because there is no silence in
  the file to measure. The label and teaching note say what it is, but nobody
  should read it as an equipment noise figure.
- **Hum detection needs quiet windows.** It uses the quietest 5% when they
  exist and the whole track otherwise; the report states which basis was used.
  On a wall-to-wall dense track the reading is much less reliable, because
  bass guitar and kick live in those same bins.
- **Gate thresholds (40 dB, both gates) are constants**, not user-settable.
  They are stated in the report. Changing them changes the ruler.
- **Analysis is single-threaded across tracks** (~12 s per 4-minute track;
  4 tracks + 3 refs measured in 88 s). Deliberate: bounded memory, legible
  progress. Parallelising across files is the obvious speed-up if wanted.
- **Reports are ~250 kB each** because plots are inlined as base64 PNGs. That
  is the price of a genuinely self-contained file.
- **The album summary filename comes from the source folder name**, even when
  `--out-dir` points elsewhere.
- **Drag-and-drop is in, but no real drag has been performed on either
  platform.** PLAN.md line 112 made it a V1 non-goal; it was asked for
  afterwards and is now built. Everything up to the point where the
  operating system hands the drop to Tk is exercised by a test; that last
  step is the untested one. See §7.

---

## 6. Environment notes

Things that cost real time, so they do not cost it twice:

- **CustomTkinter fonts + worker threads = a 10x stall.** `CTkFont` is a
  `tkinter.font.Font`, and `Font.__del__` calls into Tcl. Destroying and
  rebuilding rows (which the queue did on every reorder) leaves orphaned font
  objects; whichever thread runs the collector makes that Tcl call, and from
  the analysis thread it blocks about a second each time. Symptom: analysis
  took 38 s instead of 3.4 s, but *only after the user reordered a row*. Fixed
  by sharing font objects and re-gridding rows instead of recreating them.
  There is a regression guard in `test_gui_smoke.py`. **This is a general
  CustomTkinter-plus-worker-thread trap and applies equally on macOS.**
- **matplotlib is Agg-only and driven through `Figure`/`FigureCanvasAgg`, not
  pyplot.** Figures render on the worker thread and pyplot's global figure
  registry is not thread-safe. Do not "simplify" this to `plt.subplots`.
- **PyInstaller pulled in torch and pyarrow** — 619 MB. Neither is imported at
  runtime (verified); PyInstaller's static analysis follows optional
  `try: import <big thing>` branches inside numpy/scipy/fontTools and picks up
  whatever is installed on the build machine. An explicit exclude list took it
  to 163 MB. The exe self-test is what proves the list is safe.
- **Windows PowerShell 5.1 wraps native-exe stderr in ErrorRecords**, so with
  `$ErrorActionPreference = "Stop"` PyInstaller's ordinary INFO logging killed
  the build script. `build.ps1` routes native calls through an `Invoke-Native`
  helper that judges success by exit code alone.
- **Python 3.14 / numpy 2.4:** `np.trapezoid`, not `np.trapz`. `pyloudnorm`
  exposes no `__version__`. Everything else in the stack was fine on 3.14.
- **soundfile 0.14 / libsndfile 1.2.2 reads MP3 directly** — no ffmpeg needed.
- **MP3s can decode above 0 dBFS.** Expect positive dBFS sample peaks on
  loud lossy references; that is the file, not the meter.
- **Launch is import-bound, not bootloader-bound.** The packaged app took
  4.4 s to put a window up, and almost all of it was Python imports:
  `app.worker` alone is 3.5 s (2.9 s of that is `scipy.signal`), matplotlib
  another 0.85 s. An `--onedir` build does not unpack anything, so the
  bootloader is not the problem and making the bundle smaller would not have
  helped. A painted CTk window costs 1.1 s on its own, so the fix was to show
  one first and import behind it — 4.4 s to 0.96 s before anything appears.
  **The total is unchanged**; only the blank period is. `app/main.py` now
  keeps its module-scope imports to tkinter-level things, and
  `test_gui_smoke.py` fails if that slips.
- **PyInstaller's `--splash` is not supported on macOS**, which is why the
  loading screen is an ordinary Tk one built inside the app rather than the
  bootloader's. The bootloader version would have covered the pre-Python
  phase too, but only on the platform that needed it least.
- All file I/O passes `encoding="utf-8"` explicitly.

---

## 7. Drag-and-drop (added after V1)

Dropping files or folders from Explorer or Finder onto either pane does
exactly what the Add buttons do. It rests on `tkinterdnd2`, which wraps the
`tkdnd` Tcl extension, and it is **optional in the strict sense**: `app/dnd.py`
imports it inside a `try`, every function in that module returns a bool
instead of raising, and with the package absent the app starts and behaves
precisely as it did before — the panes do not even mention dropping, because
they only advertise it once a load has actually succeeded.

**Getting it onto a CustomTkinter root.** tkinterdnd2 normally wants
`TkinterDnD.Tk()` as the root window, and this app's root is a `ctk.CTk`.
Nothing is subclassed or replaced: the wrapper's per-widget methods
(`drop_target_register`, `dnd_bind`) are attached to `tkinter.BaseWidget` when
the module is imported, so the only missing piece is loading the Tcl package
into the interpreter the root already owns. `TkinterDnD.require(root)` — added
in the 0.6 series precisely for frameworks that manage their own root — does
that in one call, with `_require` as the fallback on older installs.

**Only the two panes are registered**, not their rows or scrolling lists.
tkdnd resolves a drop by walking from the widget under the pointer up to the
nearest registered ancestor (`tkdnd_generic.tcl`,
`generic::FindWindowWithCommonTypes`), so the whole pane is live including
rows created later. Verified rather than assumed: driving
`::tkdnd::olednd::HandleDrop` against the scroll canvas — a widget that is
*not* itself a target — lands the file in the queue pane and returns `copy`.

**Packaging.** `--collect-all tkinterdnd2`, not `--collect-data`:
`collect_data_files` skips shared libraries by design, and each platform
folder holds a loadable `.dll`/`.dylib` beside its `.tcl` files. tkinterdnd2
locates that folder relative to its own `__file__`, which is where
`--collect-all` puts it. The 0.6.2 wheel ships `osx-arm64` and `osx-x64`, so
both Mac builds and the Rosetta Intel build are covered. The failure mode
worth guarding is a bundle that collected the Python module but not the
libraries — it imports cleanly and then silently never fires a drop — so
`--selftest` now prints a `dragdrop` line stating which libraries came along,
and both build scripts fail the build if tkinterdnd2 went in and its Tcl
library did not. That check runs in CI on Windows and macOS. Cost: the
Windows build goes from 163 MB to 165.3 MB, all of it tkdnd for platforms
that build will never run on — trimming to one platform folder is possible
and not worth the fragility.

**What is tested and what is not.** `test_gui_smoke.py` calls `dnd.drop()`
with a synthetic Tcl payload, which covers payload splitting (braced paths
with spaces), folder expansion, extension filtering, de-duplication, ordering,
the shared-font guard from §6, and the refusal of drops while an analysis is
running. The `HandleDrop` experiment above covers tkdnd's own dispatch. What
neither covers is the operating system delivering the drop to Tk in the first
place: **no actual mouse drag has been performed on Windows or macOS**, and
the packaged builds have only been checked for the presence of the libraries,
not for a working drag. That is the thing to try first on the Mac.

If it turns out not to work from a packaged build, the fallback position is
run-from-source only — nothing else depends on it, and removing
`--collect-all tkinterdnd2` is the whole retreat.

---

## Addendum conformance

Checked against PLAN.md lines 139–152 after the fact.

| Requirement | State |
|---|---|
| pathlib everywhere, no backslash literals | Already true; verified by grep across `core/`, `report/`, `app/`. |
| No Windows-only APIs | **Was violated.** `open_in_browser` used `os.startfile` on win32. Now a plain `webbrowser.open(path.as_uri())` on all platforms, exactly as the addendum specifies. |
| UTF-8 explicit on file I/O | Already true. |
| requirements.txt + README setup section | requirements.txt existed; **the macOS setup section was missing** and has been added, including `brew install python-tk` and the `python3 -m tkinter` check. |
| Windows exe stays for TJ | Unchanged, builds as `KANON.exe`. |
| Milestone 6 (Actions matrix) | Not started — noted as follow-up. |

### For the portability audit

Places I know are Windows-shaped or worth a second pair of eyes:

1. **`build/build.ps1`** — PowerShell, `.exe` paths, `Start-Process`. Windows
   only, by design. A macOS build needs its own invocation (`--windowed` on
   macOS produces a `.app`; unsigned, so first launch is right-click → Open).
2. **`tests/test_gui_smoke.py` needs a real window server.** It opens an
   actual Tk window. On a macOS CI runner this may not work headlessly —
   expect to gate it out of the Actions matrix or run it only locally.
3. **File-dialog filters** — fixed today, but the class of bug is worth
   knowing: `filetypes` patterns must be passed as a *tuple*
   (`("Audio files", ("*.wav", "*.mp3"))`), not one space-separated string.
   Tk on macOS does not split the string form and the filter matches nothing.
   The "All files" pattern is now `*` rather than `*.*` for the same reason.
4. **Unicode in the UI** (`▲ ▼ ✕ …`) and in reports (`— ·`). Fine on macOS
   Tk 8.6, but it is the sort of thing that renders as boxes if a font goes
   missing.
5. **`natural_key` lowercases for sorting**, so "Add folder…" ordering is
   case-insensitive on both platforms regardless of filesystem casing.
6. Nothing reads or writes the registry, environment-specific paths, or
   anything under `~` other than what matplotlib/customtkinter do themselves.

I have not been able to *run* anything on macOS from here — every portability
claim above is code inspection, not execution.
