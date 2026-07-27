"""Audio loading, channel folding, and the shared DSP primitives.

The envelope / band-split primitives here are ported from the proven
recovery-analysis core (lets-make-dnb studio) with the genre logic removed.
The methodology is deliberately frozen: change it only on purpose, because
every reading in this tool is comparative.
"""

from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

import numpy as np
import scipy.signal as sig
import soundfile as sf

# Envelope resolution (ms). 5 ms is the ported value: fine enough to see a
# transient rise, coarse enough that the envelope is not just waveform.
ENV_HOP_MS = 5.0

# Floor used before every log so digital silence cannot produce -inf.
AMP_FLOOR = 1e-10

# Envelope statistics are taken over frames within this many dB of the track's
# own p95 level. Silence between songs is not a quiet moment in the music.
ACTIVE_RANGE_DB = 40.0

READABLE_EXTENSIONS = (
    ".wav", ".wave", ".flac", ".aiff", ".aif", ".aifc",
    ".mp3", ".ogg", ".oga", ".opus", ".w64", ".caf",
)


class AudioLoadError(RuntimeError):
    """Raised when a file cannot be decoded into analysable samples."""


@dataclass
class Audio:
    """One loaded track: float64 stereo samples plus identity.

    Mono sources are duplicated to two identical channels so every
    downstream measurement has a uniform shape; ``source_channels``
    remembers what was actually on disk.
    """

    path: Path
    y: np.ndarray                 # shape (n, 2), float64
    sr: int
    source_channels: int
    subtype: str = ""
    notes: list = field(default_factory=list)

    # ---------------------------------------------------------------- identity
    @property
    def name(self) -> str:
        return self.path.stem

    @property
    def n(self) -> int:
        return int(self.y.shape[0])

    @property
    def duration_s(self) -> float:
        return self.n / float(self.sr)

    @property
    def is_mono_source(self) -> bool:
        return self.source_channels == 1

    # ---------------------------------------------------------------- channels
    @property
    def left(self) -> np.ndarray:
        return self.y[:, 0]

    @property
    def right(self) -> np.ndarray:
        return self.y[:, 1]

    @cached_property
    def mid(self) -> np.ndarray:
        """Mono fold: (L+R)/2. This is what a mono system reproduces."""
        return (self.y[:, 0] + self.y[:, 1]) * 0.5

    @cached_property
    def side(self) -> np.ndarray:
        """(L-R)/2. Everything that exists only because the channels differ."""
        return (self.y[:, 0] - self.y[:, 1]) * 0.5

    # ``mono`` and ``mid`` are the same signal; both names are used in the
    # literature, so both exist here and share one cached array.
    @property
    def mono(self) -> np.ndarray:
        return self.mid


# ---------------------------------------------------------------- loading

def load_audio(path) -> Audio:
    """Read any libsndfile-supported file into an :class:`Audio`."""
    path = Path(path)
    if not path.exists():
        raise AudioLoadError(f"file not found: {path}")
    try:
        with sf.SoundFile(str(path)) as fh:
            sr = int(fh.samplerate)
            channels = int(fh.channels)
            subtype = str(fh.subtype or "")
            y = fh.read(dtype="float64", always_2d=True)
    except Exception as exc:  # soundfile raises a family of errors
        raise AudioLoadError(f"could not decode {path.name}: {exc}") from exc

    if y.size == 0:
        raise AudioLoadError(f"{path.name} contains no audio samples")

    notes = []
    if channels == 1:
        y = np.repeat(y, 2, axis=1)
    elif channels > 2:
        notes.append(
            f"file has {channels} channels; analysis used the first two")
        y = y[:, :2]

    if not np.all(np.isfinite(y)):
        bad = int((~np.isfinite(y)).sum())
        notes.append(f"{bad} non-finite samples were replaced with silence")
        y = np.nan_to_num(y, nan=0.0, posinf=0.0, neginf=0.0)

    return Audio(path=path, y=np.ascontiguousarray(y), sr=sr,
                 source_channels=channels, subtype=subtype, notes=notes)


# ---------------------------------------------------------------- scalar helpers

