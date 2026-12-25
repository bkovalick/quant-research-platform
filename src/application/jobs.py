"""Background jobs: backtests and rebalance previews take minutes, so they run outside the request."""
import logging
import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Callable, Optional

from application.errors import Conflict, NotFound
from application.progress import ProgressTracker, RunCancelled

logger = logging.getLogger(__name__)

FINISHED = ("done", "failed", "cancelled")


@dataclass
class Job:
    tracker: ProgressTracker
    config: Optional[dict] = None      # the strategy config, for a deploy or rebalance preview
    result: Optional[dict] = None
    cancel: threading.Event = field(default_factory=threading.Event)


class JobStore:
    """Starts jobs and keeps the last few in memory. They are lost when the server restarts."""

    def __init__(self, max_jobs: int = 3):
        self._jobs: OrderedDict[str, Job] = OrderedDict()
        self._lock = threading.Lock()
        self._max_jobs = max_jobs

    def start(self, work: Callable[[Job], dict], strategy_names: list[str], config: Optional[dict] = None) -> str:
        """Run work(job) in the background; what it returns becomes the job's result. Returns the job's id."""
        job_id, job = str(uuid.uuid4()), Job(ProgressTracker(strategy_names), config)
        with self._lock:
            self._jobs[job_id] = job
            finished = [k for k, j in self._jobs.items() if j.tracker.status in FINISHED]
            for k in finished[: max(0, len(self._jobs) - self._max_jobs)]:
                del self._jobs[k]
        threading.Thread(target=self._run, args=(job_id, job, work), daemon=True).start()
        logger.info("Started job %s for %s", job_id, ", ".join(strategy_names))
        return job_id

    def get(self, job_id: str) -> Job:
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None:
            raise NotFound(f"Unknown job {job_id}")
        return job

    def finished(self, job_id: str) -> Job:
        """The job, once it has a result."""
        job = self.get(job_id)
        if job.tracker.status != "done" or job.result is None:
            raise Conflict(f"Job {job_id} is {job.tracker.status}")
        return job

    def progress(self, job_id: str) -> dict:
        return {"job_id": job_id, **self.get(job_id).tracker.snapshot()}

    def cancel(self, job_id: str) -> dict:
        """Ask a running job to stop."""
        job = self.get(job_id)
        if job.tracker.status == "running":
            job.cancel.set()
            job.tracker.set_status("cancelling")
        return self.progress(job_id)

    @staticmethod
    def _run(job_id: str, job: Job, work: Callable[[Job], dict]) -> None:
        try:
            job.result = work(job)
            job.tracker.set_status("done")
        except RunCancelled:
            logger.info("Job %s stopped by request", job_id)
            job.tracker.set_status("cancelled")
        except Exception as exc:
            logger.exception("Job %s failed", job_id)
            job.tracker.set_status("failed", error=f"{type(exc).__name__}: {exc}")


JOBS = JobStore()


def strategy_names(config: dict) -> list[str]:
    return [s.get("name", f"strategy_{i}") for i, s in enumerate(config.get("strategies", []))]
