"""Per-track HTML report: one metrics dict (plus references) in, one
self-contained page out. No external files, no network, no CDN - the page is
a single .html that can be mailed, archived or opened offline in five years.
"""

import html
from pathlib import Path

import numpy as np

from core import TOOL_TAGLINE
from core.spectral import BANDS
from . import plots
from .teaching import note, section_note

REPORT_SUFFIX = "__report.html"
DASH = "&mdash;"


# ---------------------------------------------------------------- formatting

def fmt(value, decimals=1, unit="", signed=False):
    if value is None or (isinstance(value, float) and not np.isfinite(value)):
        return DASH
    text = f"{value:+.{decimals}f}" if signed else f"{value:.{decimals}f}"
    return f"{text}{(' ' + unit) if unit else ''}"


def esc(text) -> str:
    return html.escape(str(text))


def report_path_for(source_path) -> Path:
    source = Path(source_path)
    return source.with_name(source.stem + REPORT_SUFFIX)


# ---------------------------------------------------------------- references

def reference_stats(refs: list, key: str) -> dict:
    """Median / min / max of one headline metric across the references."""
    values = [r["headline"].get(key) for r in (refs or [])]
    values = [v for v in values if v is not None]
    if not values:
        return {}
    return {
        "median": float(np.median(values)),
        "min": float(min(values)),
        "max": float(max(values)),
        "n": len(values),
    }


# ---------------------------------------------------------------- table parts

def _row(label, note_key, value_html, ref_html="", delta_html="", extra=""):
    teaching = note(note_key)
    note_html = f'<div class="note">{esc(teaching)}</div>' if teaching else ""
    return (
        "<tr>"
        f'<th scope="row">{label}{note_html}</th>'
        f'<td class="v">{value_html}</td>'
        f'<td class="r">{ref_html}</td>'
        f'<td class="d">{delta_html}</td>'
        f"{extra}"
        "</tr>"
    )


def metric_row(label, note_key, value, decimals=1, unit="", refs=None,
               headline_key=None):
    """A metric line, with the reference median and the delta when available."""
    value_html = fmt(value, decimals, unit)
    ref_html = delta_html = ""
    if refs and headline_key:
        stats = reference_stats(refs, headline_key)
        if stats and value is not None:
            ref_html = (f'{fmt(stats["median"], decimals, unit)}'
                        f'<span class="range">{fmt(stats["min"], decimals)} to '
                        f'{fmt(stats["max"], decimals)}</span>')
            delta_html = fmt(value - stats["median"], decimals, unit,
                             signed=True)
    return _row(esc(label), note_key, value_html, ref_html, delta_html)


def table(rows, has_refs, headers=("Measurement", "This track", "References",
                                   "Delta")):
    head = (f"<th>{esc(headers[0])}</th><th>{esc(headers[1])}</th>"
            + (f"<th>{esc(headers[2])}</th><th>{esc(headers[3])}</th>"
               if has_refs else '<th class="off"></th><th class="off"></th>'))
    body = "".join(rows)
    return f'<table class="metrics"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def card(value_html, label, sub=""):
    sub_html = f'<div class="card-sub">{esc(sub)}</div>' if sub else ""
    return (f'<div class="card"><div class="card-value">{value_html}</div>'
            f'<div class="card-label">{esc(label)}</div>{sub_html}</div>')


# ---------------------------------------------------------------- sections

def _headline_cards(m, refs):
    h = m["headline"]

    def delta_sub(key, decimals=1):
        stats = reference_stats(refs, key)
        if not stats or h.get(key) is None:
            return ""
        return f"refs {fmt(stats['median'], decimals)} ({fmt(h[key] - stats['median'], decimals, signed=True)})"

    return "".join([
        card(fmt(h["lufs_integrated"], 1), "LUFS integrated",
             delta_sub("lufs_integrated")),
        card(fmt(h["lra_lu"], 1), "LU loudness range", delta_sub("lra_lu")),
        card(fmt(h["true_peak_dbtp"], 2), "dBTP true peak",
             delta_sub("true_peak_dbtp", 2)),
        card(fmt(h["plr_db"], 1), "dB PLR", delta_sub("plr_db")),
        card(fmt(h["psr_db"], 1), "dB PSR", delta_sub("psr_db")),
        card(fmt(h["tilt_db_per_octave"], 2), "dB/oct spectral tilt",
             delta_sub("tilt_db_per_octave", 2)),
        card(fmt(h["correlation_full_band"], 3), "correlation",
             delta_sub("correlation_full_band", 3)),
        card(fmt(h["width_side_minus_mid_db"], 1), "dB side - mid",
             delta_sub("width_side_minus_mid_db")),
    ])


