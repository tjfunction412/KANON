"""Ruler checks for the measurement core.

Synthetic signals with known answers, plus a cross-check of our own BS.1770
gating against pyloudnorm on the same material. Run it after any change to
``core``::

    python tests/selftest.py [optional real audio files...]
"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.audio import (Audio, activity, correlation_from_ms, crest_db,
                        width_db_from_ms)
from core.loudness import (_block_loudness, _gated_integrated, MOMENTARY_S,
                           BLOCK_HOP_S, k_weighted, measure_loudness,
                           pyloudnorm_integrated)
from core.peaks import measure_peaks
from core.spectral import measure_bands, measure_ltas, spectral_tilt

SR = 44100
FAILURES = []


def check(name, condition, detail=""):
    status = "ok  " if condition else "FAIL"
    print(f"  [{status}] {name}{'  ' + detail if detail else ''}")
    if not condition:
        FAILURES.append(name)


def synth(y, sr=SR, name="synth"):
    return Audio(path=Path(f"{name}.wav"), y=np.ascontiguousarray(y),
                 sr=sr, source_channels=2)


def sine(freq, seconds, amp=1.0, sr=SR, phase=0.0):
    t = np.arange(int(seconds * sr)) / sr
    return amp * np.sin(2 * np.pi * freq * t + phase)


# ---------------------------------------------------------------- loudness

def test_loudness_agreement():
    print("loudness: own gating vs pyloudnorm")
    rng = np.random.default_rng(7)
    for label, y in (
        ("1 kHz sine -20 dBFS", np.column_stack([sine(1000, 20, 0.1)] * 2)),
        ("pink-ish noise", np.column_stack([
            np.cumsum(rng.normal(0, 1, SR * 20)) * 1e-4] * 2)),
        ("noise with silence", np.column_stack([
            np.concatenate([rng.normal(0, 0.05, SR * 10),
                            np.zeros(SR * 5),
                            rng.normal(0, 0.2, SR * 10)])] * 2)),
    ):
        audio = synth(np.clip(y, -1, 1))
        ours = measure_loudness(audio)
        mine = ours["lufs_integrated_own_gating"]
        theirs = pyloudnorm_integrated(audio)
        check(f"  {label}", abs(mine - theirs) < 0.1,
              f"ours {mine:.2f} / pyloudnorm {theirs:.2f} LUFS")


def test_gating_behaviour():
    print("loudness: gating and range")
    rng = np.random.default_rng(3)
    loud = rng.normal(0, 0.2, SR * 15)
    quiet = rng.normal(0, 0.02, SR * 15)          # 20 dB below
    y = np.column_stack([np.concatenate([loud, quiet])] * 2)
    m = measure_loudness(synth(y))
    check("  LRA sees a 20 dB level change", 15.0 < m["lra_lu"] < 25.0,
          f"LRA {m['lra_lu']:.1f} LU")
    check("  max short-term above integrated",
          m["lufs_max_short_term"] > m["lufs_integrated"])
    check("  macro curve populated", len(m["macro_curve"]["lufs"]) > 40,
          f"{len(m['macro_curve']['lufs'])} points")

    # Digital silence appended must not drag the integrated value down.
    padded = np.vstack([y, np.zeros((SR * 20, 2))])
    m2 = measure_loudness(synth(padded))
    check("  silence is gated out",
          abs(m2["lufs_integrated"] - m["lufs_integrated"]) < 0.3,
          f"{m['lufs_integrated']:.2f} -> {m2['lufs_integrated']:.2f}")


# ---------------------------------------------------------------- peaks

def test_true_peak():
    print("peaks: true peak and clipping")
    # A full-scale sine at fs/4 sampled between its crests: the samples are
    # below full scale but the reconstructed waveform is not.
    x = sine(SR / 4.0, 2.0, amp=0.9, phase=np.pi / 4)
    audio = synth(np.column_stack([x, x]))
    p = measure_peaks(audio)
    sample_pk = p["sample_peak_dbfs"]["max"]
    true_pk = p["true_peak_dbtp"]["max"]
    check("  true peak >= sample peak", true_pk >= sample_pk - 0.01,
          f"sample {sample_pk:.2f} dBFS / true {true_pk:.2f} dBTP")
    check("  intersample overshoot detected", true_pk - sample_pk > 2.0,
          f"+{true_pk - sample_pk:.2f} dB")

    # 997 Hz at -6 dBFS: nothing hidden between the samples.
    x = sine(997, 2.0, amp=0.5)
    p = measure_peaks(synth(np.column_stack([x, x])))
    check("  clean sine reads its own level",
          abs(p["true_peak_dbtp"]["max"] + 6.02) < 0.15,
          f"{p['true_peak_dbtp']['max']:.2f} dBTP")
    check("  no clipping reported", p["clipping"]["runs"] == 0)

    # Hard-clipped square-ish signal.
    x = np.clip(sine(200, 2.0, amp=2.0), -1, 1)
    p = measure_peaks(synth(np.column_stack([x, x])))
    check("  clipping runs found", p["clipping"]["runs"] > 100,
          f"{p['clipping']['runs']} runs")

    # DC offset.
    x = sine(500, 2.0, amp=0.5) + 0.1
    p = measure_peaks(synth(np.column_stack([x, x])))
    check("  DC offset measured", abs(p["dc_offset"]["left_offset"] - 0.1) < 0.01,
          f"{p['dc_offset']['left_offset']:.4f}")


# ---------------------------------------------------------------- stereo

def test_stereo_math():
    print("stereo: correlation and width")
    rng = np.random.default_rng(11)
    n = rng.normal(0, 0.2, SR * 5)
    mid = n
    zero = np.zeros_like(n)
    check("  identical channels -> +1", abs(correlation_from_ms(mid, zero) - 1.0) < 1e-6)
    check("  pure side -> -1", abs(correlation_from_ms(zero, mid) + 1.0) < 1e-6)
    half = rng.normal(0, 0.2, SR * 5)
    w = width_db_from_ms(mid, half)
    check("  equal mid/side energy -> 0 dB width", abs(w) < 0.5, f"{w:.2f} dB")


# ---------------------------------------------------------------- spectral

def test_spectral():
    print("spectral: bands, LTAS, tilt")
    rng = np.random.default_rng(5)
    white = rng.normal(0, 0.1, SR * 10)
    audio = synth(np.column_stack([white, white]))
    ltas = measure_ltas(audio.mono, SR)
    tilt = spectral_tilt(ltas)
    check("  white noise tilt near 0 dB/oct", abs(tilt["db_per_octave"]) < 0.6,
          f"{tilt['db_per_octave']:+.2f} dB/oct")

    # Pink-ish noise (1/f) should slope down about 3 dB/octave.
    pink = np.cumsum(rng.normal(0, 1, SR * 10))
    pink = pink / np.max(np.abs(pink)) * 0.5
    ltas = measure_ltas(pink, SR)
    tilt = spectral_tilt(ltas)
    check("  integrated noise slopes down", tilt["db_per_octave"] < -3.0,
          f"{tilt['db_per_octave']:+.2f} dB/oct")

    # A 1 kHz tone must land in the 'mid' band and nowhere else.
    tone = sine(1000, 5, 0.5)
    bands = measure_bands(synth(np.column_stack([tone, tone])))
    strongest = max(bands, key=lambda b: bands[b]["energy_rel_total_db"])
    check("  1 kHz tone lands in 'mid'", strongest == "mid",
          f"strongest band: {strongest}")


def test_activity_gate():
    print("activity: silence excluded from depth")
    rng = np.random.default_rng(2)
    music = rng.normal(0, 0.2, SR * 20)
    audio_clean = synth(np.column_stack([music, music]))
    padded = np.concatenate([np.zeros(SR * 5), music, np.zeros(SR * 5)])
    audio_padded = synth(np.column_stack([padded, padded]))

    a = measure_bands(audio_clean)["mid"]["depth_p95_minus_p5_db"]
    b = measure_bands(audio_padded)["mid"]["depth_p95_minus_p5_db"]
    check("  depth unchanged by leading/trailing silence", abs(a - b) < 1.0,
          f"{a:.1f} dB vs {b:.1f} dB")
    act = activity(audio_padded.mono, SR)
    check("  active fraction about 2/3",
          0.6 < act["active_fraction"] < 0.72,
          f"{act['active_fraction']:.2f}")


# ---------------------------------------------------------------- real files

def test_real_files(paths):
    from core.analyze import analyze
    print("real material")
    for p in paths:
        m = analyze(p)
        loud = m["loudness"]
        delta = abs(loud["lufs_integrated"] - loud["lufs_integrated_own_gating"])
        check(f"  {Path(p).name}: gating agrees", delta < 0.15,
              f"{loud['lufs_integrated']:.2f} vs "
              f"{loud['lufs_integrated_own_gating']:.2f} LUFS")
        check(f"  {Path(p).name}: true peak >= sample peak",
              m["peaks"]["true_peak_dbtp"]["max"]
              >= m["peaks"]["sample_peak_dbfs"]["max"] - 0.01)
        depths = [b["depth_p95_minus_p5_db"] for b in m["spectral"]["bands"].values()]
        # The per-band presence gate bounds this at 40 dB; anything at the
        # ceiling would mean the gate, not the music, is being measured.
        check(f"  {Path(p).name}: band depths plausible",
              all(0 < d < 39.5 for d in depths),
              f"{min(depths):.0f}-{max(depths):.0f} dB")
        pres = [b["presence_fraction"] for b in m["spectral"]["bands"].values()]
        check(f"  {Path(p).name}: presence fractions sane",
              all(0.2 <= v <= 1.0 for v in pres),
              f"{min(pres):.2f}-{max(pres):.2f}")


def main():
    test_loudness_agreement()
    test_gating_behaviour()
    test_true_peak()
    test_stereo_math()
    test_spectral()
    test_activity_gate()
    if len(sys.argv) > 1:
        test_real_files(sys.argv[1:])
    print()
    if FAILURES:
        print(f"{len(FAILURES)} check(s) failed:")
        for f in FAILURES:
            print(f"  - {f.strip()}")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
