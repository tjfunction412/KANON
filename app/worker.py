"""Analysis on a worker thread.

The Tk mainloop must never block: an album of twelve tracks takes minutes.
The worker owns the analysis and posts every state change onto a
``queue.Queue``; the GUI drains that queue from an ``after()`` tick. Nothing
in this module touches a widget.
"""

import queue
import threading
import traceback
from dataclasses import dataclass, field
from pathlib import Path

from core.analyze import analyze, to_jsonable
from report.album import album_path_for, render_album_report
from report.render import render_track_report, report_path_for

TRACK = "track"
REFERENCE = "reference"


class Cancelled(Exception):
    """Raised inside the worker when the user asks it to stop."""


@dataclass
class Job:
    path: Path
    role: str = TRACK

    @property
    def key(self) -> str:
        return str(self.path)


@dataclass
class Options:
    write_album: bool = True
    write_json: bool = False
    out_dir: Path | None = None
    album_title: str | None = None


@dataclass
class AnalysisWorker:
    """Runs one analysis pass. Create a new one per run."""

    jobs: list
    options: Options = field(default_factory=Options)
    messages: queue.Queue = field(default_factory=queue.Queue)
    _thread: threading.Thread | None = None
    _stop: threading.Event = field(default_factory=threading.Event)

    # ------------------------------------------------------------ lifecycle
    def start(self):
        self._thread = threading.Thread(target=self._run, name="analysis",
                                        daemon=True)
        self._thread.start()
        return self

    def cancel(self):
        self._stop.set()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    # ------------------------------------------------------------ messages
    def _post(self, **payload):
        self.messages.put(payload)

    def _check_cancelled(self):
        if self._stop.is_set():
            raise Cancelled()

    # ------------------------------------------------------------ the run
    def _run(self):
        refs_jobs = [j for j in self.jobs if j.role == REFERENCE]
        track_jobs = [j for j in self.jobs if j.role == TRACK]
        total = len(refs_jobs) + len(track_jobs)
        done_count = 0
        refs, tracks = [], []
        failed = 0

        try:
            for job in refs_jobs + track_jobs:
                self._check_cancelled()
                self._post(type="status", key=job.key, state="analyzing",
                           detail="measuring", progress=0.0)
                try:
                    metrics = self._analyze(job, done_count, total)
                except Cancelled:
                    raise
                except Exception as exc:
                    failed += 1
                    self._post(type="status", key=job.key, state="error",
                               detail=str(exc))
                    self._post(type="log",
                               text=f"{job.path.name}: {exc}",
                               trace=traceback.format_exc())
                    done_count += 1
                    continue

                if job.role == REFERENCE:
                    refs.append(metrics)
                    self._post(type="status", key=job.key, state="done",
                               detail="measured")
                else:
                    tracks.append(metrics)
                    self._post(type="status", key=job.key, state="rendering",
                               detail="writing report")
                    report = self._target(job.path, report_path_for)
                    render_track_report(metrics, refs, report)
                    if self.options.write_json:
                        self._write_json(metrics, report, job.path)
                    self._post(type="status", key=job.key, state="done",
                               detail="report ready", report=str(report))

                done_count += 1
                self._post(type="overall", done=done_count, total=total)

            album_path = None
            if self.options.write_album and tracks:
                self._check_cancelled()
                self._post(type="log", text="writing album summary")
                album_path = self._target(tracks_first_path(tracks),
                                          album_path_for)
                render_album_report(tracks, refs, album_path,
                                    title=self.options.album_title)
                self._post(type="album", report=str(album_path))

            self._post(type="finished", ok=len(tracks) + len(refs),
                       failed=failed, cancelled=False,
                       album=str(album_path) if album_path else None)

        except Cancelled:
            self._post(type="finished", ok=len(tracks) + len(refs),
                       failed=failed, cancelled=True, album=None)
        except Exception as exc:  # a bug in the worker itself
            self._post(type="log", text=f"analysis stopped: {exc}",
                       trace=traceback.format_exc())
            self._post(type="finished", ok=len(tracks) + len(refs),
                       failed=failed + 1, cancelled=False, album=None)

    # ------------------------------------------------------------ helpers
    def _analyze(self, job: Job, done_count: int, total: int):
        def progress(fraction, label):
            self._check_cancelled()
            self._post(type="status", key=job.key, state="analyzing",
                       detail=label, progress=fraction)
            self._post(type="overall",
                       done=done_count + fraction, total=total)

        return analyze(job.path, progress=progress, role=job.role)

    def _target(self, source: Path, default_fn):
        default = default_fn(source)
        if self.options.out_dir:
            return Path(self.options.out_dir) / default.name
        return default

    def _write_json(self, metrics, report_path: Path, source: Path):
        import json
        target = report_path.with_name(source.stem + "__metrics.json")
        target.write_text(json.dumps(to_jsonable(metrics), indent=2),
                          encoding="utf-8")


def tracks_first_path(tracks: list) -> Path:
    return Path(tracks[0]["file"]["path"])
