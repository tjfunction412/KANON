"""Spectral and stereo measurement: bands, LTAS, tilt, width, sibilance."""

from collections import OrderedDict

import numpy as np
import scipy.signal as sig

from .audio import (AMP_FLOOR, Audio, ENV_HOP_MS, activity, amp_to_db,
                    band_envelope_window_ms, bandpass_sos, correlation_from_ms,
                    crest_db, depth_stats, envelope_db, envelope_db_window,
                    lowpass_sos, rms, width_db_from_ms)

# Mastering band set. Not the DnB band set: these edges are the ones an
# engineer actually reaches for on a mastering EQ, and the nicknames are the
# words used in the room.
BANDS = OrderedDict([
    ("sub",      {"range": (20.0, 60.0),      "label": "Sub",       "nickname": "weight you feel"}),
    ("low",      {"range": (60.0, 150.0),     "label": "Low",       "nickname": "bass body"}),
    ("lowmid",   {"range": (150.0, 400.0),    "label": "Low-mid",   "nickname": "the mud window"}),
    ("mid",      {"range": (400.0, 2000.0),   "label": "Mid",       "nickname": "vocals and instrument core"}),
    ("presence", {"range": (2000.0, 5000.0),  "label": "Presence",  "nickname": "the harshness window"}),
    ("high",     {"range": (5000.0, 10000.0), "label": "High",      "nickname": "sibilance and pick attack"}),
    ("air",      {"range": (10000.0, 20000.0), "label": "Air",      "nickname": "top-end sheen"}),
])

LOW_CORR_FC = 150.0        # mono-compatibility crossover for the low end
BAND_PRESENCE_RANGE_DB = 40.0   # a band this far under its own p95 is absent
WELCH_NPERSEG = 16384

LTAS_FMIN = 20.0
LTAS_FMAX = 20000.0
LTAS_POINTS_PER_OCT = 12   # grid resolution
LTAS_SMOOTH_OCT = 1.0 / 6  # smoothing width
TILT_RANGE = (100.0, 10000.0)

SIBILANCE_BAND = "high"    # 5-10 kHz
SIBILANCE_HOP_MS = 20.0
SIBILANCE_EVENT_DB = 6.0   # how far above the band median counts as an event


# ---------------------------------------------------------------- band energies

def band_energy_rel_total(mono: np.ndarray, sr: int) -> dict:
    """Band energies in dB relative to the whole-spectrum energy."""
    nperseg = min(WELCH_NPERSEG, len(mono))
    f, pxx = sig.welch(mono, sr, nperseg=max(256, nperseg))
    total = float(np.trapezoid(pxx, f))
    total = total if total > 0 else 1e-20
    out = {}
    for name, spec in BANDS.items():
        lo, hi = spec["range"]
        m = (f >= lo) & (f < hi)
        energy = float(np.trapezoid(pxx[m], f[m])) if m.sum() > 1 else 0.0
        out[name] = round(float(10.0 * np.log10(max(energy, 1e-20) / total)), 1)
    return out