def _loudness_section(m, refs):
    loud = m["loudness"]
    rows = [
        metric_row("Integrated loudness", "lufs_integrated",
                   loud["lufs_integrated"], 1, "LUFS", refs, "lufs_integrated"),
        metric_row("Max short-term (3 s)", "lufs_max_short_term",
                   loud["lufs_max_short_term"], 1, "LUFS", refs,
                   "lufs_max_short_term"),
        metric_row("Max momentary (400 ms)", "lufs_max_momentary",
                   loud["lufs_max_momentary"], 1, "LUFS"),
        metric_row("Min short-term (playing)", "lufs_min_short_term",
                   loud["lufs_min_short_term"], 1, "LUFS"),
        metric_row("Loudness range (LRA)", "lra_lu", loud["lra_lu"], 1, "LU",
                   refs, "lra_lu"),
        metric_row("Short-term p10", "short_term_p10_lufs",
                   loud["short_term_p10_lufs"], 1, "LUFS"),
        metric_row("Short-term p95", "short_term_p95_lufs",
                   loud["short_term_p95_lufs"], 1, "LUFS"),
        metric_row("PLR (true peak - integrated)", "plr_db", loud["plr_db"],
                   1, "dB", refs, "plr_db"),
        metric_row("PSR (true peak - max short-term)", "psr_db",
                   loud["psr_db"], 1, "dB", refs, "psr_db"),
    ]
    gate = loud["gating"]
    method = (f"Gating: absolute {gate['absolute_gate_lufs']:.0f} LUFS, "
              f"relative {gate['relative_gate_lu']:.0f} LU for the integrated "
              f"value and {gate['lra_gate_lu']:.0f} LU for the range; range "
              f"taken between the {gate['lra_percentiles'][0]:.0f}th and "
              f"{gate['lra_percentiles'][1]:.0f}th percentiles of 3-second "
              f"windows.")
    return (
        f'<img class="plot" alt="Macro-dynamics curve" src="{plots.macro_dynamics(m)}">'
        f'<p class="note plot-note">{esc(note("macro_curve"))}</p>'
        + table(rows, bool(refs))
        + f'<p class="method">{esc(method)}</p>'
    )


def _peaks_section(m, refs):
    peaks = m["peaks"]
    clip = peaks["clipping"]
    dc = peaks["dc_offset"]
    noise = m["noise_floor"]
    hum = m["hum"]

    rows = [
        metric_row("Sample peak", "sample_peak_dbfs",
                   peaks["sample_peak_dbfs"]["max"], 2, "dBFS", refs,
                   "sample_peak_dbfs"),
        _row("Sample peak, per channel", "",
             f'L {fmt(peaks["sample_peak_dbfs"]["left"], 2, "dBFS")} &nbsp; '
             f'R {fmt(peaks["sample_peak_dbfs"]["right"], 2, "dBFS")}'),
        metric_row("True peak", "true_peak_dbtp",
                   peaks["true_peak_dbtp"]["max"], 2, "dBTP", refs,
                   "true_peak_dbtp"),
        _row("True peak, per channel", "",
             f'L {fmt(peaks["true_peak_dbtp"]["left"], 2, "dBTP")} &nbsp; '
             f'R {fmt(peaks["true_peak_dbtp"]["right"], 2, "dBTP")}'),
        _row("Oversampling used", "true_peak_oversampling",
             f'{peaks["true_peak_oversampling"]}x '
             f'({peaks["true_peak_oversampling"] * m["file"]["sample_rate"]:,} Hz)'),
        metric_row("Between-sample excess", "intersample_excess_db",
                   peaks["intersample_excess_db"], 2, "dB"),
        _row("Full-scale runs", "clipping",
             f'{clip["runs"]} run(s), {clip["clipped_samples"]} sample(s)'),
        _row("Longest full-scale run", "clipping_longest",
             f'{clip["longest_run_samples"]} samples '
             f'({fmt(clip["longest_run_ms"], 2, "ms")})'),
        _row("DC offset", "dc_offset",
             f'L {fmt(dc["left_pct_of_full_scale"], 4, "% FS")} &nbsp; '
             f'R {fmt(dc["right_pct_of_full_scale"], 4, "% FS")}'),
        metric_row("Noise floor (quietest 5% of windows)", "noise_floor",
                   noise.get("rms_dbfs"), 1, "dBFS", refs, "noise_floor_dbfs"),
    ]

    shape = noise.get("spectrum_rel_total_db") or {}
    if shape:
        rows.append(_row(
            "Noise-floor spectrum", "noise_floor_spectrum",
            " &nbsp; ".join(
                f'{k.replace("_", " ")}: {fmt(v, 1, "dB")}'
                for k, v in shape.items())))
        rows.append(_row(
            "Quiet material used", "",
            f'{noise.get("quiet_window_count", 0)} windows, '
            f'{fmt(noise.get("quiet_seconds"), 1, "s")}'))

    families = hum.get("families") or {}
    if families:
        strongest = hum.get("strongest_family_hz")
        summary = " &nbsp; ".join(
            f'{f} Hz family: {fmt(v.get("mean_prominence_db"), 1, "dB")} mean'
            for f, v in families.items())
        rows.append(_row("Mains hum", "hum", summary))
        label = (f"Strongest family ({strongest} Hz), above neighbours"
                 if strongest else "Strongest family, above neighbours")
        rows.append(metric_row(
            label, "hum_prominence",
            hum.get("strongest_family_mean_prominence_db"), 1, "dB",
            refs, "hum_prominence_db"))

    hum_plot = plots.noise_and_hum(m)
    plot_html = (f'<img class="plot" alt="Mains hum lines" src="{hum_plot}">'
                 if hum_plot else "")
    return table(rows, bool(refs)) + plot_html


