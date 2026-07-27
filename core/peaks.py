"""Peaks and signal integrity: true peak, clipping, DC, noise floor, hum."""

import numpy as np
import scipy.signal as sig

from .audio import Audio, amp_to_db, rms

# BS.1770-4 Annex 2: at 44.1/48 kHz oversample by at least 4x before looking
# for the peak; above that the inter-sample error is small enough for 2x.
TRUE_PEAK_MIN_RATE = 4 * 44100

# A sample is "at full scale" this close to 1.0. 16-bit full scale is exactly
# 1.0 after float conversion; the epsilon covers float rounding and material
# that was normalised to just under 0 dBFS.
CLIP_THRESHOLD = 0.99997          # about -0.00026 dBFS
CLIP_RUN_SAMPLES = 3              # consecutive samples before a run counts

NOISE_WINDOW_MS = 400.0
NOISE_PERCENTILE = 5.0            # the quietest 5% of windows
NOISE_MIN_WINDOWS = 4

HUM_LINES = {
    "50": [50.0, 100.0, 150.0, 200.0],
    "60": [60.0, 120.0, 180.0, 240.0],
}
HUM_NFFT = 1 << 16                # ~0.67 Hz bins at 44.1 kHz
HUM_NEIGHBOUR_HZ = 12.0           # half-width of the comparison neighbourhood
HUM_EXCLUDE_HZ = 2.5              # bins this close to the line are the line


# ---------------------------------------------------------------- true peak

def _oversample_factor(sr: int) -> int:
    factor = 1
    while sr * factor < TRUE_PEAK_MIN_RATE:
        factor *= 2
    return max(factor, 2)


def _upsampled_peak(x: np.ndarray, up: int,
                    chunk: int = 1 << 20, pad: int = 512) -> float:
    """Max |x| after ``up``-times polyphase upsampling, in bounded memory.

    A 4-minute track upsampled 4x would be a 400 MB array per channel, so the
    signal is walked in chunks with enough overlap that the interpolation
    filter is fully settled before any sample is trusted.
    """
    n = len(x)
    if n == 0:
        return 0.0
    peak = 0.0
    start = 0
    while start < n:
        stop = min(n, start + chunk)
        a = max(0, start - pad)
        b = min(n, stop + pad)
        # float32 is ~1e-7 relative: far finer than the 0.01 dB this reading
        # is quoted to, and half the memory traffic of float64.
        seg = sig.resample_poly(x[a:b].astype(np.float32), up, 1)
        lo = (start - a) * up
        hi = lo + (stop - start) * up
        if hi > lo:
            peak = max(peak, float(np.max(np.abs(seg[lo:hi]))))
        start = stop
    return peak


def measure_peaks(audio: Audio) -> dict:
    """Sample peak, true peak, clipping and DC offset."""
    up = _oversample_factor(audio.sr)
    channels = {"left": audio.left, "right": audio.right}

    sample_peak = {k: amp_to_db(np.max(np.abs(v))) for k, v in channels.items()}
    true_peak = {k: amp_to_db(_upsampled_peak(v, up)) for k, v in channels.items()}

    # Clipping: runs of consecutive at-full-scale samples in either channel.
    clip = _clip_stats(audio)

    dc = {}
    for k, v in channels.items():
        mean = float(np.mean(v))
        dc[f"{k}_offset"] = round(mean, 8)
        dc[f"{k}_dbfs"] = round(amp_to_db(abs(mean)), 1)
        dc[f"{k}_pct_of_full_scale"] = round(abs(mean) * 100.0, 4)

    return {
        "sample_peak_dbfs": {k: round(v, 2) for k, v in sample_peak.items()}
        | {"max": round(max(sample_peak.values()), 2)},
        "true_peak_dbtp": {k: round(v, 2) for k, v in true_peak.items()}
        | {"max": round(max(true_peak.values()), 2)},
        "true_peak_oversampling": up,
        "intersample_excess_db": round(
            max(true_peak.values()) - max(sample_peak.values()), 2),
        "clipping": clip,
        "dc_offset": dc,
    }


def _clip_stats(audio: Audio) -> dict:
    total_runs = 0
    total_samples = 0
    longest = 0
    per_channel = {}
    for name, x in (("left", audio.left), ("right", audio.right)):
        at_fs = np.abs(x) >= CLIP_THRESHOLD
        runs, run_lengths = _runs(at_fs)
        long_runs = run_lengths[run_lengths >= CLIP_RUN_SAMPLES]
        per_channel[name] = {
            "at_full_scale_samples": int(at_fs.sum()),
            "runs": int(long_runs.size),
            "longest_run_samples": int(run_lengths.max()) if run_lengths.size else 0,
        }
        total_runs += int(long_runs.size)
        total_samples += int(long_runs.sum())
        longest = max(longest, per_channel[name]["longest_run_samples"])
        del runs
    return {
        "threshold_dbfs": round(amp_to_db(CLIP_THRESHOLD), 4),
        "min_run_samples": CLIP_RUN_SAMPLES,
        "runs": total_runs,
        "clipped_samples": total_samples,
        "longest_run_samples": longest,
        "longest_run_ms": round(longest / audio.sr * 1000.0, 3),
        "per_channel": per_channel,
    }


def _runs(mask: np.ndarray):
    """Start indices and lengths of True runs in a boolean array."""
    if mask.size == 0 or not mask.any():
        return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.int64)
    padded = np.concatenate(([False], mask, [False]))
    edges = np.flatnonzero(padded[1:] != padded[:-1])
    starts = edges[0::2]
    stops = edges[1::2]
    return starts, stops - starts


