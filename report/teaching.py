"""One-line plain-English notes for every metric in the report.

House rule, enforced by ``tests/test_no_recommendations.py``: these lines say
what a number measures and why an engineer looks at it. They never say what
the number ought to be, never call a reading good or bad, and never suggest a
move. The reader decides; this file only teaches them what they are reading.
"""

# ---------------------------------------------------------------- sections

SECTION_NOTES = {
    "loudness": (
        "Loudness measured the way streaming platforms measure it (ITU-R "
        "BS.1770 K-weighting with gating), so these numbers describe how loud "
        "the track is perceived rather than how big the waveform looks."),
    "peaks": (
        "What the signal does at its extremes, and what sits underneath it "
        "when nothing is playing. These readings are about signal integrity: "
        "what a converter, an encoder or a quiet listening room will run into."),
    "spectral": (
        "Where the energy sits across the frequency range, how each region "
        "moves over time, and how wide it is. The band edges are the ones a "
        "mastering EQ tends to be built around."),
    "stereo": (
        "How much of the record exists only because the two channels differ, "
        "and how much of that survives a mono sum."),
    "references": (
        "Your own reference tracks, measured with this same tool. Deltas are "
        "your track minus the reference median. Single-ruler rule: only ever "
        "compare readings this tool produced - figures from other analysers "
        "are measured differently and will not line up."),
    "album": (
        "The same headline numbers for every track in sequence, with the "
        "change from one track to the next and the distance from the album "
        "median. This is the view that shows whether a record plays as one "
        "record."),
}

# ---------------------------------------------------------------- metrics

