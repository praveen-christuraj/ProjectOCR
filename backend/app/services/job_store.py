"""In-memory job store with disk persistence under DATA_DIR/jobs/<id>/."""
from __future__ import annotations

import json
import re
import threading
import uuid
from pathlib import Path

from ..config import JOBS_DIR
from ..models import JobStatus

_lock = threading.Lock()
_jobs: dict[str, JobStatus] = {}


def _job_dir(job_id: str) -> Path:
    return JOBS_DIR / job_id


def create_job(filename: str) -> JobStatus:
    job_id = uuid.uuid4().hex[:12]
    job = JobStatus(id=job_id, filename=filename)
    with _lock:
        _jobs[job_id] = job
    _job_dir(job_id).mkdir(parents=True, exist_ok=True)
    return job


def get_job(job_id: str) -> JobStatus | None:
    if not re.fullmatch(r"[0-9a-f]{12}", job_id):
        return None
    with _lock:
        job = _jobs.get(job_id)
    if job:
        return job
    # Try loading from disk (survives restart for completed jobs)
    meta_path = _job_dir(job_id) / "result.json"
    if meta_path.exists():
        try:
            data = json.loads(meta_path.read_text(encoding="utf-8"))
            # result.json stores the DocumentResult directly
            from ..models import DocumentResult

            result = DocumentResult(**data)
            job = JobStatus(id=job_id, status="done", progress=100, filename=result.filename, result=result, created_at=result.created_at)
            with _lock:
                _jobs[job_id] = job
            return job
        except Exception:
            return None
    return None


def update_job(job_id: str, **kwargs) -> JobStatus | None:
    with _lock:
        job = _jobs.get(job_id)
        if not job:
            return None
        for k, v in kwargs.items():
            setattr(job, k, v)
        return job


def list_jobs() -> list[JobStatus]:
    with _lock:
        jobs = list(_jobs.values())
    # Also include on-disk jobs not in memory
    try:
        for d in JOBS_DIR.iterdir():
            if d.is_dir() and d.name not in _jobs:
                j = get_job(d.name)
                if j:
                    jobs.append(j)
    except Exception:
        pass
    jobs.sort(key=lambda j: j.created_at, reverse=True)
    return jobs


def save_result(job_id: str, result) -> None:
    d = _job_dir(job_id)
    d.mkdir(parents=True, exist_ok=True)
    (d / "result.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")


def job_file(job_id: str, name: str) -> Path:
    return _job_dir(job_id) / name


def delete_job(job_id: str) -> bool:
    import shutil

    if not re.fullmatch(r"[0-9a-f]{12}", job_id):
        return False
    with _lock:
        _jobs.pop(job_id, None)
    d = _job_dir(job_id)
    if d.exists():
        shutil.rmtree(d, ignore_errors=True)
        return True
    return False