# ---------------------------------------------------------------- noise floor

def measure_noise_floor(audio: Audio):
    """RMS and spectrum of the quietest windows in the track.

    Returns ``(metrics, quiet_samples)``; the concatenated quiet samples are
    handed on to the hum analysis, which wants the same material.
    """
    sr = audio.sr
    mono = audio.mono
    win = max(1, int(round(NOISE_WINDOW_MS / 1000.0 * sr)))
    n_win = len(mono) // win
    if n_win < NOISE_MIN_WINDOWS:
        return {
            "window_ms": NOISE_WINDOW_MS,
            "percentile": NOISE_PERCENTILE,
            "rms_dbfs": None,
            "quiet_window_count": 0,
            "quiet_seconds": 0.0,
            "spectrum_rel_total_db": None,
            "note": "track too short for a noise-floor estimate",
        }, np.empty(0)

    frames = mono[: n_win * win].reshape(n_win, win)
    frame_rms = np.sqrt(np.mean(np.square(frames), axis=1))
    frame_db = 20.0 * np.log10(np.maximum(frame_rms, 1e-12))

    # Digital black (leader/tail silence) is not a noise floor; it is nothing.
    audible = frame_db > -110.0
    candidates = frame_db[audible]
    if candidates.size < NOISE_MIN_WINDOWS:
        candidates = frame_db
        audible = np.ones_like(frame_db, dtype=bool)

    cutoff = float(np.percentile(candidates, NOISE_PERCENTILE))
    quiet_mask = audible & (frame_db <= cutoff)
    if quiet_mask.sum() < NOISE_MIN_WINDOWS:
        order = np.argsort(frame_db)
        quiet_mask = np.zeros_like(frame_db, dtype=bool)
        quiet_mask[order[:NOISE_MIN_WINDOWS]] = True

    quiet = frames[quiet_mask].reshape(-1)
    floor_db = amp_to_db(rms(quiet))

    # Broad spectral shape of the floor: hiss, rumble and hum sit in different
    # places, and the shape is what tells them apart.
    f, pxx = sig.welch(quiet, sr, nperseg=min(8192, max(256, len(quiet) // 8)))
    total = float(np.trapezoid(pxx, f)) or 1e-20
    shape = {}
    for label, (lo, hi) in (("below_100hz", (0.0, 100.0)),
                            ("100hz_1khz", (100.0, 1000.0)),
                            ("1k_5khz", (1000.0, 5000.0)),
                            ("above_5khz", (5000.0, sr / 2.0))):
        m = (f >= lo) & (f < hi)
        e = float(np.trapezoid(pxx[m], f[m])) if m.sum() > 1 else 0.0
        shape[label] = round(float(10.0 * np.log10(max(e, 1e-20) / total)), 1)

    return {
        "window_ms": NOISE_WINDOW_MS,
        "percentile": NOISE_PERCENTILE,
        "rms_dbfs": round(floor_db, 1),
        "quiet_window_count": int(quiet_mask.sum()),
        "quiet_seconds": round(float(quiet_mask.sum() * win / sr), 1),
        "spectrum_rel_total_db": shape,
    }, quiet


# ---------------------------------------------------------------- hum

def measure_hum(audio: Audio, quiet: np.ndarray | None = None) -> dict:
    """Narrowband energy at the mains frequencies and their harmonics.

    Measured on the quietest windows when there are enough of them, because in
    a full mix the 50/60 Hz bins are also full of bass guitar and kick drum.
    """
    sr = audio.sr
    if quiet is not None and len(quiet) >= HUM_NFFT:
        x = quiet
        basis = "quietest windows"
    else:
        x = audio.mono
        basis = "whole track"

    nperseg = min(HUM_NFFT, len(x))
    if nperseg < 4096:
        return {"basis": basis, "lines": {}, "families": {},
                "note": "not enough material for narrowband hum analysis"}

    f, pxx = sig.welch(x, sr, nperseg=nperseg, noverlap=nperseg // 2,
                       window="hann")

    lines = {}
    families = {}
    for family, freqs in HUM_LINES.items():
        prominences = []
        for target in freqs:
            if target >= sr / 2.0:
                continue
            near = np.abs(f - target) <= HUM_EXCLUDE_HZ
            neigh = (np.abs(f - target) <= HUM_NEIGHBOUR_HZ) & ~near
            if near.sum() == 0 or neigh.sum() < 4:
                continue
            line_p = float(np.max(pxx[near]))
            floor_p = float(np.median(pxx[neigh]))
            prom = 10.0 * np.log10(max(line_p, 1e-20) / max(floor_p, 1e-20))
            lines[f"{target:g}hz"] = {
                "prominence_db": round(float(prom), 1),
                "level_dbfs": round(float(10.0 * np.log10(max(line_p, 1e-20))), 1),
            }
            prominences.append(prom)
        families[family] = {
            "harmonics_measured": len(prominences),
            "mean_prominence_db": round(float(np.mean(prominences)), 1) if prominences else None,
            "max_prominence_db": round(float(np.max(prominences)), 1) if prominences else None,
        }

    strongest = None
    best = -999.0
    for family, stats in families.items():
        value = stats.get("mean_prominence_db")
        if value is not None and value > best:
            best, strongest = value, family

    return {
        "basis": basis,
        "resolution_hz": round(float(sr / nperseg), 2),
        "neighbourhood_hz": HUM_NEIGHBOUR_HZ,
        "lines": lines,
        "families": families,
        "strongest_family_hz": int(strongest) if strongest else None,
        "strongest_family_mean_prominence_db": round(best, 1) if strongest else None,
    }