def measure_bands(audio: Audio, act: dict | None = None) -> dict:
    """Per-band crest, temporal depth, stereo width and L/R correlation.

    Mid and side are filtered once per band; left/right correlation is then
    derived from their second moments rather than filtering four signals.
    Level and depth statistics use only the frames where the track is playing
    (see :func:`core.audio.activity`).
    """
    sr = audio.sr
    mid = audio.mid
    side = audio.side
    if act is None:
        act = activity(mid, sr)
    frames, samples = act["frames"], act["samples"]
    energies = band_energy_rel_total(mid[samples], sr)

    bands = OrderedDict()
    for name, spec in BANDS.items():
        lo, hi = spec["range"]
        sos = bandpass_sos(lo, hi, sr)
        m_band = sig.sosfilt(sos, mid)
        s_band = sig.sosfilt(sos, side)

        win_ms = band_envelope_window_ms(lo)
        env = envelope_db_window(m_band, sr, win_ms, ENV_HOP_MS)
        n = min(env.size, frames.size)
        env, playing = env[:n], frames[:n]

        # Second gate, this one per band: a breakdown with no bass in it would
        # otherwise put 60 dB into the sub band's "depth", which would be a
        # measurement of the arrangement, not of the band's dynamics. Frames
        # where the band is effectively absent are counted separately.
        present = playing & (env > np.percentile(env[playing], 95)
                             - BAND_PRESENCE_RANGE_DB)
        if present.sum() < max(10, int(0.02 * playing.sum())):
            present = playing
        depth = depth_stats(env[present])
        presence_fraction = float(present.sum()) / max(int(playing.sum()), 1)

        m_band = m_band[samples]
        s_band = s_band[samples]

        bands[name] = {
            "label": spec["label"],
            "nickname": spec["nickname"],
            "range_hz": [lo, hi],
            "envelope_window_ms": round(win_ms, 1),
            "energy_rel_total_db": energies[name],
            "rms_dbfs": round(amp_to_db(rms(m_band)), 1),
            "peak_dbfs": round(amp_to_db(np.max(np.abs(m_band)) if m_band.size else 0.0), 1),
            "crest_db": round(crest_db(m_band), 1),
            "depth_p95_minus_p5_db": round(depth["p95_minus_p5"], 1),
            "depth_p99_minus_p1_db": round(depth["p99_minus_p1"], 1),
            "depth_max_minus_p1_db": round(depth["max_minus_p1"], 1),
            "presence_fraction": round(presence_fraction, 3),
            "presence_range_db": BAND_PRESENCE_RANGE_DB,
            "width_side_minus_mid_db": round(width_db_from_ms(m_band, s_band), 1),
            "correlation": round(correlation_from_ms(m_band, s_band), 3),
        }
        del m_band, s_band, env
    return bands


# ---------------------------------------------------------------- LTAS + tilt

def measure_ltas(mono: np.ndarray, sr: int) -> dict:
    """Long-term average spectrum on a log grid, smoothed to 1/6 octave.

    ``db_norm`` is the same curve with the track's own broadband level removed,
    so two tracks at different loudnesses can be overlaid and only their tonal
    balance differs.
    """
    nperseg = min(WELCH_NPERSEG, len(mono))
    f, pxx = sig.welch(mono, sr, nperseg=max(256, nperseg))
    total = float(np.trapezoid(pxx, f))
    total = total if total > 0 else 1e-20

    fmax = min(LTAS_FMAX, sr / 2.0 * 0.95)
    n_oct = np.log2(fmax / LTAS_FMIN)
    n_points = int(np.floor(n_oct * LTAS_POINTS_PER_OCT)) + 1
    centers = LTAS_FMIN * 2.0 ** (np.arange(n_points) / LTAS_POINTS_PER_OCT)

    half = 2.0 ** (LTAS_SMOOTH_OCT / 2.0)
    values = np.empty(n_points)
    for i, fc in enumerate(centers):
        m = (f >= fc / half) & (f <= fc * half)
        if m.sum() >= 1:
            values[i] = float(np.mean(pxx[m]))
        else:
            values[i] = float(np.interp(fc, f, pxx))

    db = 10.0 * np.log10(np.maximum(values, 1e-20))
    db_norm = db - 10.0 * np.log10(total)

    return {
        "freqs_hz": [round(float(c), 1) for c in centers],
        "db": [round(float(v), 2) for v in db],
        "db_norm": [round(float(v), 2) for v in db_norm],
        "smoothing_octave": "1/6",
        "points_per_octave": LTAS_POINTS_PER_OCT,
    }