def _dynamics_section(m, refs):
    dyn = m["dynamics"]
    depth = dyn["envelope_depth"]
    window = dyn["analysis_window"]
    rows = [
        metric_row("Crest factor", "crest_db", dyn["crest_db"], 1, "dB", refs,
                   "crest_db"),
        metric_row("Envelope depth p95-p5", "depth_p95_minus_p5_db",
                   depth["p95_minus_p5"], 1, "dB", refs,
                   "depth_p95_minus_p5_db"),
        metric_row("Envelope depth p99-p1", "depth_p99_minus_p1_db",
                   depth["p99_minus_p1"], 1, "dB"),
        metric_row("Loudest frame above p1", "depth_max_minus_p1_db",
                   depth["max_minus_p1"], 1, "dB"),
        _row("Playing time measured", "analysis_window",
             f'{fmt(window["active_seconds"], 1, "s")} '
             f'({window["active_fraction"] * 100:.0f}% of the file)'),
    ]
    return table(rows, bool(refs))


def _band_table(m, refs):
    bands = m["spectral"]["bands"]
    head = ("<tr><th>Band</th><th>Range</th><th>Energy<br><span>rel. total</span></th>"
            "<th>Crest</th><th>Depth<br><span>p95-p5</span></th>"
            "<th>Depth<br><span>p99-p1</span></th><th>Presence</th>"
            "<th>Width<br><span>side - mid</span></th><th>Corr.</th>"
            + ("<th>&Delta; energy<br><span>vs refs</span></th>" if refs else "")
            + "</tr>")
    rows = []
    for name, band in bands.items():
        delta = ""
        if refs:
            stats = reference_stats(refs, f"band_{name}_db")
            delta = (f'<td class="d">{fmt(band["energy_rel_total_db"] - stats["median"], 1, "dB", signed=True)}</td>'
                     if stats else '<td class="d">' + DASH + "</td>")
        rows.append(
            "<tr>"
            f'<th scope="row">{esc(band["label"])}'
            f'<div class="note">{esc(band["nickname"])}</div></th>'
            f'<td>{band["range_hz"][0]:.0f}&ndash;{band["range_hz"][1]:.0f} Hz</td>'
            f'<td class="v">{fmt(band["energy_rel_total_db"], 1, "dB")}</td>'
            f'<td class="v">{fmt(band["crest_db"], 1, "dB")}</td>'
            f'<td class="v">{fmt(band["depth_p95_minus_p5_db"], 1, "dB")}</td>'
            f'<td class="v">{fmt(band["depth_p99_minus_p1_db"], 1, "dB")}</td>'
            f'<td class="v">{band["presence_fraction"] * 100:.0f}%</td>'
            f'<td class="v">{fmt(band["width_side_minus_mid_db"], 1, "dB")}</td>'
            f'<td class="v">{fmt(band["correlation"], 3)}</td>'
            f"{delta}</tr>")
    legend = "".join(
        f'<li><b>{esc(label)}</b> {esc(note(key))}</li>' for label, key in (
            ("Energy", "band_energy_rel_total_db"),
            ("Crest", "band_crest_db"),
            ("Depth", "band_depth"),
            ("Presence", "band_presence_fraction"),
            ("Width", "band_width"),
            ("Correlation", "band_correlation"),
        ))
    return (f'<table class="metrics bands"><thead>{head}</thead>'
            f"<tbody>{''.join(rows)}</tbody></table>"
            f'<ul class="legend">{legend}</ul>')


