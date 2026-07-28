"""Album summary: every track against every headline metric, plus the deltas
between adjacent tracks in the sequence and against the album's own median.

Sequencing is where a set of individually fine masters stops sounding like one
record. This page states those differences; it does not judge them.
"""

from pathlib import Path

import numpy as np

from core.analyze import BAND_HEADLINE_SPEC, HEADLINE_SPEC
from core.spectral import BANDS
from . import plots
from .render import BANNER, DASH, _page, esc, fmt, reference_stats
from .teaching import note, section_note

ALBUM_SUFFIX = "__album.html"

# The metrics the plan calls out for adjacent-track comparison: what a
# listener actually notices at the gap between two songs.
SEQUENCE_KEYS = [
    ("lufs_integrated", "Integrated loudness", "LUFS", 1),
    ("tilt_db_per_octave", "Spectral tilt", "dB/oct", 2),
    ("width_side_minus_mid_db", "Width (side - mid)", "dB", 1),
    ("depth_p95_minus_p5_db", "Envelope depth", "dB", 1),
    ("true_peak_dbtp", "True peak", "dBTP", 2),
]


def album_path_for(any_track_path) -> Path:
    folder = Path(any_track_path).resolve().parent
    return folder / f"{folder.name}{ALBUM_SUFFIX}"


# ---------------------------------------------------- interactive LTAS overlay

# Ten curves on one set of axes is a lot to read even with distinct colours,
# so each track can be singled out: the rest fade back and stay visible as
# context. Click to pin a track, click again to release. Pure CSS/JS over an
# inline SVG - no redraw, no external assets, and if scripting is off the
# plot is still a complete static figure.
_LTAS_STYLE = """
.ltas-wrap svg .ltas-line { transition: opacity .12s ease; }
.ltas-wrap.has-pick svg .ltas-line { opacity: .13; }
.ltas-wrap.has-pick svg .ltas-line.picked { opacity: 1; }
/* matplotlib writes stroke-width into a style attribute on the <path>, and an
   inline style beats a stylesheet rule - so the picked curve has to be
   thickened on the path itself, with !important, or nothing happens. */
.ltas-wrap.has-pick svg .ltas-line.picked path {
  stroke-width: 2.8px !important; transition: stroke-width .12s ease; }
.ltas-keys { display: flex; flex-wrap: wrap; gap: 6px; margin: 10px 0 2px; }
.ltas-key { display: inline-flex; align-items: center; gap: 7px; cursor: pointer;
  border: 1px solid #232932; border-radius: 999px; padding: 4px 11px 4px 8px;
  background: #161a20; color: #b9c2cf; font-size: 12px; line-height: 1.3;
  font-family: inherit; }
.ltas-key:hover { border-color: #3a4350; color: #e6eaf1; }
.ltas-key[aria-pressed="true"] { border-color: currentColor; color: #e6eaf1;
  background: #1b2029; }
.ltas-key .swatch { width: 11px; height: 11px; border-radius: 3px; flex: none; }
.ltas-hint { color: #6c7686; font-size: 12px; margin: 6px 0 0; }
"""

_LTAS_SCRIPT = """
(function () {
  document.querySelectorAll('.ltas-wrap').forEach(function (wrap) {
    var keys = wrap.querySelectorAll('.ltas-key');
    function apply(pick) {
      wrap.classList.toggle('has-pick', pick !== null);
      wrap.querySelectorAll('svg .ltas-line').forEach(function (line) {
        line.classList.toggle('picked', line.dataset.track === pick);
      });
      keys.forEach(function (key) {
        key.setAttribute('aria-pressed', String(key.dataset.track === pick));
      });
    }
    keys.forEach(function (key) {
      key.addEventListener('click', function () {
        var already = key.getAttribute('aria-pressed') === 'true';
        apply(already ? null : key.dataset.track);
      });
    });
  });
})();
"""


