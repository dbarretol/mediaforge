"""Work that takes a while. It lives in the server: closing the page does not stop it."""

import itertools
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event, Lock
from typing import Literal

from mediaforge.errors import Cancelled, MediaError

State = Literal["waiting", "working", "done", "failed", "cancelled"]
Report = Callable[[float], None]
"""Called with how much is done, from 0 to 1."""
Work = Callable[[Report, Event], list[Path]]

_ENDED = frozenset({"done", "failed", "cancelled"})


@dataclass
class Job:
    id: int
    tool: str
    title: str
    state: State = "waiting"
    progress: float = 0.0
    error: str = ""
    outputs: list[Path] = field(default_factory=list)
    cancel: Event = field(default_factory=Event)


class Jobs:
    def __init__(self) -> None:
        self._jobs: dict[int, Job] = {}
        self._ids = itertools.count(1)
        self._lock = Lock()
        # One at a time, since FFmpeg already uses the whole processor. Previews do not wait
        # behind the rest: someone is looking at the page until they are ready.
        self._queue = ThreadPoolExecutor(1, "job")
        self._previews = ThreadPoolExecutor(1, "preview")

    def add(self, tool: str, title: str, work: Work) -> Job:
        with self._lock:
            job = Job(next(self._ids), tool, title)
            self._jobs[job.id] = job
        (self._previews if tool == "preview" else self._queue).submit(self._run, job, work)
        return job

    def all(self) -> list[Job]:
        with self._lock:
            return list(self._jobs.values())

    def cancel(self, job_id: int) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None:
            raise MediaError("That job is no longer in the list.")
        job.cancel.set()
        if job.state == "waiting":
            job.state = "cancelled"

    def cancel_all(self) -> None:
        for job in self.all():
            job.cancel.set()

    def forget_ended(self) -> None:
        with self._lock:
            self._jobs = {n: job for n, job in self._jobs.items() if job.state not in _ENDED}

    def close(self) -> None:
        self.cancel_all()
        for pool in (self._queue, self._previews):
            pool.shutdown()

    def _run(self, job: Job, work: Work) -> None:
        def report(done: float) -> None:
            job.progress = min(1.0, max(0.0, done))

        if job.cancel.is_set():
            job.state = "cancelled"
            return
        job.state = "working"
        try:
            job.outputs = work(report, job.cancel)
            job.progress = 1.0
            job.state = "done"
        except Cancelled:
            job.state = "cancelled"
        except MediaError as error:
            job.error, job.state = str(error), "failed"
        except Exception as error:
            # Without the traceback, a mistake in the program would leave no trace at all.
            logging.getLogger(__name__).exception("A %s job failed", job.tool)
            job.error, job.state = f"Unexpected problem: {error}", "failed"
