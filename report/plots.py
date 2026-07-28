"""Figure builders. Figures come back as base64 PNG data URIs, or as inline
SVG where the report needs to interact with individual curves.

matplotlib is pinned to the Agg backend and driven through the object API
rather than pyplot: the analysis runs on a worker thread and pyplot's global
figure registry is not thread-safe.
"""

import base64
import colorsys
import io
import re

import matplotlib
matplotlib.use("Agg")

import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

BG = "#161a20"
FG = "#dfe3ea"
MUTED = "#7c8798"
GRID = "#2a3038"
TRACK_COLOR = "#ffb454"
REF_COLORS = ["#5fb3d4", "#8bd48b", "#c39ac9", "#d4a05f", "#9aa8c9"]
DPI = 110

# Track curves are coloured by spreading hue evenly around the full circle.
# The obvious alternative - a matplotlib colormap like "autumn" - spans about
# 60 degrees of hue in total, so a ten-track album arrives as ten shades of
# orange and the overlay cannot be read.
#
# Lightness and saturation are held constant instead of using raw HSV, because
# equal steps in hue are not equal steps in perceived brightness: at full
# saturation pure blue nearly vanishes against this background while yellow
# glares. Fixing L and S makes every curve read at the same weight.
TRACK_L = 0.62
TRACK_S = 0.72
# Second channel, for red/green colour vision deficiency and for albums long
# enough that hue spacing gets tight regardless.
TRACK_DASHES = ["-", "--", "-."]


def track_color(i: int, n: int) -> str:
    hue = (i % max(n, 1)) / max(n, 1)
    r, g, b = colorsys.hls_to_rgb(hue, TRACK_L, TRACK_S)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def track_colors(n: int) -> list:
    return [track_color(i, n) for i in range(n)]


