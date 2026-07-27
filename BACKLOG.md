# KANON backlog

Small, well-specified improvements. Nothing here blocks v1.0.0.

---

## 1. Distinguishable track colours in the album overlay

**Problem.** `report/plots.py` colours the album LTAS overlay from matplotlib's
`autumn` colormap, which spans red → orange → yellow: roughly **60° of hue for
the whole album**. On a ten-track record the curves are close to
indistinguishable, which defeats the plot — its entire job is letting you see
*which* track is the outlier.

**Fix.** Generate colours by spreading hue evenly around the full circle:
`hue_i = i / n`, converted from HSV/HLS to RGB (`colorsys.hls_to_rgb`). Six
times the separation, and it scales to any track count instead of running out.

**Details that matter:**

- Hold **lightness and saturation fixed** (start around `L≈0.62`, `S≈0.72`) so
  every line reads at the same weight on the `#0f1216` background. Raw
  full-saturation HSV makes pure blue nearly invisible on dark and yellow
  glaring — equal hue spacing is not equal *perceptual* spacing.
- Keep hue order matching track order. Track 1 to track 10 walking around the
  wheel is learnable, and the legend is already in sequence.
- **Trade-off to decide by eye:** sequential hue means *adjacent* tracks get
  *adjacent* hues, and adjacent tracks are exactly what the album page compares
  in its delta table. If neighbouring pairs prove hard to separate, either
  bump saturation contrast on alternate tracks or interleave the hue
  assignment (odds ascending, then evens) — at the cost of hue no longer
  reading as track order.
- Add **line style as a second channel** (solid / dashed / dash-dot cycling
  every ~6 tracks). Covers red-green colour vision deficiency, and rescues
  legibility on very long albums where hue spacing gets tight regardless.
- Same treatment anywhere multiple curves share axes, including the per-track
  reference overlays.

---

## 2. Warn when a reference is lossy-sourced

**Problem.** A lossy reference silently corrupts specific measurements.
Measured here: T>I "17mm" as an MP3 decodes to **+3.25 dBFS sample peak with
20,833 full-scale runs** — codec overshoot, not the master. A user comparing
true peak against that reference is comparing against an artefact. A 128 kbps
source is also lowpassed around 15–16 kHz, so its air band is the encoder
rather than the record; chasing it would dull a master.

**Fix.** The file subtype is already measured and printed (e.g.
`MPEG_LAYER_III`). Detect lossy subtypes and surface a short banner on any
report where a reference is lossy, naming what not to trust:

> One or more references are lossy-encoded. Their **true peak**, **full-scale
> runs**, **air band** and **high-frequency width** describe the encoder, not
> the record. Loudness, tilt, band balance and dynamics below ~10 kHz remain
> comparable.

Same wording belongs in `report/teaching.py` so it reads like every other
note. Keep it a statement of fact, not advice — it says which numbers are
measuring something else, which is a measurement claim, not a recommendation.

**Nice extra:** mark lossy files in the GUI references pane (a small "lossy"
tag beside `measured`), so it is visible before the analysis runs.

---

## 3. `.m4a` / `.mp4` files are rejected outright — say what to do about it

**Problem.** libsndfile 1.2.2 has no MP4-container support, so `.m4a` and
`.mp4` cannot be read at all. That covers everything bought from Apple, every
Apple Digital Master, and anything ripped in iTunes — **including lossless
ALAC**, which is exactly the kind of file a reference should be. The format
support is currently inverted: a 128 kbps MP3 is accepted and produces
fictional peak figures, while a lossless ALAC file is refused.

(ALAC itself decodes fine — but only inside a `.caf` container, which nothing
in the wild distributes.)

**Fix — no new dependency required.** Recognise `.m4a`/`.mp4` as *known but
unreadable* rather than letting them fall through as unknown, and show the
conversion command for the user's platform:

> `.m4a` files use a container libsndfile cannot open, so this file cannot be
> measured directly. macOS can convert it losslessly with the built-in
> `afconvert`:
> `afconvert -f WAVE -d LEI24 "input.m4a" "output.wav"`
> (ffmpeg works on any platform:
> `ffmpeg -i "input.m4a" -c:a pcm_s24le "output.wav"`)

Both file dialogs should list the extensions so the file is at least visible
and selectable — a silently unlisted file reads as "the app is broken".

**Explicitly not doing:** bundling ffmpeg or an AAC decoder. The build is lean
on purpose (163 MB, and `librosa`/`numba` were excluded for the same reason).
Telling the user the one command they need is smaller and teaches them
something.
