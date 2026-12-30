"""Dedicated database queue worker for durable playbook, deployment, and connectivity jobs.

Run with ``python -m app.worker`` in a separate process from the FastAPI server.
"""
import json
import logging
import time

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.worker_id import get_worker_instance_id
from app.models.models import ConnectivityJob, Job, Playbook, SoftwareDeployment, User
from app.workers.connectivity_worker import recover_stale_jobs, run_connectivity_job
from app.workers.deployment_worker import recover_stale_deployments, run_deployment_job
from app.workers.playbook_worker import recover_stale_playbook_jobs, resolve_target_hosts, run_playbook_job_async

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("nexusops.worker")


def _next_work() -> tuple[str, int] | None:
    db = SessionLocal()
    try:
        job = (
            db.query(Job)
            .filter(Job.status == "queued", Job.locked_by.is_(None))
            .order_by(Job.priority.asc(), Job.id.asc())
            .first()
        )
        if job:
            return "playbook", job.id
        deployment = (
            db.query(SoftwareDeployment)
            .filter(SoftwareDeployment.status == "queued", SoftwareDeployment.locked_by.is_(None))
            .order_by(SoftwareDeployment.id.asc())
            .first()
        )
        if deployment:
            return "deployment", deployment.id
        connectivity = (
            db.query(ConnectivityJob)
            .filter(ConnectivityJob.status == "queued", ConnectivityJob.locked_by.is_(None))
            .order_by(ConnectivityJob.id.asc())
            .first()
        )
        if connectivity:
            return "connectivity", connectivity.id
        return None
    finally:
        db.close()


def _run_playbook(job_id: int) -> None:
    db = SessionLocal()
    try:
        job = db.query(Job).filter(Job.id == job_id, Job.status == "queued").first()
        if not job or not job.playbook_id or not job.started_by:
            return
        playbook = db.query(Playbook).filter(Playbook.id == job.playbook_id).first()
        user = db.query(User).filter(User.id == job.started_by).first()
        hosts = resolve_target_hosts(db, target_hosts_str=job.target_hosts)
        if not playbook or not user:
            return
        try:
            extra_vars = json.loads(job.extra_vars) if job.extra_vars else {}
        except (TypeError, ValueError):
            extra_vars = {}
        run_playbook_job_async(
            job.id,
            playbook.id,
            [host.id for host in hosts],
            user.id,
            bool(job.check_mode),
            int(job.forks or 5),
            extra_vars if isinstance(extra_vars, dict) else {},
        )
    finally:
        db.close()


def run_worker() -> None:
    settings = get_settings()
    if settings.JOB_WORKER_MODE.lower() != "external":
        raise RuntimeError("Set JOB_WORKER_MODE=external for the dedicated worker process.")

    db = SessionLocal()
    try:
        owner = get_worker_instance_id()
        recover_stale_playbook_jobs(db, recover_all_inflight=True, worker_owner=owner)
        recover_stale_deployments(db, recover_all_inflight=True, worker_owner=owner)
        recover_stale_jobs(db, recover_all_inflight=True, worker_owner=owner)
    finally:
        db.close()

    interval = max(0.2, float(settings.JOB_WORKER_POLL_SECONDS))
    logger.info("Database queue worker started; poll interval %.1fs", interval)
    while True:
        work = _next_work()
        if not work:
            time.sleep(interval)
            continue
        kind, record_id = work
        try:
            if kind == "playbook":
                _run_playbook(record_id)
            elif kind == "deployment":
                run_deployment_job(record_id)
            else:
                run_connectivity_job(record_id)
        except Exception:
            logger.exception("Queue item %s:%s failed in worker", kind, record_id)


if __name__ == "__main__":
    run_worker()
