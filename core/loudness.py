"""Loudness measurement: LUFS, LRA, PLR/PSR, macro-dynamics curve.

Integrated loudness is taken from pyloudnorm (the reference implementation of
ITU-R BS.1770-4). The momentary / short-term series and the loudness range are
computed here from a K-weighted signal and our own gating, because the series
is needed at 100 ms resolution across a whole track and calling a meter per
window would be several thousand redundant filter passes.

The two paths are cross-checked in ``selftest.py``: our own gated integrated
value must land within 0.1 LU of pyloudnorm's on real material.
"""

import warnings
from functools import lru_cache

import numpy as np
import scipy.signal as sig

from .audio import Audio

# ITU-R BS.1770-4 K-weighting: a high-shelf ("head effect") followed by an
# RLB high-pass. Coefficients are the standard 48 kHz analog prototypes,
# re-derived per sample rate below so 44.1/88.2/96 kHz are also correct.
_SHELF = dict(fc=1681.974450955533, gain_db=3.999843853973347, q=0.7071752369554196)
_HPF = dict(fc=38.13547087602444, q=0.5003270373238773)

MOMENTARY_S = 0.400        # BS.1770 momentary window
SHORT_TERM_S = 3.000       # BS.1770 short-term window
BLOCK_HOP_S = 0.100        # 75% overlap for momentary; fine grid for short-term
ABSOLUTE_GATE_LUFS = -70.0
RELATIVE_GATE_LU = -10.0   # integrated loudness gate
LRA_GATE_LU = -20.0        # EBU Tech 3342 loudness-range gate
LRA_LOW_PCT = 10.0
LRA_HIGH_PCT = 95.0
MACRO_CURVE_HOP_S = 0.5    # resolution stored for the macro-dynamics plot


# ---------------------------------------------------------------- K-weighting

@lru_cache(maxsize=8)
def k_weighting_sos(sr: int) -> np.ndarray:
    """Two-section SOS implementing BS.1770 K-weighting at ``sr``.

    Taken from pyloudnorm's own meter when possible. That matters: pyloudnorm
    designs the head-effect shelf at 1500 Hz / +4.0 dB where the standard's
    analog prototype sits at 1681.97 Hz / +3.9998 dB, and the two disagree by
    about 0.2 dB on tonal material. Since the reported integrated loudness is
    pyloudnorm's, every derived reading here — short-term, momentary, LRA,
    PSR — must be weighted with the same curve or the report would be quoting
    two different rulers. The spec-derived design below is the fallback.
    """
    try:
        import pyloudnorm as pyln
        filters = pyln.Meter(sr)._filters
        rows = []
        for filt in filters.values():
            b = np.asarray(filt.b, dtype=float)
            a = np.asarray(filt.a, dtype=float)
            gain = float(getattr(filt, "passband_gain", 1.0))
            rows.append(np.concatenate([b * gain, a]))
        sos = np.vstack(rows)
        if sos.shape[1] == 6:
            return sos
    except Exception:
        pass
    return _spec_k_weighting_sos(sr)


def _spec_k_weighting_sos(sr: int) -> np.ndarray:
    """K-weighting from the BS.1770-4 analog prototypes."""
    # High shelf (RBJ shelving biquad).
    a_gain = 10.0 ** (_SHELF["gain_db"] / 40.0)
    w0 = 2.0 * np.pi * _SHELF["fc"] / sr
    alpha = np.sin(w0) / (2.0 * _SHELF["q"])
    cw = np.cos(w0)
    sqa = np.sqrt(a_gain)
    b0 = a_gain * ((a_gain + 1) + (a_gain - 1) * cw + 2 * sqa * alpha)
    b1 = -2 * a_gain * ((a_gain - 1) + (a_gain + 1) * cw)
    b2 = a_gain * ((a_gain + 1) + (a_gain - 1) * cw - 2 * sqa * alpha)
    a0 = (a_gain + 1) - (a_gain - 1) * cw + 2 * sqa * alpha
    a1 = 2 * ((a_gain - 1) - (a_gain + 1) * cw)
    a2 = (a_gain + 1) - (a_gain - 1) * cw - 2 * sqa * alpha
    shelf = np.array([b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0])

    # RLB high-pass.
    w0 = 2.0 * np.pi * _HPF["fc"] / sr
    alpha = np.sin(w0) / (2.0 * _HPF["q"])
    cw = np.cos(w0)
    b0 = (1 + cw) / 2.0
    b1 = -(1 + cw)
    b2 = (1 + cw) / 2.0
    a0 = 1 + alpha
    a1 = -2 * cw
    a2 = 1 - alpha
    hpf = np.array([b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0])

    return np.vstack([shelf, hpf])