def _spectral_section(m, refs):
    spec = m["spectral"]
    tilt = spec["tilt"]
    sib = spec["sibilance"]
    band_order = list(BANDS.keys())

    rows = [
        metric_row("Spectral tilt", "tilt_db_per_octave",
                   tilt["db_per_octave"], 2, "dB/oct", refs,
                   "tilt_db_per_octave"),
        _row("Straight-line fit", "tilt_fit_r2",
             f'{fmt(tilt["fit_r2"], 3)} over '
             f'{tilt["range_hz"][0]:.0f}&ndash;{tilt["range_hz"][1]:.0f} Hz'),
        metric_row("Sibilance: 5-10 kHz p99 above its median", "sibilance",
                   sib["band_p99_over_median_db"], 1, "dB", refs,
                   "sibilance_p99_over_median_db"),
        metric_row("Sibilance relative to the mix", "sibilance_ratio",
                   sib["ratio_p99_over_median_db"], 1, "dB"),
        metric_row("Sibilance bursts", "sibilance_bursts",
                   sib["bursts_per_minute"], 1, "per playing minute"),
    ]

    return (
        f'<img class="plot" alt="Long-term average spectrum" src="{plots.ltas_overlay(m, refs)}">'
        f'<p class="note plot-note">{esc(note("ltas"))}</p>'
        + _band_table(m, refs)
        + f'<img class="plot" alt="Band profile" src="{plots.band_comparison(m, refs, band_order)}">'
        + table(rows, bool(refs))
    )


def _stereo_section(m, refs):
    st = m["stereo"]
    fold = st["mono_fold"]
    rows = [
        metric_row("Correlation, full band", "correlation_full_band",
                   st["correlation_full_band"], 3, "", refs,
                   "correlation_full_band"),
        metric_row("Correlation below 150 Hz", "correlation_below_150hz",
                   st["correlation_below_150hz"], 3, "", refs,
                   "correlation_below_150hz"),
        metric_row("Width, side - mid", "width_side_minus_mid_db",
                   st["width_side_minus_mid_db"], 1, "dB", refs,
                   "width_side_minus_mid_db"),
        metric_row("Width below 150 Hz", "low_width_side_minus_mid_db",
                   st["low_width_side_minus_mid_db"], 1, "dB"),
        metric_row("Mono-fold delta", "mono_fold_delta_db",
                   fold["mono_fold_delta_db"], 2, "dB", refs,
                   "mono_fold_delta_db"),
        metric_row("Mid RMS", "mid_rms_dbfs", st["mid_rms_dbfs"], 1, "dBFS"),
        metric_row("Side RMS", "side_rms_dbfs", st["side_rms_dbfs"], 1, "dBFS"),
    ]
    if st.get("source_is_mono"):
        rows.insert(0, _row("Source", "",
                            "This file is mono; the stereo readings below "
                            "describe a signal with no side content."))
    return table(rows, bool(refs))


