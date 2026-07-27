"""Report checks: structure, self-containment, and the no-recommendations rule.

Renders a per-track report and an album summary from short synthetic files, so
it runs in seconds and needs no audio on disk::

    python tests/test_reports.py
"""

import base64
import re
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.analyze import analyze
from report.album import render_album_report
from report.render import render_track_report
from report.teaching import BANNED_PHRASES

SR = 44100
VOID = {"meta", "img", "br", "hr", "input", "link", "source", "col"}
FAILURES = []


def check(name, condition, detail=""):
    print(f"  [{'ok  ' if condition else 'FAIL'}] {name}"
          f"{'  ' + detail if detail else ''}")
    if not condition:
        FAILURES.append(name)


class TagBalance(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = []
        self.errors = []

    def handle_starttag(self, tag, attrs):
        if tag not in VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if not self.stack:
            self.errors.append(f"</{tag}> with nothing open")
        elif self.stack[-1] != tag:
            self.errors.append(f"</{tag}> closed while <{self.stack[-1]}> open")
            if tag in self.stack:
                while self.stack and self.stack.pop() != tag:
                    pass
        else:
            self.stack.pop()


def strip_tags(html_text: str) -> str:
    text = re.sub(r"<style.*?</style>", " ", html_text, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text)


def make_files(tmp: Path):
    """Two short, deliberately different tracks plus one reference."""
    rng = np.random.default_rng(19)
    paths = []
    for name, gain, tilt in (("track_a", 0.35, 1.0), ("track_b", 0.15, 0.3),
                             ("reference", 0.25, 0.6)):
        n = SR * 12
        noise = rng.normal(0, 1, n)
        low = np.convolve(noise, np.ones(64) / 64, mode="same") * tilt
        signal = (noise * 0.3 + low) * gain
        # A quiet intro and a loud section, so the macro curve has shape.
        signal[: SR * 4] *= 0.25
        stereo = np.column_stack([signal, np.roll(signal, 13) * 0.9])
        path = tmp / f"{name}.wav"
        sf.write(str(path), np.clip(stereo, -1, 1), SR, subtype="PCM_24")
        paths.append(path)
    return paths


def main():
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        a, b, ref = make_files(tmp)
        print("analysing synthetic material")
        m_a, m_b = analyze(a), analyze(b)
        m_ref = analyze(ref, role="reference")

        print("per-track report")
        html_text = render_track_report(m_a, [m_ref], tmp / "a__report.html")
        _check_page(html_text, "track")
        check("  headline metrics all rendered",
              _headline_present(html_text, m_a))
        check("  reference deltas present", " to " in html_text
              and "REFERENCES" in html_text.upper())

        print("report without references")
        solo = render_track_report(m_b, [])
        _check_page(solo, "track (no refs)")
        check("  states that no references were loaded",
              "No reference tracks were loaded" in solo)

        print("album summary")
        album = render_album_report([m_a, m_b], [m_ref], tmp / "album.html",
                                    title="Test Album")
        _check_page(album, "album")
        check("  adjacent-track delta table present", "1 &rarr; 2" in album
              or "1 → 2" in album)
        check("  album median row present", "Album median" in album)

    print()
    if FAILURES:
        print(f"{len(FAILURES)} check(s) failed:")
        for f in FAILURES:
            print(f"  - {f.strip()}")
        return 1
    print("all checks passed")
    return 0


def _headline_present(html_text, metrics):
    text = strip_tags(html_text)
    missing = []
    for key, value in metrics["headline"].items():
        if value is None:
            continue
        if f"{value:.1f}" not in text and f"{value:.2f}" not in text \
                and f"{value:.3f}" not in text:
            missing.append(key)
    if missing:
        print(f"      missing from page: {missing}")
    return not missing


def _check_page(html_text, label):
    parser = TagBalance()
    parser.feed(html_text)
    check(f"  {label}: tags balanced", not parser.errors and not parser.stack,
          "; ".join(parser.errors[:3]) or (f"unclosed {parser.stack[:3]}"
                                           if parser.stack else ""))

    text = strip_tags(html_text)
    leaks = [tok for tok in ("None", "nan", "NaN", "Infinity", "-inf")
             if re.search(rf"(?<![A-Za-z]){re.escape(tok)}(?![A-Za-z])", text)]
    check(f"  {label}: no placeholder values leaked", not leaks, str(leaks))

    images = re.findall(r'src="data:image/png;base64,([^"]+)"', html_text)
    valid = all(base64.b64decode(src[:64] + "=" * (-len(src[:64]) % 4))[:4]
                == b"\x89PNG" for src in images)
    check(f"  {label}: plots embedded as PNG data URIs",
          bool(images) and valid, f"{len(images)} image(s)")

    external = re.findall(r'(?:src|href)="(?!#|data:)([^"]+)"', html_text)
    check(f"  {label}: self-contained (no external assets)", not external,
          str(external[:3]))

    # The banner and footer are where the report states the no-recommendations
    # rule, so they are the one place the word is allowed to appear.
    scanned = re.sub(r'<div class="banner">.*?</div>', " ", html_text, flags=re.S)
    scanned = re.sub(r"<footer>.*?</footer>", " ", scanned, flags=re.S)
    lowered = strip_tags(scanned).lower()
    found = [p for p in BANNED_PHRASES if p in lowered]
    check(f"  {label}: no recommendation language", not found, str(found))


if __name__ == "__main__":
    raise SystemExit(main())