def k_weighted(y: np.ndarray, sr: int) -> np.ndarray:
    """K-weight a (n, channels) block."""
    return sig.sosfilt(k_weighting_sos(sr), y, axis=0)


# ---------------------------------------------------------------- block loudness

def _block_loudness(yk: np.ndarray, sr: int, window_s: float, hop_s: float):
    """Gated-loudness building blocks for a K-weighted signal.

    Returns (times_s, loudness_lufs, block_power). ``block_power`` is the
    channel-weighted mean square per block, kept because BS.1770 gating
    averages power, not decibels.
    """
    win = int(round(window_s * sr))
    hop = max(1, int(round(hop_s * sr)))
    n = yk.shape[0]
    if n < win:
        win = n
    if win <= 0:
        return np.empty(0), np.empty(0), np.empty(0)

    starts = np.arange(0, n - win + 1, hop, dtype=np.int64)
    if starts.size == 0:
        starts = np.array([0], dtype=np.int64)

    total = np.zeros(starts.size, dtype=np.float64)
    for ch in range(yk.shape[1]):
        cs = np.concatenate(([0.0], np.cumsum(np.square(yk[:, ch]))))
        # Channel weight G is 1.0 for left and right (BS.1770 Table 3).
        total += (cs[starts + win] - cs[starts]) / float(win)

    loudness = -0.691 + 10.0 * np.log10(np.maximum(total, 1e-20))
    times = (starts + win / 2.0) / sr
    return times, loudness, total


def _gated_integrated(loudness: np.ndarray, power: np.ndarray) -> float:
    """BS.1770 two-stage gating over momentary blocks."""
    if loudness.size == 0:
        return float("-inf")
    above_abs = loudness > ABSOLUTE_GATE_LUFS
    if not np.any(above_abs):
        return float("-inf")
    first = -0.691 + 10.0 * np.log10(max(float(np.mean(power[above_abs])), 1e-20))
    gate = above_abs & (loudness > first + RELATIVE_GATE_LU)
    if not np.any(gate):
        return float(first)
    return float(-0.691 + 10.0 * np.log10(max(float(np.mean(power[gate])), 1e-20)))


def _loudness_range(st_loudness: np.ndarray, st_power: np.ndarray) -> float:
    """EBU Tech 3342 loudness range over short-term blocks."""
    if st_loudness.size == 0:
        return 0.0
    above_abs = st_loudness > ABSOLUTE_GATE_LUFS
    if not np.any(above_abs):
        return 0.0
    mean_lufs = -0.691 + 10.0 * np.log10(
        max(float(np.mean(st_power[above_abs])), 1e-20))
    gate = above_abs & (st_loudness > mean_lufs + LRA_GATE_LU)
    kept = st_loudness[gate]
    if kept.size < 2:
        return 0.0
    return float(np.percentile(kept, LRA_HIGH_PCT)
                 - np.percentile(kept, LRA_LOW_PCT))


def pyloudnorm_integrated(audio: Audio) -> float:
    """Integrated loudness from the reference implementation."""
    import pyloudnorm as pyln
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        meter = pyln.Meter(audio.sr)
        value = float(meter.integrated_loudness(audio.y))
    return value


# ---------------------------------------------------------------- public API