def _ltas_overlay_block(tracks, refs) -> str:
    """Inline SVG overlay plus a clickable key that highlights one track."""
    svg = plots.album_ltas(tracks, refs)

    # Tag the curves matplotlib emitted so CSS can address them. The gids come
    # through as ids on <g> wrappers; the class is what the stylesheet uses.
    for i in range(len(tracks)):
        svg = svg.replace(f'id="ltas-track-{i}"',
                          f'id="ltas-track-{i}" class="ltas-line" '
                          f'data-track="{i}"', 1)
    for i in range(len(refs)):
        svg = svg.replace(f'id="ltas-ref-{i}"',
                          f'id="ltas-ref-{i}" class="ltas-line" '
                          f'data-track="ref"', 1)

    colors = plots.track_colors(len(tracks))
    keys = "".join(
        f'<button type="button" class="ltas-key" data-track="{i}" '
        f'aria-pressed="false" style="color:{colors[i]}">'
        f'<span class="swatch" style="background:{colors[i]}"></span>'
        f'{i + 1}. {esc(t["file"]["stem"][:34])}</button>'
        for i, t in enumerate(tracks))
    if refs:
        keys += ('<button type="button" class="ltas-key" data-track="ref" '
                 f'aria-pressed="false" style="color:{plots.MUTED}">'
                 f'<span class="swatch" style="background:{plots.MUTED}">'
                 f'</span>references</button>')

    return (f'<div class="ltas-wrap">{svg}'
            f'<div class="ltas-keys">{keys}</div>'
            f'<p class="ltas-hint">Click a track to bring its curve forward; '
            f'click it again to show them all.</p></div>')


# ---------------------------------------------------------------- helpers

def _values(tracks, key):
    return [t["headline"].get(key) for t in tracks]


def _stats(values):
    present = [v for v in values if v is not None]
    if not present:
        return {}
    return {
        "median": float(np.median(present)),
        "min": float(min(present)),
        "max": float(max(present)),
        "spread": float(max(present) - min(present)),
    }


def _cell(value, decimals, extra_html=""):
    return (f'<td class="v">{fmt(value, decimals)}{extra_html}</td>'
            if value is not None else f'<td class="v">{DASH}</td>')


# ---------------------------------------------------------------- tables

def _matrix_table(tracks, spec, caption_key):
    """Every track (rows) against every metric in ``spec`` (columns)."""
    head = ('<tr><th>#</th><th>Track</th>'
            + "".join(f'<th>{esc(label)}<br><span>{esc(unit) or "&nbsp;"}</span></th>'
                      for _, label, unit, _ in spec) + "</tr>")
    rows = []
    for i, track in enumerate(tracks):
        cells = "".join(_cell(track["headline"].get(key), decimals)
                        for key, _, _, decimals in spec)
        rows.append(
            f'<tr><td class="num">{i + 1}</td>'
            f'<th scope="row">{esc(track["file"]["stem"])}'
            f'<div class="note">{esc(track["file"]["duration_hms"])}</div></th>'
            f"{cells}</tr>")

    median_cells, spread_cells = [], []
    for key, _, _, decimals in spec:
        stats = _stats(_values(tracks, key))
        median_cells.append(f'<td class="v">{fmt(stats.get("median"), decimals)}</td>'
                            if stats else f'<td class="v">{DASH}</td>')
        spread_cells.append(f'<td class="r">{fmt(stats.get("spread"), decimals)}</td>'
                            if stats else f'<td class="r">{DASH}</td>')
    rows.append('<tr class="median"><td class="num"></td>'
                f'<th scope="row">Album median<div class="note">{esc(note("album_median"))}</div></th>'
                + "".join(median_cells) + "</tr>")
    rows.append('<tr><td class="num"></td>'
                f'<th scope="row">Album spread<div class="note">{esc(note("album_spread"))}</div></th>'
                + "".join(spread_cells) + "</tr>")

    return (f'<div class="scroller"><table class="metrics matrix">'
            f"<thead>{head}</thead><tbody>{''.join(rows)}</tbody></table></div>"
            f'<p class="note">{esc(note(caption_key))}</p>')


def _adjacent_table(tracks):
    head = ('<tr><th>Gap</th>'
            + "".join(f'<th>{esc(label)}<br><span>{esc(unit)}</span></th>'
                      for _, label, unit, _ in SEQUENCE_KEYS) + "</tr>")
    rows = []
    for i in range(1, len(tracks)):
        cells = []
        for key, _, _, decimals in SEQUENCE_KEYS:
            a = tracks[i - 1]["headline"].get(key)
            b = tracks[i]["headline"].get(key)
            cells.append(f'<td class="d">{fmt(b - a, decimals, signed=True)}</td>'
                         if a is not None and b is not None
                         else f'<td class="d">{DASH}</td>')
        rows.append(
            f'<tr><th scope="row">{i} &rarr; {i + 1}'
            f'<div class="note">{esc(tracks[i - 1]["file"]["stem"][:28])} &rarr; '
            f'{esc(tracks[i]["file"]["stem"][:28])}</div></th>'
            + "".join(cells) + "</tr>")
    if not rows:
        return '<p class="note">Only one track in the queue, so there are no gaps to measure.</p>'
    return (f'<div class="scroller"><table class="metrics matrix">'
            f"<thead>{head}</thead><tbody>{''.join(rows)}</tbody></table></div>"
            f'<p class="note">{esc(note("album_delta_prev"))}</p>')