def _references_section(refs):
    if not refs:
        return ('<p class="note">No reference tracks were loaded for this '
                'analysis, so no deltas are shown.</p>')
    keys = [
        ("lufs_integrated", "LUFS-I", 1),
        ("lra_lu", "LRA", 1),
        ("true_peak_dbtp", "True peak", 2),
        ("plr_db", "PLR", 1),
        ("psr_db", "PSR", 1),
        ("tilt_db_per_octave", "Tilt", 2),
        ("correlation_full_band", "Corr.", 3),
        ("width_side_minus_mid_db", "Width", 1),
        ("crest_db", "Crest", 1),
    ]
    head = "<tr><th>Reference</th>" + "".join(
        f"<th>{esc(label)}</th>" for _, label, _ in keys) + "</tr>"
    rows = []
    for ref in refs:
        cells = "".join(
            f'<td class="v">{fmt(ref["headline"].get(k), d)}</td>'
            for k, _, d in keys)
        rows.append(f'<tr><th scope="row">{esc(ref["file"]["stem"])}'
                    f'<div class="note">{esc(ref["file"]["name"])} &middot; '
                    f'{esc(ref["file"]["duration_hms"])}</div></th>{cells}</tr>')
    medians = "".join(
        f'<td class="v">{fmt(reference_stats(refs, k).get("median"), d)}</td>'
        for k, _, d in keys)
    rows.append(f'<tr class="median"><th scope="row">Reference median</th>{medians}</tr>')
    return (f'<table class="metrics refs"><thead>{head}</thead>'
            f"<tbody>{''.join(rows)}</tbody></table>")


# ---------------------------------------------------------------- page

CSS = """
:root { color-scheme: dark; }
* { box-sizing: border-box; }
body { margin: 0; background: #0f1216; color: #dfe3ea;
  font: 15px/1.55 -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
.wrap { max-width: 1120px; margin: 0 auto; padding: 32px 22px 80px; }
.masthead { display: flex; align-items: baseline; gap: 10px; margin: 0 0 18px;
  padding-bottom: 12px; border-bottom: 1px solid #232932; }
.brand { font-size: 15px; font-weight: 700; letter-spacing: 0.22em;
  color: #ffb454; }
.brand-sub { font-size: 11.5px; color: #6c7686; letter-spacing: 0.04em;
  text-transform: uppercase; }
h1 { font-size: 26px; margin: 0 0 4px; letter-spacing: -0.01em; }
h2 { font-size: 18px; margin: 44px 0 6px; padding-bottom: 6px;
  border-bottom: 1px solid #232932; }
.meta { color: #7c8798; font-size: 13px; }
.banner { margin: 20px 0 8px; padding: 12px 14px; border-radius: 8px;
  background: #171b22; border-left: 3px solid #ffb454; font-size: 13.5px;
  color: #c3cad6; }
.banner b { color: #ffb454; font-weight: 600; }
.cards { display: grid; gap: 10px; margin: 22px 0 8px;
  grid-template-columns: repeat(auto-fit, minmax(148px, 1fr)); }
.card { background: #161a20; border: 1px solid #232932; border-radius: 8px;
  padding: 12px 13px; }
.card-value { font-size: 21px; font-weight: 600; color: #ffb454;
  font-variant-numeric: tabular-nums; }
.card-label { font-size: 11.5px; color: #96a0b0; margin-top: 2px;
  text-transform: uppercase; letter-spacing: 0.04em; }
.card-sub { font-size: 11.5px; color: #6c7686; margin-top: 4px;
  font-variant-numeric: tabular-nums; }
nav { margin: 18px 0 0; font-size: 13px; }
nav a { color: #5fb3d4; text-decoration: none; margin-right: 16px; }
nav a:hover { text-decoration: underline; }
section > p.section-note { color: #96a0b0; font-size: 13.5px; margin: 8px 0 16px; }
table.metrics { width: 100%; border-collapse: collapse; margin: 14px 0 8px;
  font-variant-numeric: tabular-nums; }
table.metrics th, table.metrics td { text-align: left; padding: 9px 10px;
  border-bottom: 1px solid #1e232b; vertical-align: top; }
table.metrics thead th { font-size: 11.5px; text-transform: uppercase;
  letter-spacing: 0.05em; color: #7c8798; font-weight: 600;
  border-bottom: 1px solid #2c333d; }
table.metrics thead th span { text-transform: none; letter-spacing: 0;
  font-weight: 400; font-size: 10.5px; }
table.metrics tbody th { font-weight: 500; width: 38%; color: #e6eaf1; }
td.v, td.r, td.d { white-space: nowrap; }
td.v { color: #ffb454; font-weight: 600; }
td.r { color: #9fb4c4; }
td.d { color: #8bd48b; }
th.off { width: 0; padding: 0; border: none; }
.range { display: block; font-size: 11px; color: #6c7686; font-weight: 400; }
.note { font-weight: 400; font-size: 12.5px; color: #8a93a2; margin-top: 3px;
  line-height: 1.45; }
.plot-note { margin: 0 0 18px; }
.method { font-size: 12px; color: #6c7686; margin: 6px 0 0; }
img.plot { display: block; width: 100%; height: auto; margin: 14px 0 6px;
  border: 1px solid #232932; border-radius: 8px; }
table.bands tbody th { width: 12%; }
table.bands td { white-space: nowrap; }
ul.legend { list-style: none; margin: 10px 0 0; padding: 0; font-size: 12.5px;
  color: #8a93a2; }
ul.legend li { margin: 5px 0; }
ul.legend b { color: #b9c2cf; font-weight: 600; }
tr.median th, tr.median td { border-top: 1px solid #2c333d; color: #c3cad6; }
footer { margin-top: 54px; padding-top: 16px; border-top: 1px solid #232932;
  color: #6c7686; font-size: 12.5px; }
@media print { body { background: #fff; color: #111; } }
"""