def track_dash(i: int) -> str:
    return TRACK_DASHES[(i // 6) % len(TRACK_DASHES)]


def _figure(width, height):
    fig = Figure(figsize=(width, height), dpi=DPI, facecolor=BG)
    FigureCanvasAgg(fig)
    return fig


def _style(ax, xlabel="", ylabel="", title=""):
    ax.set_facecolor(BG)
    for spine in ax.spines.values():
        spine.set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=8)
    ax.grid(True, color=GRID, alpha=0.7, linewidth=0.6)
    ax.set_axisbelow(True)
    if xlabel:
        ax.set_xlabel(xlabel, color=MUTED, fontsize=9)
    if ylabel:
        ax.set_ylabel(ylabel, color=MUTED, fontsize=9)
    if title:
        ax.set_title(title, color=FG, fontsize=10, loc="left")


def _legend(ax):
    leg = ax.legend(fontsize=8, facecolor=BG, edgecolor=GRID, labelcolor=FG,
                    framealpha=0.9)
    if leg:
        leg.get_frame().set_linewidth(0.6)
    return leg


def _to_data_uri(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor=BG, bbox_inches="tight")
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def _to_inline_svg(fig) -> str:
    """Render to SVG markup that can be dropped straight into the page.

    Used where the report needs to address individual curves from JavaScript:
    any artist given a gid comes out carrying that gid as an ``id``, so a
    curve can be highlighted without redrawing anything. The XML declaration
    and DOCTYPE are stripped because this is embedded, not a standalone file,
    and a fixed width/height is replaced with a viewBox so it scales with the
    column like the PNG plots do.
    """
    buf = io.StringIO()
    fig.savefig(buf, format="svg", facecolor=BG, bbox_inches="tight")
    svg = buf.getvalue()
    svg = svg[svg.index("<svg"):]
    svg = re.sub(r'<svg([^>]*?)\swidth="[^"]*"\sheight="[^"]*"',
                 r'<svg\1', svg, count=1)
    return svg.replace("<svg ", '<svg class="plot plot-svg" ', 1)


def _ref_color(i):
    return REF_COLORS[i % len(REF_COLORS)]


# ---------------------------------------------------------------- per track

def macro_dynamics(metrics: dict) -> str:
    """Short-term loudness across the track, with the gated average on top."""
    curve = metrics["loudness"]["macro_curve"]
    t = np.asarray(curve["times_s"], dtype=float)
    v = np.asarray(curve["lufs"], dtype=float)
    fig = _figure(9.6, 2.9)
    ax = fig.add_subplot(111)
    if t.size:
        ax.plot(t / 60.0, v, color=TRACK_COLOR, linewidth=1.1)
        ax.fill_between(t / 60.0, v, np.min(v) - 1.0, color=TRACK_COLOR,
                        alpha=0.12)
    integrated = metrics["loudness"].get("lufs_integrated")
    if integrated is not None:
        ax.axhline(integrated, color=FG, linewidth=0.9, linestyle="--",
                   alpha=0.7, label=f"integrated {integrated:.1f} LUFS")
    max_st = metrics["loudness"].get("lufs_max_short_term")
    if max_st is not None:
        ax.axhline(max_st, color="#5fb3d4", linewidth=0.9, linestyle=":",
                   alpha=0.8, label=f"max short-term {max_st:.1f} LUFS")
    _style(ax, "minutes", "LUFS (3 s window)",
           "Macro-dynamics: short-term loudness over the track")
    _legend(ax)
    return _to_data_uri(fig)


def ltas_overlay(metrics: dict, refs: list) -> str:
    """Track LTAS with every reference laid over it, levels matched."""
    fig = _figure(9.6, 3.4)
    ax = fig.add_subplot(111)
    for i, ref in enumerate(refs):
        lt = ref["spectral"]["ltas"]
        ax.semilogx(lt["freqs_hz"], lt["db_norm"], color=_ref_color(i),
                    linewidth=1.0, alpha=0.85,
                    label=f"ref: {ref['file']['stem'][:34]}")
    lt = metrics["spectral"]["ltas"]
    ax.semilogx(lt["freqs_hz"], lt["db_norm"], color=TRACK_COLOR,
                linewidth=1.8, label=metrics["file"]["stem"][:34])
    ax.set_xlim(20, max(lt["freqs_hz"]))
    ax.set_xticks([20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000])
    ax.set_xticklabels(["20", "50", "100", "200", "500", "1k", "2k", "5k",
                        "10k", "20k"])
    _style(ax, "Hz", "dB (own level removed)",
           "Long-term average spectrum, 1/6-octave smoothed")
    _legend(ax)
    return _to_data_uri(fig)


def band_comparison(metrics: dict, refs: list, band_order: list) -> str:
    """Band energy, depth and width for the track against the reference range."""
    labels = [metrics["spectral"]["bands"][b]["label"] for b in band_order]
    x = np.arange(len(band_order))

    panels = [
        ("energy_rel_total_db", "Energy rel. total (dB)"),
        ("depth_p95_minus_p5_db", "Envelope depth p95-p5 (dB)"),
        ("width_side_minus_mid_db", "Width: side - mid (dB)"),
    ]
    fig = _figure(9.6, 6.4)
    for row, (key, title) in enumerate(panels):
        ax = fig.add_subplot(3, 1, row + 1)
        values = [metrics["spectral"]["bands"][b][key] for b in band_order]
        ax.bar(x, values, width=0.6, color=TRACK_COLOR, alpha=0.85,
               label=metrics["file"]["stem"][:30] if row == 0 else None)
        if refs:
            stack = np.array([[r["spectral"]["bands"][b][key]
                               for b in band_order] for r in refs], dtype=float)
            lo, hi = stack.min(axis=0), stack.max(axis=0)
            mid = np.median(stack, axis=0)
            ax.vlines(x, lo, hi, color=MUTED, linewidth=6, alpha=0.35,
                      label="reference range" if row == 0 else None)
            ax.plot(x, mid, "o", color="#5fb3d4", markersize=5,
                    label="reference median" if row == 0 else None)
        ax.set_xticks(x)
        ax.set_xticklabels(labels, fontsize=8)
        _style(ax, "", title, title if row == 0 else "")
        ax.set_title("" if row else "Band profile", color=FG, fontsize=10,
                     loc="left")
        if row == 0:
            _legend(ax)
    fig.tight_layout()
    return _to_data_uri(fig)


def noise_and_hum(metrics: dict) -> str:
    """Prominence of each mains line above its neighbouring frequencies."""
    lines = metrics["hum"].get("lines") or {}
    if not lines:
        return ""
    names = list(lines.keys())
    values = [lines[n]["prominence_db"] for n in names]
    colors = [TRACK_COLOR if n.startswith(("50", "100", "150", "200"))
              else "#5fb3d4" for n in names]
    fig = _figure(9.6, 2.4)
    ax = fig.add_subplot(111)
    ax.bar(np.arange(len(names)), values, width=0.55, color=colors, alpha=0.9)
    ax.set_xticks(np.arange(len(names)))
    ax.set_xticklabels([n.replace("hz", " Hz") for n in names], fontsize=8)
    ax.axhline(0, color=MUTED, linewidth=0.8)
    _style(ax, "", "dB above neighbouring bins",
           f"Mains-frequency lines, measured on the {metrics['hum']['basis']} "
           f"(amber = 50 Hz family, blue = 60 Hz family)")
    return _to_data_uri(fig)


# ---------------------------------------------------------------- album

def album_metric_track(tracks: list, key: str, label: str, unit: str) -> str:
    """One headline metric across the album sequence."""
    names = [t["file"]["stem"] for t in tracks]
    values = [t["headline"].get(key) for t in tracks]
    x = np.arange(len(tracks))
    present = np.array([v is not None for v in values])
    plotted = np.array([v if v is not None else np.nan for v in values],
                       dtype=float)

    fig = _figure(9.6, 3.2)
    ax = fig.add_subplot(111)
    ax.plot(x, plotted, "-o", color=TRACK_COLOR, linewidth=1.4, markersize=5)
    if present.any():
        median = float(np.nanmedian(plotted))
        ax.axhline(median, color=FG, linestyle="--", linewidth=0.9, alpha=0.6,
                   label=f"album median {median:.2f}{unit}")
    ax.set_xticks(x)
    ax.set_xticklabels([f"{i + 1}" for i in range(len(tracks))], fontsize=8)
    for i, name in enumerate(names):
        ax.annotate(name[:18], (i, plotted[i]), textcoords="offset points",
                    xytext=(0, 8), ha="center", fontsize=6, color=MUTED,
                    rotation=20)
    _style(ax, "track number in sequence", f"{label} ({unit})" if unit else label,
           f"{label} across the album")
    _legend(ax)
    return _to_data_uri(fig)


def album_ltas(tracks: list, refs: list) -> str:
    """Every track's tonal balance on one set of axes, as interactive SVG.

    Each curve carries ``id="ltas-track-N"`` so the page can single one out.
    The matplotlib legend is dropped: the report draws its own from
    ``track_colors``, which doubles as the control for picking a track.
    """
    fig = _figure(9.6, 3.8)
    ax = fig.add_subplot(111)
    for i, ref in enumerate(refs):
        lt = ref["spectral"]["ltas"]
        line, = ax.semilogx(lt["freqs_hz"], lt["db_norm"], color=MUTED,
                            linewidth=1.4, alpha=0.9, linestyle="--")
        line.set_gid(f"ltas-ref-{i}")

    for i, t in enumerate(tracks):
        lt = t["spectral"]["ltas"]
        line, = ax.semilogx(lt["freqs_hz"], lt["db_norm"],
                            color=track_color(i, len(tracks)),
                            linewidth=1.3, alpha=0.9, linestyle=track_dash(i))
        line.set_gid(f"ltas-track-{i}")

    ax.set_xlim(20, 20000)
    ax.set_xticks([20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000])
    ax.set_xticklabels(["20", "50", "100", "200", "500", "1k", "2k", "5k",
                        "10k", "20k"])
    _style(ax, "Hz", "dB (own level removed)",
           "Album tonal balance, all tracks overlaid")
    return _to_inline_svg(fig)


def album_macro_curves(tracks: list) -> str:
    """Every track's macro-dynamics curve, stacked on a shared LUFS axis."""
    fig = _figure(9.6, max(2.4, 0.85 * len(tracks)))
    axes = fig.subplots(len(tracks), 1, sharex=False, sharey=True) \
        if len(tracks) > 1 else [fig.add_subplot(111)]
    lows, highs = [], []
    for t in tracks:
        v = t["loudness"]["macro_curve"]["lufs"]
        if v:
            lows.append(min(v))
            highs.append(max(v))
    ylim = (min(lows) - 1, max(highs) + 1) if lows else (-40, 0)

    for i, (t, ax) in enumerate(zip(tracks, np.atleast_1d(axes))):
        curve = t["loudness"]["macro_curve"]
        x = np.asarray(curve["times_s"], dtype=float) / 60.0
        y = np.asarray(curve["lufs"], dtype=float)
        color = track_color(i, len(tracks))
        ax.plot(x, y, color=color, linewidth=1.0)
        ax.fill_between(x, y, ylim[0], color=color, alpha=0.15)
        ax.set_ylim(*ylim)
        _style(ax, "", "")
        ax.set_ylabel(f"{i + 1}", color=MUTED, fontsize=8, rotation=0,
                      labelpad=10)
        ax.tick_params(labelbottom=(i == len(tracks) - 1))
        ax.annotate(t["file"]["stem"][:40], (0.005, 0.78),
                    xycoords="axes fraction", fontsize=7, color=FG)
        if i == len(tracks) - 1:
            ax.set_xlabel("minutes", color=MUTED, fontsize=9)
    fig.suptitle("Macro-dynamics of every track, matched LUFS scale",
                 color=FG, fontsize=10, x=0.01, ha="left")
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    return _to_data_uri(fig)
