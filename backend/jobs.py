from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import shutil
from typing import Any
from uuid import uuid4


@dataclass
class JobRecord:
    job_id: str
    status: str
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    result: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    request: Any | None = None
    file_paths: list[str] = field(default_factory=list)
    artifact_dir: Path | None = None


def generate_job_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    return f"job_{stamp}_{uuid4().hex[:8]}"


class JobStore:
    def __init__(self, max_jobs: int = 100):
        self._jobs: dict[str, JobRecord] = {}
        self._max_jobs = max_jobs

    def create_job(
        self,
        job_id: str,
        status: str = "accepted",
        request: Any | None = None,
        file_paths: list[str] | None = None,
        artifact_dir: Path | None = None,
    ) -> JobRecord:
        if len(self._jobs) >= self._max_jobs:
            oldest_key = next(iter(self._jobs))
            evicted = self._jobs.pop(oldest_key, None)
            if evicted and evicted.artifact_dir is not None:
                job_dir = evicted.artifact_dir.parent
                if job_dir.exists() and job_dir.name == evicted.job_id:
                    shutil.rmtree(job_dir, ignore_errors=True)
        job = JobRecord(
            job_id=job_id,
            status=status,
            request=request,
            file_paths=file_paths or [],
            artifact_dir=artifact_dir,
        )
        self._jobs[job_id] = job
        return job

    def get(self, job_id: str) -> JobRecord:
        return self._jobs[job_id]

    def update_result(self, job_id: str, result: dict[str, Any]) -> JobRecord:
        job = self._jobs[job_id]
        job.result = result
        return job

    def set_status(self, job_id: str, status: str) -> JobRecord:
        job = self._jobs[job_id]
        job.status = status
        return job

    def list(self) -> list[JobRecord]:
        return list(self._jobs.values())