NOTES = {
    # -- loudness -----------------------------------------------------------
    "lufs_integrated":
        "Average loudness of the whole track in LUFS after BS.1770 gating - "
        "the number a streaming service reads when it decides playback level.",
    "lufs_max_short_term":
        "The loudest 3-second stretch in the track, in LUFS - usually the "
        "densest part of the arrangement, often the last chorus.",
    "lufs_min_short_term":
        "The quietest 3-second stretch that still counts as playing - the "
        "other end of the arrangement's loudness travel.",
    "lufs_max_momentary":
        "The loudest 400 ms window, in LUFS - short enough to catch a single "
        "big hit rather than a section.",
    "lra_lu":
        "Loudness range: the spread in LU between the quiet and loud parts of "
        "the track, with the extreme ends gated out so one stray moment "
        "cannot set it.",
    "plr_db":
        "Peak to Loudness Ratio: true peak minus integrated loudness - the "
        "distance between the single loudest instant and the track's average "
        "level.",
    "psr_db":
        "Peak to Short-term Ratio: true peak minus the loudest 3-second "
        "stretch - the same distance measured against the loudest section "
        "instead of the whole track.",
    "macro_curve":
        "Short-term loudness plotted across the track: the shape of the "
        "arrangement, verse by chorus, drawn as the ear hears its level.",
    "short_term_p10_lufs":
        "The level the track sits at or below for its quietest tenth of "
        "playing time, measured in 3-second windows.",
    "short_term_p95_lufs":
        "The level the track reaches in its loudest twentieth of playing "
        "time, measured in 3-second windows.",
    "lufs_integrated_own_gating":
        "The same integrated loudness computed by this tool's own gating "
        "rather than the reference library - printed as a consistency check; "
        "the two agree to a hundredth of a LU on normal material.",

    # -- peaks and integrity ------------------------------------------------
    "sample_peak_dbfs":
        "The highest individual sample value in the file, in dBFS - what a "
        "waveform display shows.",
    "true_peak_dbtp":
        "The highest level the reconstructed waveform actually reaches "
        "between samples, found by re-rendering the signal at four times the "
        "rate. Converters and lossy encoders meet this number, not the "
        "sample peak.",
    "intersample_excess_db":
        "How much higher the true peak is than the sample peak - the part of "
        "the signal that exists between the samples.",
    "true_peak_oversampling":
        "How many times the sample rate the true-peak search ran at; BS.1770 "
        "asks for at least four times at 44.1 and 48 kHz.",
    "clipping":
        "Runs of consecutive samples sitting at or above full scale. Three or "
        "more in a row means the waveform has a flat top there rather than a "
        "curve. Lossy files can decode above full scale, so a track that was "
        "flat-topped before encoding shows long runs here.",
    "clipping_runs":
        "How many separate stretches of consecutive full-scale samples the "
        "file contains.",
    "clipping_longest":
        "The longest single stretch of full-scale samples, in samples and in "
        "milliseconds - a long flat top is a different event from a stray "
        "one-sample touch.",
    "dc_offset":
        "The average sample value of each channel. Anything other than zero "
        "means the whole waveform is shifted off centre, which spends "
        "headroom without making sound.",
    "noise_floor":
        "The RMS level of the quietest 5% of 400 ms windows in the track - "
        "what is left when the music stops: room tone, preamp hiss, "
        "guitar-amp buzz, bleed.",
    "noise_floor_spectrum":
        "Where that quiet-window energy sits across the range: rumble below "
        "100 Hz, hum and bleed in the middle, hiss up top each look "
        "different here.",
    "hum":
        "Narrowband energy at the mains frequencies (50 or 60 Hz) and their "
        "harmonics, compared with the neighbouring frequencies. Measured on "
        "the quietest windows, because in a full mix those bins are also "
        "full of bass guitar and kick.",
    "hum_prominence":
        "How far the mains-frequency lines stand above the frequencies "
        "either side of them, in dB. A tone from a lighting rig or a "
        "single-coil pickup shows up here as a spike, not a hump.",

    # -- dynamics -----------------------------------------------------------
    "crest_db":
        "Peak level minus RMS level, in dB - how far the transients stand "
        "above the body of the sound.",
    "envelope_depth":
        "How far the level travels between its loud and quiet moments, "
        "measured on a 5 ms RMS envelope and quoted as percentile spreads so "
        "one stray sample cannot set it.",
    "depth_p95_minus_p5_db":
        "The everyday travel of the level: the gap between the loud 5% of "
        "frames and the quiet 5%, in dB.",
    "depth_p99_minus_p1_db":
        "The same travel measured at the extremes - it reaches further into "
        "the quietest moments than the p95-p5 figure.",
    "depth_max_minus_p1_db":
        "From the single loudest frame down to the quiet 1% of frames.",
    "analysis_window":
        "Silence between and around the music is excluded from every "
        "envelope statistic: only frames within 40 dB of the track's own "
        "loud level are counted, so a long fade-out does not become "
        "'dynamics'.",

    # -- spectral -----------------------------------------------------------
    "band_energy_rel_total_db":
        "How much of the track's total energy sits in this band, in dB "
        "relative to the whole spectrum. Level-independent, so it compares "
        "directly against a reference at a different loudness.",
    "band_crest_db":
        "Peak minus RMS inside this band alone - how spiky this region is on "
        "its own, separate from the rest of the mix.",
    "band_depth":
        "How far this band's level travels between its loud and quiet "
        "moments while it is playing. Frames where the band is more than "
        "40 dB under its own loud level count as absent, not quiet, so a "
        "breakdown with no bass in it does not turn into 'sub dynamics'.",
    "band_presence_fraction":
        "The share of playing time where this band is actually present "
        "(within 40 dB of its own loud level). Below 1.0 means the band sits "
        "out for part of the record.",
    "band_width":
        "Side energy minus mid energy inside this band, in dB. 0 dB means "
        "the side channel carries as much as the mid; large negative numbers "
        "mean the band is close to mono.",
    "band_correlation":
        "How similar the left and right channels are inside this band: +1 is "
        "identical, 0 is unrelated, -1 is one channel inverted against the "
        "other. Multi-mic'd sources - a drum kit, a pair of acoustic guitar "
        "mics - show their phase relationships here, and the low-mids are "
        "where that smear usually hides.",
    "band_envelope_window":
        "The averaging window used for this band's envelope: about two "
        "cycles of its lowest frequency, because a window shorter than one "
        "cycle would measure the waveform rather than its level.",
    "ltas":
        "Long-term average spectrum: the average level at each frequency "
        "across the whole track, smoothed to sixth-octave so it reads as "
        "tonal balance rather than as individual notes. Each curve has its "
        "own overall level removed, so tracks at different loudnesses can be "
        "laid over each other and only their balance differs.",
    "tilt_db_per_octave":
        "The straight-line slope of that spectrum between 100 Hz and 10 kHz, "
        "in dB per octave - one number for how the balance leans from bottom "
        "to top.",
    "tilt_fit_r2":
        "How well a straight line actually describes the spectrum (1.0 = "
        "perfectly straight). A low number means the balance has humps and "
        "dips that a single slope figure cannot represent.",
    "sibilance":
        "How far the 5-10 kHz band jumps above its own typical level on its "
        "loudest moments - the region where 's' and 't' sounds, cymbal edge "
        "and pick attack live.",
    "sibilance_ratio":
        "The same jump measured relative to the rest of the mix at that "
        "instant, so a loud chorus does not read as sibilance on its own.",
    "sibilance_bursts":
        "How many separate bursts per playing minute the 5-10 kHz band spends "
        "more than 6 dB above its own median. Counted as bursts, so one long "
        "'sss' is one event.",

    # -- stereo -------------------------------------------------------------
    "correlation_full_band":
        "How similar the two channels are across the whole track: +1 is "
        "identical (mono), 0 is unrelated, negative means parts of the two "
        "channels are working against each other.",
    "correlation_below_150hz":
        "The same measurement for the low end alone, where phase differences "
        "between channels cost the most level in a mono sum and on a club or "
        "phone speaker.",
    "width_side_minus_mid_db":
        "Side energy minus mid energy across the whole track, in dB - one "
        "number for how much of the record lives in the difference between "
        "the channels.",
    "low_width_side_minus_mid_db":
        "The same side-versus-mid comparison below 150 Hz.",
    "mono_fold_delta_db":
        "Loudness of the mono sum minus loudness of the stereo mix, in dB - "
        "exactly what dies when the record is played in mono.",
    "side_rms_dbfs":
        "RMS level of the side signal, (L-R)/2, on its own.",
    "mid_rms_dbfs":
        "RMS level of the mid signal, (L+R)/2 - the part that survives a "
        "mono sum untouched.",

    # -- album --------------------------------------------------------------
    "album_delta_prev":
        "The change from the previous track in the sequence. This is what a "
        "listener experiences at the gap between two songs.",
    "album_delta_median":
        "The distance from the album's own median value for that metric - "
        "which tracks sit away from the middle of the record.",
    "album_median":
        "The middle value across all tracks in the queue, used as the "
        "album's own centre of gravity rather than an outside target.",
    "album_spread":
        "The distance from the lowest to the highest value across the album "
        "for that metric.",
}


def note(key: str) -> str:
    """The teaching line for a metric key, or an empty string if unknown."""
    return NOTES.get(key, "")


def section_note(key: str) -> str:
    return SECTION_NOTES.get(key, "")


# Words that would turn a measurement into advice. The no-recommendations
# test scans the rendered HTML for these.
BANNED_PHRASES = (
    "you should", "we recommend", "recommended", "recommendation",
    "aim for", "try to", "consider ", "too loud", "too quiet", "too much",
    "too wide", "too bright", "too dull", "needs more", "needs less",
    "should be", "must be", "ideal", "optimal", "target level",
    "fix ", "improve", "better to", "problem:", "warning:", "advice",
)