def amp_to_db(x) -> float:
    """Amplitude -> dB, floored so silence reads as a big negative number."""
    return float(20.0 * np.log10(max(float(x), AMP_FLOOR)))


def power_to_db(x) -> float:
    return float(10.0 * np.log10(max(float(x), AMP_FLOOR ** 2)))


def rms(x: np.ndarray) -> float:
    if x.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64))))


def rms_db(x: np.ndarray) -> float:
    return amp_to_db(rms(x))


def peak_db(x: np.ndarray) -> float:
    if x.size == 0:
        return amp_to_db(0.0)
    return amp_to_db(np.max(np.abs(x)))


def crest_db(x: np.ndarray) -> float:
    """Peak-to-RMS distance in dB: how spiky the signal is."""
    r = rms(x)
    if r <= AMP_FLOOR:
        return 0.0
    return peak_db(x) - amp_to_db(r)


# ---------------------------------------------------------------- filters

def bandpass_sos(lo: float, hi: float, sr: int, order: int = 4):
    """Butterworth band-pass as second-order sections.

    Ported unchanged from the recovery-analysis core, including the 0.95*Nyquist
    ceiling that keeps the top band legal at 44.1 kHz.
    """
    nyq = sr / 2.0
    hi = min(float(hi), nyq * 0.95)
    lo = max(float(lo), 1.0)
    if lo >= hi:
        raise ValueError(f"empty band {lo}-{hi} Hz at sr={sr}")
    return sig.butter(order, [lo / nyq, hi / nyq], btype="band", output="sos")


def lowpass_sos(fc: float, sr: int, order: int = 4):
    nyq = sr / 2.0
    return sig.butter(order, min(fc, nyq * 0.95) / nyq, btype="low",
                      output="sos")


def band_filter(x: np.ndarray, lo: float, hi: float, sr: int) -> np.ndarray:
    return sig.sosfilt(bandpass_sos(lo, hi, sr), x)


# ---------------------------------------------------------------- envelopes

def envelope_db(x: np.ndarray, sr: int, hop_ms: float = ENV_HOP_MS) -> np.ndarray:
    """RMS envelope in dBFS at ``hop_ms`` resolution. ``x`` is one channel."""
    hop = max(1, int(round(sr * hop_ms / 1000.0)))
    n = len(x) // hop
    if n == 0:
        return np.full(1, amp_to_db(rms(x)))
    frames = x[: n * hop].reshape(n, hop)
    frame_rms = np.sqrt(np.mean(np.square(frames), axis=1))
    return 20.0 * np.log10(np.maximum(frame_rms, AMP_FLOOR))


def envelope_db_window(x: np.ndarray, sr: int, win_ms: float,
                       hop_ms: float = ENV_HOP_MS) -> np.ndarray:
    """RMS envelope with a window longer than the hop, centred on each frame.

    A 5 ms window is shorter than one cycle of a 25 Hz wave, so on a low band
    it measures where the waveform happens to be rather than how loud the band
    is. Bands therefore get a window of a couple of cycles of their own bottom
    edge; the hop stays fine so transients keep their timing.
    """
    hop = max(1, int(round(sr * hop_ms / 1000.0)))
    win = max(hop, int(round(sr * win_ms / 1000.0)))
    pad = win // 2
    padded = np.pad(x, (pad, pad))
    _, mean_square = sliding_power(padded, win, hop)
    if mean_square.size == 0:
        return np.full(1, amp_to_db(rms(x)))
    return 10.0 * np.log10(np.maximum(mean_square, AMP_FLOOR ** 2))


def band_envelope_window_ms(lo_hz: float, cycles: float = 2.0,
                            floor_ms: float = 10.0,
                            ceil_ms: float = 200.0) -> float:
    """Envelope window for a band starting at ``lo_hz``: a couple of cycles."""
    return float(np.clip(cycles * 1000.0 / max(lo_hz, 1.0), floor_ms, ceil_ms))


def envelope_rate(hop_ms: float = ENV_HOP_MS) -> float:
    """Frames per second of an envelope at the given hop."""
    return 1000.0 / hop_ms