def measure_loudness(audio: Audio) -> dict:
    """All loudness metrics for one track.

    ``true_peak_dbtp`` is not known here; PLR/PSR are filled in by
    :func:`add_peak_relative` once peaks.py has run.
    """
    yk = k_weighted(audio.y, audio.sr)

    m_times, m_loud, m_power = _block_loudness(
        yk, audio.sr, MOMENTARY_S, BLOCK_HOP_S)
    s_times, s_loud, s_power = _block_loudness(
        yk, audio.sr, SHORT_TERM_S, BLOCK_HOP_S)

    integrated_ref = pyloudnorm_integrated(audio)
    integrated_own = _gated_integrated(m_loud, m_power)

    def _finite(x):
        return float(x) if np.isfinite(x) else None

    audible_m = m_loud[m_loud > ABSOLUTE_GATE_LUFS]
    audible_s = s_loud[s_loud > ABSOLUTE_GATE_LUFS]

    # Macro-dynamics curve: short-term loudness decimated to a plottable grid.
    step = max(1, int(round(MACRO_CURVE_HOP_S / BLOCK_HOP_S)))
    curve_t = s_times[::step]
    curve_v = s_loud[::step]
    keep = curve_v > ABSOLUTE_GATE_LUFS
    curve_t = curve_t[keep]
    curve_v = curve_v[keep]

    return {
        "lufs_integrated": _finite(integrated_ref),
        "lufs_integrated_own_gating": _finite(integrated_own),
        "lufs_max_short_term": _finite(np.max(audible_s)) if audible_s.size else None,
        "lufs_min_short_term": _finite(np.min(audible_s)) if audible_s.size else None,
        "lufs_max_momentary": _finite(np.max(audible_m)) if audible_m.size else None,
        "lra_lu": float(_loudness_range(s_loud, s_power)),
        "short_term_p10_lufs": _finite(np.percentile(audible_s, 10)) if audible_s.size else None,
        "short_term_p95_lufs": _finite(np.percentile(audible_s, 95)) if audible_s.size else None,
        "macro_curve": {
            "hop_s": MACRO_CURVE_HOP_S,
            "window_s": SHORT_TERM_S,
            "times_s": [round(float(t), 2) for t in curve_t],
            "lufs": [round(float(v), 2) for v in curve_v],
        },
        "gating": {
            "absolute_gate_lufs": ABSOLUTE_GATE_LUFS,
            "relative_gate_lu": RELATIVE_GATE_LU,
            "lra_gate_lu": LRA_GATE_LU,
            "lra_percentiles": [LRA_LOW_PCT, LRA_HIGH_PCT],
        },
    }


def add_peak_relative(loudness: dict, true_peak_dbtp: float) -> dict:
    """PLR and PSR, which need the true-peak reading from peaks.py."""
    integrated = loudness.get("lufs_integrated")
    max_st = loudness.get("lufs_max_short_term")
    loudness["plr_db"] = (
        round(float(true_peak_dbtp - integrated), 2)
        if (integrated is not None and true_peak_dbtp is not None) else None)
    loudness["psr_db"] = (
        round(float(true_peak_dbtp - max_st), 2)
        if (max_st is not None and true_peak_dbtp is not None) else None)
    return loudness


def mono_fold_delta(audio: Audio, stereo_lufs: float | None = None) -> dict:
    """Loudness lost (or gained) when the two channels are summed to mono.

    Measured with the same K-weighted gating as the stereo reading, so the
    delta is a like-for-like loudness difference, not an RMS approximation.
    Pass ``stereo_lufs`` (our own gated value, not pyloudnorm's) to skip
    re-filtering the stereo signal.
    """
    sr = audio.sr
    if stereo_lufs is None:
        yk_stereo = k_weighted(audio.y, sr)
        _, l_st, p_st = _block_loudness(yk_stereo, sr, MOMENTARY_S, BLOCK_HOP_S)
        stereo_lufs = _gated_integrated(l_st, p_st)
        del yk_stereo

    folded = np.column_stack([audio.mid, audio.mid])
    yk_mono = k_weighted(folded, sr)
    _, l_mo, p_mo = _block_loudness(yk_mono, sr, MOMENTARY_S, BLOCK_HOP_S)
    mono_lufs = _gated_integrated(l_mo, p_mo)

    stereo_lufs = float(stereo_lufs) if stereo_lufs is not None else float("-inf")
    delta = (mono_lufs - stereo_lufs
             if np.isfinite(mono_lufs) and np.isfinite(stereo_lufs) else None)
    return {
        "stereo_lufs": round(float(stereo_lufs), 2) if np.isfinite(stereo_lufs) else None,
        "mono_fold_lufs": round(float(mono_lufs), 2) if np.isfinite(mono_lufs) else None,
        "mono_fold_delta_db": round(float(delta), 2) if delta is not None else None,
    }
