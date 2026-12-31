"""Work that takes a while. It lives in the server: closing the page does not stop it."""

import itertools
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event, Lock
from typing import Any, Literal, Protocol

from mediaforge.awake import awake
from mediaforge.errors import Cancelled, MediaError
from mediaforge.media.packets import Checked

State = Literal["waiting", "working", "done", "failed", "cancelled"]


class Report(Protocol):
    def __call__(self, done: float, stage: str = "") -> None:
        """Say how much is done, from 0 to 1, and what is being done if there are several steps."""


@dataclass(frozen=True)
class Outcome:
    """What a job leaves, when it is more than files."""

    outputs: list[Path]
    notes: list[str] = field(default_factory=list)
    checked: Checked = field(default_factory=Checked)
    kept: Any = None
    """For the server: what it needs if the person asks for more about this result."""


Work = Callable[[Report, Event], list[Path] | Outcome]

_ENDED = frozenset({"done", "failed", "cancelled"})


@dataclass
class Job:
    id: int
    tool: str
    title: str
    sources: tuple[Path, ...] = ()
    state: State = "waiting"
    stage: str = ""
    progress: float = 0.0
    error: str = ""
    outputs: list[Path] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    checked: Checked = field(default_factory=Checked)
    kept: Any = None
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

    def add(self, tool: str, title: str, work: Work, *sources: Path) -> Job:
        """``sources`` are the files it reads: they cannot be deleted until it ends."""
        with self._lock:
            job = Job(next(self._ids), tool, title, sources)
            self._jobs[job.id] = job
        (self._previews if tool == "preview" else self._queue).submit(self._run, job, work)
        return job

    def all(self) -> list[Job]:
        with self._lock:
            return list(self._jobs.values())

    def get(self, job_id: int) -> Job:
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None:
            raise MediaError("That job is no longer in the list.")
        return job

    def needed(self, path: Path) -> bool:
        """Whether a job that has not ended reads this file."""
        active = (job for job in self.all() if job.state not in _ENDED)
        return any(path == source.resolve() for job in active for source in job.sources)

    def busy(self, tools: set[str]) -> bool:
        """Whether a job of these tools has not ended."""
        return any(job.tool in tools and job.state not in _ENDED for job in self.all())

    def cancel(self, job_id: int) -> None:
        job = self.get(job_id)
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
        def report(done: float, stage: str = "") -> None:
            job.progress, job.stage = min(1.0, max(0.0, done)), stage

        if job.cancel.is_set():
            job.state = "cancelled"
            return
        job.state = "working"
        try:
            with awake():
                made = work(report, job.cancel)
            outcome = made if isinstance(made, Outcome) else Outcome(made)
            job.outputs, job.notes, job.kept = outcome.outputs, outcome.notes, outcome.kept
            job.checked, job.progress = outcome.checked, 1.0
            job.state = "done"
        except Cancelled:
            job.state = "cancelled"
        except MediaError as error:
            job.error, job.state = str(error), "failed"
        except Exception as error:
            # Without the traceback, a mistake in the program would leave no trace at all.
            logging.getLogger(__name__).exception("A %s job failed", job.tool)
            job.error, job.state = f"Unexpected problem: {error}", "failed"