def depth_stats(env_db: np.ndarray) -> dict:
    """Temporal envelope depth: how far this band travels between its
    loud moments and its quiet moments, in dB."""
    return {
        "p99_minus_p1": float(np.percentile(env_db, 99) - np.percentile(env_db, 1)),
        "p95_minus_p5": float(np.percentile(env_db, 95) - np.percentile(env_db, 5)),
        "max_minus_p1": float(np.max(env_db) - np.percentile(env_db, 1)),
    }


def activity(mono: np.ndarray, sr: int, hop_ms: float = ENV_HOP_MS,
             range_db: float = ACTIVE_RANGE_DB) -> dict:
    """Mark the frames where the track is actually playing.

    Leading silence, gaps and fade tails would otherwise dominate every
    percentile: a band's p5 would report the room tone of the file rather than
    the quiet moments of the music. Everything within ``range_db`` of the
    track's own p95 envelope level counts as playing.
    """
    env = envelope_db(mono, sr, hop_ms)
    threshold = max(float(np.percentile(env, 95)) - range_db, -90.0)
    frames = env > threshold
    if frames.sum() < max(10, int(0.02 * frames.size)):
        frames = np.ones_like(frames, dtype=bool)
        threshold = float("-inf")

    hop = max(1, int(round(sr * hop_ms / 1000.0)))
    samples = np.repeat(frames, hop)
    if samples.size < len(mono):
        samples = np.concatenate(
            [samples, np.zeros(len(mono) - samples.size, dtype=bool)])
    return {
        "env_db": env,
        "frames": frames,
        "samples": samples[: len(mono)],
        "threshold_db": threshold,
        "hop_ms": hop_ms,
        "active_fraction": float(frames.mean()),
        "range_db": range_db,
    }


def sliding_power(x: np.ndarray, win: int, hop: int):
    """Mean-square of contiguous windows. Returns (start_indices, mean_square).

    Uses a cumulative sum, which is exact for float64 at album length and far
    cheaper than a stride trick over a 10-million-sample track.
    """
    n = len(x)
    if n < win or win <= 0:
        return np.empty(0, dtype=np.int64), np.empty(0)
    cs = np.concatenate(([0.0], np.cumsum(np.square(x, dtype=np.float64))))
    starts = np.arange(0, n - win + 1, hop, dtype=np.int64)
    ms = (cs[starts + win] - cs[starts]) / float(win)
    return starts, np.maximum(ms, 0.0)


def moments(a: np.ndarray, b: np.ndarray) -> dict:
    """Zero-mean second moments of two signals, for correlation/width math."""
    a = a - a.mean()
    b = b - b.mean()
    return {
        "aa": float(np.mean(a * a)),
        "bb": float(np.mean(b * b)),
        "ab": float(np.mean(a * b)),
    }


def correlation_from_ms(m_sig: np.ndarray, s_sig: np.ndarray) -> float:
    """L/R correlation derived from mid and side.

    L = M+S, R = M-S, so cov(L,R) = E[M^2] - E[S^2] and
    var(L/R) = E[M^2] + E[S^2] +/- 2E[MS]. Filtering M and S once per band
    therefore gives both correlation and width for half the filter passes.
    """
    mo = moments(m_sig, s_sig)
    mm, ss, ms = mo["aa"], mo["bb"], mo["ab"]
    cov = mm - ss
    var_l = mm + ss + 2.0 * ms
    var_r = mm + ss - 2.0 * ms
    denom = np.sqrt(max(var_l, 0.0) * max(var_r, 0.0))
    if denom <= 1e-20:
        return 1.0
    return float(np.clip(cov / denom, -1.0, 1.0))


def width_db_from_ms(m_sig: np.ndarray, s_sig: np.ndarray) -> float:
    """Side-to-mid energy ratio in dB. -inf-ish means fully mono."""
    e_m = float(np.mean(np.square(m_sig)))
    e_s = float(np.mean(np.square(s_sig)))
    if e_m <= AMP_FLOOR ** 2:
        return 0.0
    return float(10.0 * np.log10(max(e_s, AMP_FLOOR ** 2) / e_m))
