"""Orchestrator: one audio file in, one JSON-able metrics dict out.

CLI (milestone 1, no UI required)::

    python -m core.analyze "track.wav"
    python -m core.analyze *.wav --out analysis/
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import RULER_VERSION, TOOL_NAME, TOOL_VERSION
from .audio import (Audio, ENV_HOP_MS, activity, crest_db, depth_stats,
                    load_audio)
from .loudness import add_peak_relative, measure_loudness, mono_fold_delta
from .peaks import measure_hum, measure_noise_floor, measure_peaks
from .spectral import (BANDS, measure_bands, measure_ltas, measure_sibilance,
                       measure_stereo, spectral_tilt)

# Steps are reported through ``progress`` so the GUI can move a bar without
# knowing anything about the measurement code.
STEPS = ("load", "loudness", "peaks", "noise", "spectral", "stereo", "summary")


def analyze(path, progress=None, role: str = "track") -> dict:
    """Measure one file. ``progress(fraction, label)`` is optional."""
    path = Path(path)

    def step(i, label):
        if progress is not None:
            progress(i / len(STEPS), label)

    step(0, "loading")
    audio = load_audio(path)

    step(1, "loudness")
    loudness = measure_loudness(audio)

    step(2, "peaks")
    peaks = measure_peaks(audio)
    add_peak_relative(loudness, peaks["true_peak_dbtp"]["max"])

    step(3, "noise floor and hum")
    noise, quiet = measure_noise_floor(audio)
    hum = measure_hum(audio, quiet)
    del quiet

    step(4, "spectrum")
    # One activity mask for every envelope statistic in the report, so depth,
    # crest and spectrum all describe the same stretch of music.
    act = activity(audio.mono, audio.sr)
    bands = measure_bands(audio, act)
    ltas = measure_ltas(audio.mono[act["samples"]], audio.sr)
    tilt = spectral_tilt(ltas)
    sibilance = measure_sibilance(audio)

    step(5, "stereo")
    stereo = measure_stereo(audio)
    stereo["mono_fold"] = mono_fold_delta(
        audio, loudness.get("lufs_integrated_own_gating"))

    step(6, "summary")
    active_mono = audio.mono[act["samples"]]
    active_env = act["env_db"][act["frames"]]
    dynamics = {
        "crest_db": round(crest_db(active_mono), 1),
        "envelope_depth": {k: round(v, 1)
                           for k, v in depth_stats(active_env).items()},
        "envelope_hop_ms": ENV_HOP_MS,
        "analysis_window": {
            "active_fraction": round(act["active_fraction"], 3),
            "active_seconds": round(
                float(act["frames"].sum()) * ENV_HOP_MS / 1000.0, 1),
            "threshold_db_below_p95": act["range_db"],
        },
    }
    del active_mono, active_env

    metrics = {
        "tool": {
            "name": TOOL_NAME,
            "version": TOOL_VERSION,
            "ruler": RULER_VERSION,
            "analyzed_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ"),
        },
        "file": {
            "name": path.name,
            "stem": path.stem,
            "path": str(path.resolve()),
            "role": role,
            "duration_s": round(audio.duration_s, 2),
            "duration_hms": _hms(audio.duration_s),
            "sample_rate": audio.sr,
            "channels": audio.source_channels,
            "subtype": audio.subtype,
            "notes": list(audio.notes),
        },
        "loudness": loudness,
        "peaks": peaks,
        "noise_floor": noise,
        "hum": hum,
        "dynamics": dynamics,
        "spectral": {
            "bands": bands,
            "ltas": ltas,
            "tilt": tilt,
            "sibilance": sibilance,
        },
        "stereo": stereo,
    }
    metrics["headline"] = headline_metrics(metrics)
    if progress is not None:
        progress(1.0, "done")
    return metrics


def _hms(seconds: float) -> str:
    seconds = int(round(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


# ---------------------------------------------------------------- headline set

# (key, label, unit, decimals) — the columns of the album table and the
# quantities every per-track report compares against the references.
HEADLINE_SPEC = [
    ("lufs_integrated", "Integrated loudness", "LUFS", 1),
    ("lufs_max_short_term", "Max short-term", "LUFS", 1),
    ("lra_lu", "Loudness range", "LU", 1),
    ("true_peak_dbtp", "True peak", "dBTP", 2),
    ("sample_peak_dbfs", "Sample peak", "dBFS", 2),
    ("plr_db", "PLR", "dB", 1),
    ("psr_db", "PSR", "dB", 1),
    ("crest_db", "Crest factor", "dB", 1),
    ("depth_p95_minus_p5_db", "Envelope depth (p95-p5)", "dB", 1),
    ("tilt_db_per_octave", "Spectral tilt", "dB/oct", 2),
    ("correlation_full_band", "Correlation", "", 3),
    ("correlation_below_150hz", "Correlation <150 Hz", "", 3),
    ("width_side_minus_mid_db", "Width (side-mid)", "dB", 1),
    ("mono_fold_delta_db", "Mono-fold delta", "dB", 2),
    ("noise_floor_dbfs", "Noise floor", "dBFS", 1),
    ("hum_prominence_db", "Hum prominence", "dB", 1),
    ("sibilance_p99_over_median_db", "Sibilance peak", "dB", 1),
]

BAND_HEADLINE_SPEC = [
    (f"band_{name}_db", f"{spec['label']} energy", "dB", 1)
    for name, spec in BANDS.items()
]


def headline_metrics(metrics: dict) -> dict:
    """Flatten the numbers that the album table and reference deltas use."""
    loud = metrics["loudness"]
    peaks = metrics["peaks"]
    stereo = metrics["stereo"]
    spec = metrics["spectral"]

    out = {
        "lufs_integrated": loud.get("lufs_integrated"),
        "lufs_max_short_term": loud.get("lufs_max_short_term"),
        "lra_lu": loud.get("lra_lu"),
        "true_peak_dbtp": peaks["true_peak_dbtp"]["max"],
        "sample_peak_dbfs": peaks["sample_peak_dbfs"]["max"],
        "plr_db": loud.get("plr_db"),
        "psr_db": loud.get("psr_db"),
        "crest_db": metrics["dynamics"]["crest_db"],
        "depth_p95_minus_p5_db": metrics["dynamics"]["envelope_depth"]["p95_minus_p5"],
        "tilt_db_per_octave": spec["tilt"]["db_per_octave"],
        "correlation_full_band": stereo["correlation_full_band"],
        "correlation_below_150hz": stereo["correlation_below_150hz"],
        "width_side_minus_mid_db": stereo["width_side_minus_mid_db"],
        "mono_fold_delta_db": stereo["mono_fold"]["mono_fold_delta_db"],
        "noise_floor_dbfs": metrics["noise_floor"].get("rms_dbfs"),
        "hum_prominence_db": metrics["hum"].get("strongest_family_mean_prominence_db"),
        "sibilance_p99_over_median_db": spec["sibilance"]["band_p99_over_median_db"],
    }
    for name in BANDS:
        out[f"band_{name}_db"] = spec["bands"][name]["energy_rel_total_db"]
    return out


# ---------------------------------------------------------------- JSON safety

def to_jsonable(obj):
    """numpy scalars/arrays -> plain Python, and NaN/inf -> None."""
    if isinstance(obj, dict):
        return {k: to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return [to_jsonable(v) for v in obj.tolist()]
    if isinstance(obj, (np.floating, float)):
        value = float(obj)
        return value if np.isfinite(value) else None
    if isinstance(obj, (np.integer, int)) and not isinstance(obj, bool):
        return int(obj)
    if isinstance(obj, (np.bool_, bool)):
        return bool(obj)
    return obj


# ---------------------------------------------------------------- CLI

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m core.analyze",
        description="Measure audio files and print the metrics as JSON. "
                    "Measurements only - this tool never recommends anything.")
    ap.add_argument("files", nargs="+", help="audio files to measure")
    ap.add_argument("--out", metavar="DIR",
                    help="also write <stem>__metrics.json into DIR")
    ap.add_argument("--compact", action="store_true",
                    help="single-line JSON instead of indented")
    ap.add_argument("--quiet", action="store_true",
                    help="do not print the JSON to stdout")
    args = ap.parse_args(argv)

    outdir = Path(args.out) if args.out else None
    if outdir:
        outdir.mkdir(parents=True, exist_ok=True)

    results = []
    failures = 0
    for name in args.files:
        path = Path(name)
        try:
            def progress(fraction, label, _p=path):
                print(f"  [{fraction:5.0%}] {_p.name}: {label}", file=sys.stderr)

            metrics = to_jsonable(analyze(path, progress=progress))
        except Exception as exc:
            print(f"FAILED {name}: {exc}", file=sys.stderr)
            failures += 1
            continue
        results.append(metrics)
        if outdir:
            target = outdir / f"{path.stem}__metrics.json"
            target.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
            print(f"  wrote {target}", file=sys.stderr)

    if not args.quiet and results:
        payload = results[0] if len(results) == 1 else results
        print(json.dumps(payload, indent=None if args.compact else 2))

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