BANNER = (
    "<b>Measurements only.</b> This report states what was measured and how "
    "the numbers differ from your references. It does not interpret them, "
    "rank them, or suggest changes &mdash; those are yours to make. "
    "<b>One ruler:</b> every figure here was produced by KANON at the version "
    "stamped below; readings from other analysers are measured differently "
    "and will not line up with these.")


def masthead(tool):
    """The brand line that sits above every report's title."""
    return (f'<div class="masthead"><span class="brand">{esc(tool["name"])}</span>'
            f'<span class="brand-sub">{esc(TOOL_TAGLINE)}</span></div>')


def _page(title, body, tool):
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(tool['name'])} &mdash; {esc(title)}</title>
<style>{CSS}</style></head>
<body><div class="wrap">{masthead(tool)}{body}
<footer>Generated by {esc(tool['name'])} {esc(tool['version'])}
({esc(tool['ruler'])}) on {esc(tool['analyzed_utc'])}.
Measurements only &mdash; no recommendations are made anywhere in this report.
</footer></div></body></html>
"""


def render_track_report(metrics: dict, refs: list | None = None,
                        out_path=None) -> str:
    """Build the per-track page. Writes it too if ``out_path`` is given."""
    refs = list(refs or [])
    f = metrics["file"]
    notes = "".join(f'<div class="note">{esc(n)}</div>' for n in f.get("notes", []))

    body = f"""
<h1>{esc(f['stem'])}</h1>
<div class="meta">{esc(f['name'])} &middot; {esc(f['duration_hms'])} &middot;
{f['sample_rate']} Hz &middot; {f['channels']} ch &middot; {esc(f['subtype'])}
&middot; analysed {esc(metrics['tool']['analyzed_utc'])}</div>{notes}
<div class="banner">{BANNER}</div>
<div class="cards">{_headline_cards(metrics, refs)}</div>
<nav><a href="#loudness">Loudness</a><a href="#peaks">Peaks &amp; integrity</a>
<a href="#dynamics">Dynamics</a><a href="#spectral">Spectral</a>
<a href="#stereo">Stereo</a><a href="#references">References</a></nav>

<section id="loudness"><h2>Loudness</h2>
<p class="section-note">{esc(section_note('loudness'))}</p>
{_loudness_section(metrics, refs)}</section>

<section id="peaks"><h2>Peaks &amp; integrity</h2>
<p class="section-note">{esc(section_note('peaks'))}</p>
{_peaks_section(metrics, refs)}</section>

<section id="dynamics"><h2>Dynamics</h2>
<p class="section-note">{esc(note('envelope_depth'))}</p>
{_dynamics_section(metrics, refs)}</section>

<section id="spectral"><h2>Spectral</h2>
<p class="section-note">{esc(section_note('spectral'))}</p>
{_spectral_section(metrics, refs)}</section>

<section id="stereo"><h2>Stereo</h2>
<p class="section-note">{esc(section_note('stereo'))}</p>
{_stereo_section(metrics, refs)}</section>

<section id="references"><h2>References</h2>
<p class="section-note">{esc(section_note('references'))}</p>
{_references_section(refs)}</section>
"""
    page = _page(f"{f['stem']} - measurement report", body, metrics["tool"])
    if out_path is not None:
        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(page, encoding="utf-8")
    return page
