"""KANON measurement core.

KANON: Greek kanon, the measuring rod - and the name of the Pythagorean
monochord, the one-stringed instrument used to measure musical intervals.
The tool measures and states deviation; the judgement stays with the human.

Pure measurement code: numpy / scipy / soundfile / pyloudnorm only.
Nothing in ``core`` may import from ``report`` or ``app``.

Single-ruler discipline: every number this package produces is only
comparable to other numbers produced by THIS package at THIS version.
Never mix in absolute figures from other analyzers.
"""

TOOL_NAME = "KANON"
TOOL_TAGLINE = "Audio Analysis Suite"
TOOL_VERSION = "1.1.0"

# Bump this whenever the measurement math changes in a way that makes old
# readings incomparable to new ones. Reports stamp it so a stale comparison
# is visible rather than silent.
RULER_VERSION = "ruler-1"

__all__ = ["TOOL_NAME", "TOOL_TAGLINE", "TOOL_VERSION", "RULER_VERSION"]
