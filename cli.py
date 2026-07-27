"""KANON command line: analyse tracks and write the HTML reports.

    python cli.py album/*.wav --ref refs/*.wav --album
    python cli.py track.wav --out-dir reports --json

Reports land next to the source files unless --out-dir says otherwise:
``<track>__report.html`` per track and ``<folder>__album.html`` for the queue.
"""

import argparse
import json
import sys
import time
from pathlib import Path

from core.analyze import analyze, to_jsonable
from report.album import album_path_for, render_album_report
from report.render import render_track_report, report_path_for


def _measure(path, label, quiet):
    started = time.time()
    if not quiet:
        print(f"  {label}: {path.name}", end="", flush=True)
    metrics = analyze(path, role=label)
    if not quiet:
        print(f"  ({time.time() - started:.1f}s)")
    return metrics


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="python cli.py",
        description="KANON - measure tracks and write measurement reports. "
                    "Measurements only - this tool never recommends anything.")
    ap.add_argument("tracks", nargs="+", help="album tracks, in sequence")
    ap.add_argument("--ref", nargs="*", default=[], metavar="FILE",
                    help="reference tracks to compare against")
    ap.add_argument("--album", action="store_true",
                    help="also write the album summary page")
    ap.add_argument("--album-title", default=None,
                    help="title for the album summary (default: folder name)")
    ap.add_argument("--out-dir", default=None,
                    help="write reports here instead of beside the sources")
    ap.add_argument("--json", action="store_true",
                    help="also write <stem>__metrics.json next to each report")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    out_dir = Path(args.out_dir) if args.out_dir else None
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)

    def target(path, suffix_fn):
        default = suffix_fn(path)
        return out_dir / default.name if out_dir else default

    if not args.quiet:
        print(f"references: {len(args.ref)}   tracks: {len(args.tracks)}")

    refs = []
    for name in args.ref:
        try:
            refs.append(_measure(Path(name), "reference", args.quiet))
        except Exception as exc:
            print(f"FAILED reference {name}: {exc}", file=sys.stderr)

    tracks, failures = [], 0
    for name in args.tracks:
        path = Path(name)
        try:
            metrics = _measure(path, "track", args.quiet)
        except Exception as exc:
            print(f"FAILED {name}: {exc}", file=sys.stderr)
            failures += 1
            continue
        tracks.append(metrics)
        report = target(path, report_path_for)
        render_track_report(metrics, refs, report)
        if not args.quiet:
            print(f"    -> {report}")
        if args.json:
            (report.with_name(path.stem + "__metrics.json")
             ).write_text(json.dumps(to_jsonable(metrics), indent=2),
                          encoding="utf-8")

    if args.album and tracks:
        first = Path(args.tracks[0])
        album_report = target(first, album_path_for)
        render_album_report(tracks, refs, album_report, title=args.album_title)
        if not args.quiet:
            print(f"album summary -> {album_report}")

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