def spectral_tilt(ltas: dict) -> dict:
    """Straight-line fit of the LTAS in dB per octave over 100 Hz - 10 kHz."""
    f = np.asarray(ltas["freqs_hz"], dtype=float)
    db = np.asarray(ltas["db_norm"], dtype=float)
    m = (f >= TILT_RANGE[0]) & (f <= TILT_RANGE[1])
    if m.sum() < 4:
        return {"db_per_octave": None, "range_hz": list(TILT_RANGE), "fit_r2": None}

    x = np.log2(f[m])
    y = db[m]
    slope, intercept = np.polyfit(x, y, 1)
    pred = slope * x + intercept
    ss_res = float(np.sum((y - pred) ** 2))
    ss_tot = float(np.sum((y - y.mean()) ** 2)) or 1e-20
    return {
        "db_per_octave": round(float(slope), 2),
        "range_hz": list(TILT_RANGE),
        "fit_r2": round(float(1.0 - ss_res / ss_tot), 3),
    }


# ---------------------------------------------------------------- stereo

def measure_stereo(audio: Audio) -> dict:
    """Whole-track correlation and width, plus the low-band correlation."""
    sr = audio.sr
    mid, side = audio.mid, audio.side

    sos = lowpass_sos(LOW_CORR_FC, sr)
    m_low = sig.sosfilt(sos, mid)
    s_low = sig.sosfilt(sos, side)

    return {
        "correlation_full_band": round(correlation_from_ms(mid, side), 3),
        "correlation_below_150hz": round(correlation_from_ms(m_low, s_low), 3),
        "width_side_minus_mid_db": round(width_db_from_ms(mid, side), 1),
        "low_width_side_minus_mid_db": round(width_db_from_ms(m_low, s_low), 1),
        "side_rms_dbfs": round(amp_to_db(rms(side)), 1),
        "mid_rms_dbfs": round(amp_to_db(rms(mid)), 1),
        "low_crossover_hz": LOW_CORR_FC,
        "source_is_mono": bool(audio.is_mono_source
                               or float(np.max(np.abs(side))) < AMP_FLOOR),
    }


# ---------------------------------------------------------------- sibilance

def measure_sibilance(audio: Audio) -> dict:
    """How far the 5-10 kHz band jumps above its own average, and above the
    rest of the mix, on its loudest moments."""
    sr = audio.sr
    mid = audio.mid
    lo, hi = BANDS[SIBILANCE_BAND]["range"]
    band = sig.sosfilt(bandpass_sos(lo, hi, sr), mid)

    band_env = envelope_db(band, sr, SIBILANCE_HOP_MS)
    full_env = envelope_db(mid, sr, SIBILANCE_HOP_MS)
    n = min(len(band_env), len(full_env))
    band_env, full_env = band_env[:n], full_env[:n]

    # Frames where the mix is essentially silent make the ratio meaningless.
    active = full_env > (np.percentile(full_env, 95) - 40.0)
    if active.sum() < 10:
        active = np.ones(n, dtype=bool)
    b = band_env[active]
    ratio = (band_env - full_env)[active]

    median = float(np.median(b))
    # Count bursts, not frames: one long "sss" is one event, not forty.
    hot = band_env > median + SIBILANCE_EVENT_DB
    hot &= active
    bursts = int(np.sum(hot[1:] & ~hot[:-1])) + int(bool(hot[:1].any()))
    active_minutes = max(active.sum() * SIBILANCE_HOP_MS / 60000.0, 1e-6)

    return {
        "band_hz": [lo, hi],
        "frame_ms": SIBILANCE_HOP_MS,
        "band_p99_over_median_db": round(float(np.percentile(b, 99) - median), 1),
        "band_max_over_median_db": round(float(np.max(b) - median), 1),
        "ratio_p99_over_median_db": round(
            float(np.percentile(ratio, 99) - np.median(ratio)), 1),
        "band_rel_mix_median_db": round(float(np.median(ratio)), 1),
        "bursts_per_minute": round(bursts / active_minutes, 1),
        "burst_threshold_db": SIBILANCE_EVENT_DB,
    }