def _vs_median_table(tracks):
    head = ('<tr><th>#</th><th>Track</th>'
            + "".join(f'<th>{esc(label)}<br><span>{esc(unit)}</span></th>'
                      for _, label, unit, _ in SEQUENCE_KEYS) + "</tr>")
    medians = {key: _stats(_values(tracks, key)).get("median")
               for key, _, _, _ in SEQUENCE_KEYS}
    rows = []
    for i, track in enumerate(tracks):
        cells = []
        for key, _, _, decimals in SEQUENCE_KEYS:
            value = track["headline"].get(key)
            median = medians.get(key)
            cells.append(
                f'<td class="d">{fmt(value - median, decimals, signed=True)}</td>'
                if value is not None and median is not None
                else f'<td class="d">{DASH}</td>')
        rows.append(f'<tr><td class="num">{i + 1}</td>'
                    f'<th scope="row">{esc(track["file"]["stem"])}</th>'
                    + "".join(cells) + "</tr>")
    return (f'<div class="scroller"><table class="metrics matrix">'
            f"<thead>{head}</thead><tbody>{''.join(rows)}</tbody></table></div>"
            f'<p class="note">{esc(note("album_delta_median"))}</p>')


def _reference_row(tracks, refs):
    if not refs:
        return ""
    cells = []
    for key, label, unit, decimals in SEQUENCE_KEYS:
        stats = reference_stats(refs, key)
        album = _stats(_values(tracks, key))
        if not stats or not album:
            cells.append(f'<tr><th scope="row">{esc(label)}</th>'
                         f'<td class="v">{DASH}</td><td class="r">{DASH}</td>'
                         f'<td class="d">{DASH}</td></tr>')
            continue
        cells.append(
            f'<tr><th scope="row">{esc(label)}</th>'
            f'<td class="v">{fmt(album["median"], decimals, unit)}</td>'
            f'<td class="r">{fmt(stats["median"], decimals, unit)}'
            f'<span class="range">{fmt(stats["min"], decimals)} to '
            f'{fmt(stats["max"], decimals)}</span></td>'
            f'<td class="d">{fmt(album["median"] - stats["median"], decimals, unit, signed=True)}</td>'
            "</tr>")
    return ('<table class="metrics"><thead><tr><th>Metric</th>'
            '<th>Album median</th><th>Reference median</th><th>Delta</th>'
            f"</tr></thead><tbody>{''.join(cells)}</tbody></table>")


# ---------------------------------------------------------------- page

EXTRA_CSS = """
.scroller { overflow-x: auto; margin: 14px 0 6px;
  border: 1px solid #1e232b; border-radius: 8px; }
table.matrix { margin: 0; min-width: 100%; }
table.matrix th, table.matrix td { white-space: nowrap; }
table.matrix tbody th { width: auto; min-width: 190px; }
td.num { color: #6c7686; width: 34px; font-variant-numeric: tabular-nums; }
table.matrix thead th { position: sticky; top: 0; background: #12161c; }
"""


def render_album_report(tracks: list, refs: list | None = None, out_path=None,
                        title: str | None = None) -> str:
    """Build the album summary page. Writes it too if ``out_path`` is given."""
    refs = list(refs or [])
    if not tracks:
        raise ValueError("no tracks to summarise")

    folder = Path(tracks[0]["file"]["path"]).parent
    title = title or folder.name
    total_s = sum(t["file"]["duration_s"] for t in tracks)
    lufs = _stats(_values(tracks, "lufs_integrated"))
    tilt = _stats(_values(tracks, "tilt_db_per_octave"))
    peak = _stats(_values(tracks, "true_peak_dbtp"))
    width = _stats(_values(tracks, "width_side_minus_mid_db"))

    cards = "".join([
        f'<div class="card"><div class="card-value">{len(tracks)}</div>'
        f'<div class="card-label">tracks</div>'
        f'<div class="card-sub">{int(total_s // 60)} min {int(total_s % 60):02d} s total</div></div>',
        f'<div class="card"><div class="card-value">{fmt(lufs.get("median"), 1)}</div>'
        f'<div class="card-label">LUFS median</div>'
        f'<div class="card-sub">spread {fmt(lufs.get("spread"), 1, "LU")}</div></div>',
        f'<div class="card"><div class="card-value">{fmt(tilt.get("median"), 2)}</div>'
        f'<div class="card-label">dB/oct tilt median</div>'
        f'<div class="card-sub">spread {fmt(tilt.get("spread"), 2, "dB/oct")}</div></div>',
        f'<div class="card"><div class="card-value">{fmt(peak.get("max"), 2)}</div>'
        f'<div class="card-label">dBTP highest true peak</div>'
        f'<div class="card-sub">lowest {fmt(peak.get("min"), 2, "dBTP")}</div></div>',
        f'<div class="card"><div class="card-value">{fmt(width.get("median"), 1)}</div>'
        f'<div class="card-label">dB width median</div>'
        f'<div class="card-sub">spread {fmt(width.get("spread"), 1, "dB")}</div></div>',
        f'<div class="card"><div class="card-value">{len(refs)}</div>'
        f'<div class="card-label">references</div></div>',
    ])

    headline_plots = "".join(
        f'<img class="plot" alt="{esc(label)} across the album" '
        f'src="{plots.album_metric_track(tracks, key, label, unit)}">'
        for key, label, unit in (
            ("lufs_integrated", "Integrated loudness", "LUFS"),
            ("tilt_db_per_octave", "Spectral tilt", "dB/oct"),
            ("true_peak_dbtp", "True peak", "dBTP"),
        ))

    body = f"""
<h1>{esc(title)}</h1>
<div class="meta">{len(tracks)} tracks &middot; {int(total_s // 60)}:{int(total_s % 60):02d}
&middot; {esc(str(folder))} &middot; analysed {esc(tracks[0]['tool']['analyzed_utc'])}</div>
<div class="banner">{BANNER}</div>
<div class="cards">{cards}</div>
<nav><a href="#sequence">Sequence</a><a href="#matrix">All metrics</a>
<a href="#bands">Bands</a><a href="#balance">Tonal balance</a>
<a href="#macro">Macro-dynamics</a><a href="#refs">References</a></nav>

<section id="sequence"><h2>Track to track</h2>
<p class="section-note">{esc(section_note('album'))}</p>
{headline_plots}
<h3>Change at each gap</h3>
{_adjacent_table(tracks)}
<h3>Distance from the album median</h3>
{_vs_median_table(tracks)}</section>

<section id="matrix"><h2>Every track, every headline metric</h2>
{_matrix_table(tracks, HEADLINE_SPEC, "album_median")}</section>

<section id="bands"><h2>Band energy by track</h2>
<p class="section-note">{esc(note('band_energy_rel_total_db'))}</p>
{_matrix_table(tracks, BAND_HEADLINE_SPEC, "album_spread")}</section>

<section id="balance"><h2>Tonal balance</h2>
<p class="section-note">{esc(note('ltas'))}</p>
{_ltas_overlay_block(tracks, refs)}</section>

<section id="macro"><h2>Macro-dynamics across the record</h2>
<p class="section-note">{esc(note('macro_curve'))}</p>
<img class="plot" alt="Album macro-dynamics" src="{plots.album_macro_curves(tracks)}"></section>

<section id="refs"><h2>Album against your references</h2>
<p class="section-note">{esc(section_note('references'))}</p>
{_reference_row(tracks, refs) or '<p class="note">No reference tracks were loaded for this analysis.</p>'}</section>
"""
    page = _page(f"{title} - album measurement summary", body,
                 tracks[0]["tool"])
    page = page.replace("</style>", EXTRA_CSS + _LTAS_STYLE + "</style>")
    # Script last, so the markup it wires up already exists. The page stays
    # self-contained and works without it - highlighting is an enhancement,
    # not the plot.
    page = page.replace("</body>", f"<script>{_LTAS_SCRIPT}</script></body>")
    if out_path is not None:
        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(page, encoding="utf-8")
    return page
