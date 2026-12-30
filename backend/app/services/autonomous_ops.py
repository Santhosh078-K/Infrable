"""Autonomous Operations Engine service: detection, AI investigation, recommendation, approval, execution, and Zabbix verification."""

import hashlib
import io
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.redaction import redact_secrets
from app.models.models import (
    AIProvider,
    AuditLog,
    ConnectivityCheck,
    Incident,
    IncidentEvent,
    IncidentInvestigation,
    InventoryHost,
    Job,
    Playbook,
    RecoveryVerification,
    RemediationApproval,
    RemediationExecution,
    RemediationRecommendation,
    SoftwareDeployment,
    User,
    ZabbixConfig,
    ZabbixProblem,
)
from app.services.ai.providers import stream_provider_chat
from app.services.enterprise_service import decrypt_secret
from app.services.playbook_service import resolve_playbook_path, verify_playbook_ready_for_execution
from app.services.report_service import _csv_safe
from app.services.zabbix_service import recommend_playbooks_for_problem, zabbix_rpc_call
from app.workers.playbook_worker import enqueue_playbook_job

ACTIVE_INCIDENT_STATUSES = {
    "DETECTED",
    "INVESTIGATING",
    "RECOMMENDATION_READY",
    "PENDING_APPROVAL",
    "APPROVED",
    "EXECUTING",
    "VERIFYING",
}

CATEGORY_KEYWORDS = (
    ("disk", ("disk", "filesystem", "inode", "storage", "space", "volume", "/var", "95%")),
    ("cpu", ("cpu", "load average", "processor", "high load")),
    ("memory", ("memory", "ram", "oom", "swap", "out of memory")),
    ("downtime", ("unreachable", "down", "unavailable by icmp", "host is down", "ping")),
    ("network", ("network", "packet loss", "interface", "dns", "latency", "port")),
    ("service", ("service", "systemd", "daemon", "nginx", "apache", "postgres", "mysql", "ssh")),
    ("restart", ("reboot", "restarted", "uptime", "unexpected restart")),
    ("agent", ("zabbix agent", "agent unavailable", "agent unreachable")),
)


def classify_incident_category(title: str) -> str:
    low = (title or "").lower()
    for cat, kws in CATEGORY_KEYWORDS:
        if any(kw in low for kw in kws):
            return cat
    return "resource"


def compute_parameters_hash(
    playbook_id: Optional[int],
    host_id: Optional[int],
    extra_vars: Dict[str, Any],
) -> str:
    canonical = json.dumps(
        {
            "playbook_id": playbook_id,
            "host_id": host_id,
            "extra_vars": extra_vars or {},
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _record_event(
    db: Session,
    incident_id: int,
    event_type: str,
    message: str,
    *,
    external_event_id: Optional[str] = None,
    actor_id: Optional[int] = None,
    payload: Optional[Dict[str, Any]] = None,
) -> IncidentEvent:
    ev = IncidentEvent(
        incident_id=incident_id,
        event_type=event_type,
        external_event_id=external_event_id,
        actor_id=actor_id,
        message=redact_secrets(message),
        payload_json=redact_secrets(json.dumps(payload)) if payload is not None else None,
    )
    db.add(ev)
    return ev


def ingest_zabbix_alert(
    db: Session,
    *,
    hostname: str,
    title: str,
    severity: str = "warning",
    zabbix_event_id: Optional[str] = None,
    summary: Optional[str] = None,
    source: str = "zabbix",
    actor_id: Optional[int] = None,
    raw_payload: Optional[Dict[str, Any]] = None,
) -> Tuple[Incident, bool]:
    """Ingest a Zabbix alert with correlation and duplicate prevention.

    Returns (incident, created_new).
    """
    clean_host = (hostname or "unknown").strip()
    clean_title = redact_secrets((title or "Infrastructure alert").strip())[:255]
    category = classify_incident_category(clean_title)
    corr_key = f"{clean_host.lower()}:{category}"

    # 1. Exact external event ID deduplication
    if zabbix_event_id:
        by_event = (
            db.query(Incident)
            .filter(
                Incident.zabbix_event_id == str(zabbix_event_id),
                Incident.status.in_(ACTIVE_INCIDENT_STATUSES),
            )
            .first()
        )
        if by_event:
            _record_event(
                db,
                by_event.id,
                "ALERT_CORRELATED",
                f"Duplicate Zabbix event {zabbix_event_id} correlated to active incident",
                external_event_id=str(zabbix_event_id),
                actor_id=actor_id,
                payload=raw_payload,
            )
            db.commit()
            db.refresh(by_event)
            return by_event, False

    # 2. Correlation by host + category for active incidents
    existing = (
        db.query(Incident)
        .filter(
            Incident.correlation_key == corr_key,
            Incident.status.in_(ACTIVE_INCIDENT_STATUSES),
        )
        .order_by(Incident.id.desc())
        .first()
    )
    if existing:
        _record_event(
            db,
            existing.id,
            "ALERT_CORRELATED",
            f"Correlated alert '{clean_title}' on {clean_host}",
            external_event_id=zabbix_event_id,
            actor_id=actor_id,
            payload=raw_payload,
        )
        db.commit()
        db.refresh(existing)
        return existing, False

    host = (
        db.query(InventoryHost)
        .filter(
            (InventoryHost.hostname == clean_host) | (InventoryHost.ip_address == clean_host),
            InventoryHost.is_active.is_(True),
        )
        .first()
    )
    inc = Incident(
        incident_key=f"INC-{uuid.uuid4().hex[:8].upper()}",
        correlation_key=corr_key,
        title=clean_title,
        category=category,
        severity=(severity or "warning").lower(),
        status="DETECTED",
        source=source,
        zabbix_event_id=str(zabbix_event_id) if zabbix_event_id else None,
        host_id=host.id if host else None,
        hostname=host.hostname if host else clean_host,
        summary=redact_secrets(summary) if summary else clean_title,
    )
    db.add(inc)
    db.flush()
    _record_event(
        db,
        inc.id,
        "INCIDENT_DETECTED",
        f"Detected {category} incident '{clean_title}' on {inc.hostname} (severity={inc.severity})",
        external_event_id=zabbix_event_id,
        actor_id=actor_id,
        payload=raw_payload,
    )
    db.add(
        AuditLog(
            user_id=actor_id,
            action="INCIDENT_DETECTED",
            target=inc.incident_key,
            details=f"host={inc.hostname} category={category} severity={inc.severity}",
        )
    )
    db.commit()
    db.refresh(inc)
    return inc, True


def collect_incident_evidence(db: Session, incident: Incident) -> Dict[str, Any]:
    """Gather real, unfabricated evidence from Inventory, Connectivity, Jobs, Deployments, and Zabbix."""
    host: Optional[InventoryHost] = None
    if incident.host_id:
        host = db.get(InventoryHost, incident.host_id)
    if not host:
        host = db.query(InventoryHost).filter(InventoryHost.hostname == incident.hostname).first()

    checks = []
    if host:
        checks = [
            {
                "status": c.status,
                "error_type": c.error_type,
                "latency_ms": c.latency_ms,
                "checked_at": c.checked_at.isoformat() if c.checked_at else None,
            }
            for c in db.query(ConnectivityCheck)
            .filter(ConnectivityCheck.host_id == host.id)
            .order_by(ConnectivityCheck.id.desc())
            .limit(5)
            .all()
        ]

    recent_jobs = [
        {
            "id": j.id,
            "job_name": j.job_name,
            "status": j.status,
            "started_at": j.started_at.isoformat() if j.started_at else None,
        }
        for j in db.query(Job)
        .filter(Job.target_hosts.ilike(f"%{incident.hostname}%"))
        .order_by(Job.id.desc())
        .limit(5)
        .all()
    ]

    recent_deployments = [
        {
            "id": d.id,
            "package": f"{d.package_name}:{d.package_version}",
            "status": d.status,
        }
        for d in db.query(SoftwareDeployment)
        .filter(SoftwareDeployment.target_hosts.ilike(f"%{incident.hostname}%"))
        .order_by(SoftwareDeployment.id.desc())
        .limit(5)
        .all()
    ]

    zabbix_problems = [
        {
            "event_id": p.event_id,
            "problem_name": p.problem_name,
            "severity": p.severity,
            "status": p.status,
            "acknowledged": p.acknowledged,
        }
        for p in db.query(ZabbixProblem)
        .filter(ZabbixProblem.hostname == incident.hostname)
        .order_by(ZabbixProblem.id.desc())
        .limit(5)
        .all()
    ]

    return {
        "host": {
            "id": host.id,
            "hostname": host.hostname,
            "ip_address": host.ip_address,
            "os": host.operating_system,
            "status": host.status,
            "is_active": host.is_active,
        }
        if host
        else None,
        "connectivity_checks": checks,
        "recent_jobs": recent_jobs,
        "recent_deployments": recent_deployments,
        "zabbix_problems": zabbix_problems,
    }


async def investigate_incident(
    db: Session,
    incident: Incident,
    actor: User,
) -> IncidentInvestigation:
    """Investigate an incident using real infrastructure evidence and configured AI provider."""
    incident.status = "INVESTIGATING"
    _record_event(db, incident.id, "INVESTIGATION_STARTED", f"Investigation started by {actor.username}", actor_id=actor.id)
    db.commit()

    evidence = collect_incident_evidence(db, incident)
    confirmed_facts: List[str] = [
        f"Incident '{incident.title}' reported on host '{incident.hostname}' (category={incident.category}, severity={incident.severity})."
    ]
    if evidence["host"]:
        h = evidence["host"]
        confirmed_facts.append(f"Inventory host '{h['hostname']}' ({h['ip_address']}, {h['os']}) status is '{h['status']}'.")
    else:
        confirmed_facts.append(f"Host '{incident.hostname}' is not matched to an active inventory record.")
    if evidence["zabbix_problems"]:
        confirmed_facts.append(f"Found {len(evidence['zabbix_problems'])} Zabbix problem record(s) for '{incident.hostname}'.")
    if evidence["recent_jobs"]:
        confirmed_facts.append(f"Found {len(evidence['recent_jobs'])} recent Ansible job(s) targeting '{incident.hostname}'.")

    provider = (
        db.query(AIProvider)
        .filter(AIProvider.is_enabled.is_(True))
        .order_by(AIProvider.is_default.desc(), AIProvider.id.asc())
        .first()
    )

    hypotheses: List[str] = []
    impact = f"{incident.severity.upper()} impact on {incident.hostname} ({incident.category})."
    confidence = 0.45 if evidence["host"] else 0.25
    incomplete_reason: Optional[str] = None
    inv_status = "completed"
    prov_name = provider.name if provider else None
    model_name = "llama3.1:8b"

    if not provider:
        inv_status = "incomplete"
        incomplete_reason = "No enabled AI provider configured; recorded deterministic infrastructure facts only."
        hypotheses.append(f"Potential {incident.category} degradation on {incident.hostname}; manual or Zabbix metric inspection required.")
    else:
        prompt = redact_secrets(
            "You are an INFRABLE SRE investigator. Distinguish CONFIRMED FACTS from HYPOTHESES. "
            "Never fabricate logs or metrics. If evidence is insufficient, say so clearly.\n"
            f"Incident: {incident.title} (host={incident.hostname}, category={incident.category}, severity={incident.severity})\n"
            f"Evidence JSON: {json.dumps(evidence)[:3000]}\n"
            "Respond with concise JSON: {\"hypotheses\": [\"...\"], \"operational_impact\": \"...\", \"confidence\": 0.0-1.0, \"incomplete_reason\": null or \"...\"}"
        )
        chunks: List[str] = []
        try:
            async for tok in stream_provider_chat(provider, model_name, [{"role": "user", "content": prompt}]):
                chunks.append(tok)
            raw_reply = "".join(chunks).strip()
            parsed = json.loads(raw_reply) if raw_reply.startswith("{") else {}
            if isinstance(parsed.get("hypotheses"), list) and parsed["hypotheses"]:
                hypotheses = [str(x) for x in parsed["hypotheses"][:5]]
            else:
                hypotheses = [raw_reply[:500] or f"Possible {incident.category} issue on {incident.hostname}."]
            if parsed.get("operational_impact"):
                impact = str(parsed["operational_impact"])[:400]
            if isinstance(parsed.get("confidence"), (int, float)):
                confidence = max(0.0, min(1.0, float(parsed["confidence"])))
            if parsed.get("incomplete_reason"):
                incomplete_reason = str(parsed["incomplete_reason"])[:400]
                inv_status = "incomplete"
        except Exception as exc:
            inv_status = "incomplete"
            incomplete_reason = f"AI provider unavailable ({redact_secrets(str(exc))[:180]}); recorded factual evidence only."
            hypotheses.append(f"Deterministic hypothesis: {incident.category} anomaly on {incident.hostname} requires verification.")

    inv = IncidentInvestigation(
        incident_id=incident.id,
        status=inv_status,
        confirmed_facts_json=redact_secrets(json.dumps(confirmed_facts)),
        hypotheses_json=redact_secrets(json.dumps(hypotheses)),
        evidence_json=redact_secrets(json.dumps(evidence)),
        operational_impact=redact_secrets(impact),
        confidence=confidence,
        incomplete_reason=incomplete_reason,
        provider_name=prov_name,
        model_name=model_name,
        created_by_id=actor.id,
    )
    db.add(inv)
    _record_event(
        db,
        incident.id,
        "INVESTIGATION_COMPLETED",
        f"Investigation {inv_status} (confidence={confidence:.2f})",
        actor_id=actor.id,
    )
    db.add(
        AuditLog(
            user_id=actor.id,
            action="INCIDENT_INVESTIGATED",
            target=incident.incident_key,
            details=f"status={inv_status} confidence={confidence:.2f}",
        )
    )
    db.commit()
    db.refresh(inv)
    return inv


def generate_recommendation(
    db: Session,
    incident: Incident,
    actor: User,
    *,
    playbook_id: Optional[int] = None,
    extra_vars: Optional[Dict[str, Any]] = None,
    request_approval: bool = True,
) -> Tuple[RemediationRecommendation, Optional[RemediationApproval]]:
    """Create a structured remediation recommendation bound to a tamper-evident parameters_hash."""
    inv = (
        db.query(IncidentInvestigation)
        .filter(IncidentInvestigation.incident_id == incident.id)
        .order_by(IncidentInvestigation.id.desc())
        .first()
    )
    hypotheses = json.loads(inv.hypotheses_json) if inv else [f"{incident.category} anomaly on {incident.hostname}"]
    root_hyp = hypotheses[0] if hypotheses else f"{incident.category} anomaly on {incident.hostname}"

    pb: Optional[Playbook] = None
    if playbook_id is not None:
        pb = db.get(Playbook, playbook_id)
    else:
        recs = recommend_playbooks_for_problem(incident.title, db)
        if recs:
            pb = db.get(Playbook, recs[0]["playbook_id"])
        if not pb:
            pb = (
                db.query(Playbook)
                .filter(Playbook.approved.is_(True), Playbook.validation_status == "valid")
                .order_by(Playbook.id.asc())
                .first()
            )

    clean_vars = extra_vars or {}
    params_hash = compute_parameters_hash(pb.id if pb else None, incident.host_id, clean_vars)
    proposed = (
        f"Execute approved playbook '{pb.name}' against {incident.hostname}"
        if pb
        else f"Manual investigation/remediation required for {incident.hostname} (no approved playbook matched)"
    )

    rec = RemediationRecommendation(
        incident_id=incident.id,
        host_id=incident.host_id,
        root_cause_hypothesis=redact_secrets(root_hyp),
        supporting_evidence=redact_secrets(inv.confirmed_facts_json if inv else incident.summary or incident.title),
        proposed_action=proposed,
        playbook_id=pb.id if pb else None,
        extra_vars_json=json.dumps(clean_vars),
        parameters_hash=params_hash,
        risk_level="high" if incident.category in {"disk", "downtime", "service"} else "medium",
        expected_result=f"Restore healthy {incident.category} state on {incident.hostname} and clear Zabbix alert.",
        rollback_strategy="Capture pre-change state; revert modified config/service or restore from backup snapshot.",
        requires_approval=True,
    )
    db.add(rec)
    db.flush()

    approval: Optional[RemediationApproval] = None
    if request_approval:
        approval = RemediationApproval(
            incident_id=incident.id,
            recommendation_id=rec.id,
            status="pending",
            parameters_hash=params_hash,
            requested_by_id=actor.id,
        )
        db.add(approval)
        incident.status = "PENDING_APPROVAL"
    else:
        incident.status = "RECOMMENDATION_READY"

    _record_event(
        db,
        incident.id,
        "RECOMMENDATION_CREATED",
        f"Recommendation #{rec.id} created (playbook_id={rec.playbook_id}, requires_approval=True)",
        actor_id=actor.id,
    )
    db.commit()
    db.refresh(rec)
    if approval:
        db.refresh(approval)
    return rec, approval


def decide_remediation_approval(
    db: Session,
    approval: RemediationApproval,
    admin: User,
    *,
    approve: bool,
    note: Optional[str] = None,
) -> RemediationApproval:
    if approval.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Approval is already '{approval.status}'",
        )
    incident = db.get(Incident, approval.incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    approval.status = "approved" if approve else "rejected"
    approval.approved_by_id = admin.id
    approval.decision_note = redact_secrets(note) if note else None
    approval.decided_at = datetime.now(timezone.utc)
    incident.status = "APPROVED" if approve else "REJECTED"

    _record_event(
        db,
        incident.id,
        "APPROVAL_GRANTED" if approve else "APPROVAL_REJECTED",
        f"Administrator {admin.username} {approval.status} remediation #{approval.recommendation_id}",
        actor_id=admin.id,
    )
    db.add(
        AuditLog(
            user_id=admin.id,
            action="REMEDIATION_APPROVED" if approve else "REMEDIATION_REJECTED",
            target=incident.incident_key,
            details=f"approval_id={approval.id} note={approval.decision_note or ''}",
        )
    )
    db.commit()
    db.refresh(approval)
    return approval


def execute_approved_remediation(
    db: Session,
    incident: Incident,
    actor: User,
    *,
    timeout_seconds: Optional[int] = None,
) -> RemediationExecution:
    """Revalidate approval, parameters_hash, host, and playbook, then dispatch Ansible atomically."""
    approval = (
        db.query(RemediationApproval)
        .filter(RemediationApproval.incident_id == incident.id, RemediationApproval.status == "approved")
        .order_by(RemediationApproval.id.desc())
        .first()
    )
    if not approval:
        raise HTTPException(status_code=403, detail="No approved remediation found for this incident.")

    rec = db.get(RemediationRecommendation, approval.recommendation_id)
    if not rec or not rec.playbook_id:
        raise HTTPException(status_code=400, detail="Approved recommendation has no valid playbook.")

    extra_vars = json.loads(rec.extra_vars_json or "{}")
    current_hash = compute_parameters_hash(rec.playbook_id, rec.host_id, extra_vars)
    if current_hash != approval.parameters_hash:
        approval.status = "invalidated"
        incident.status = "PENDING_APPROVAL"
        _record_event(
            db,
            incident.id,
            "APPROVAL_INVALIDATED",
            "Approval invalidated because remediation parameters changed after approval.",
            actor_id=actor.id,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Remediation parameters changed after approval; approval invalidated.",
        )

    host = db.get(InventoryHost, rec.host_id) if rec.host_id else None
    if not host or not host.is_active:
        raise HTTPException(status_code=400, detail="Target inventory host is missing or inactive.")

    pb = db.get(Playbook, rec.playbook_id)
    if not pb:
        raise HTTPException(status_code=404, detail="Approved playbook not found.")
    try:
        resolved = resolve_playbook_path(pb.file_path, must_exist=True)
        verify_playbook_ready_for_execution(pb, resolved)
    except (PermissionError, FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=403, detail=str(exc))

    # Atomic state claim to prevent concurrent/duplicate remediation execution
    claimed = (
        db.query(Incident)
        .filter(Incident.id == incident.id, Incident.status == "APPROVED")
        .update({"status": "EXECUTING"}, synchronize_session=False)
    )
    if claimed == 0:
        db.rollback()
        raise HTTPException(status_code=409, detail="Incident is not in APPROVED state or execution already started.")

    job = enqueue_playbook_job(
        db,
        pb,
        [host],
        actor,
        check_mode=False,
        forks=1,
        extra_vars=extra_vars,
    )
    eff_timeout = timeout_seconds or get_settings().PLAYBOOK_TIMEOUT_SECONDS
    exe = RemediationExecution(
        incident_id=incident.id,
        recommendation_id=rec.id,
        approval_id=approval.id,
        job_id=job.id,
        status="queued",
        timeout_seconds=eff_timeout,
        executed_by_id=actor.id,
    )
    db.add(exe)
    db.flush()
    _record_event(
        db,
        incident.id,
        "REMEDIATION_EXECUTING",
        f"Dispatched Ansible job #{job.id} ({pb.name}) on {host.hostname}",
        actor_id=actor.id,
    )
    db.add(
        AuditLog(
            user_id=actor.id,
            action="REMEDIATION_EXECUTED",
            target=incident.incident_key,
            details=f"job_id={job.id} playbook={pb.name} host={host.hostname}",
        )
    )
    db.commit()
    db.refresh(exe)
    return exe


async def verify_incident_recovery(
    db: Session,
    incident: Incident,
    actor: User,
    *,
    interval_seconds: int = 15,
    max_duration_seconds: int = 180,
    escalate_on_failure: bool = True,
) -> RecoveryVerification:
    """Verify recovery via Zabbix (and host health) rather than trusting Ansible rc alone."""
    exe = (
        db.query(RemediationExecution)
        .filter(RemediationExecution.incident_id == incident.id)
        .order_by(RemediationExecution.id.desc())
        .first()
    )
    if not exe:
        raise HTTPException(status_code=400, detail="No remediation execution found to verify.")

    job = db.get(Job, exe.job_id) if exe.job_id else None
    if job and job.status in {"failed", "cancelled"}:
        exe.status = job.status
        exe.completed_at = job.completed_at or datetime.now(timezone.utc)
        incident.status = "CANCELLED" if job.status == "cancelled" else "FAILED"
        ver = RecoveryVerification(
            incident_id=incident.id,
            execution_id=exe.id,
            status="failed",
            interval_seconds=interval_seconds,
            max_duration_seconds=max_duration_seconds,
            attempts=1,
            threshold_summary="Ansible job must succeed before recovery verification.",
            zabbix_check_detail=f"Ansible job #{job.id} ended with status '{job.status}'.",
        )
        db.add(ver)
        _record_event(db, incident.id, "VERIFICATION_FAILED", ver.zabbix_check_detail or "Execution failed", actor_id=actor.id)
        db.commit()
        db.refresh(ver)
        return ver

    incident.status = "VERIFYING"
    exe.status = job.status if job else "completed"
    exe.completed_at = (job.completed_at if job else None) or datetime.now(timezone.utc)

    recovered = False
    detail = ""
    cfg = db.query(ZabbixConfig).first()
    if cfg and incident.zabbix_event_id:
        token = decrypt_secret(cfg.encrypted_token)
        probs = await zabbix_rpc_call(
            cfg.server_url,
            token,
            "problem.get",
            {"eventids": [incident.zabbix_event_id], "output": ["eventid", "name"], "recent": False},
            cfg.verify_tls,
            cfg.timeout_seconds,
        )
        if not probs:
            recovered = True
            detail = f"Zabbix confirmed event {incident.zabbix_event_id} is no longer active."
        else:
            recovered = False
            detail = f"Zabbix event {incident.zabbix_event_id} is still active."
    else:
        host = db.get(InventoryHost, incident.host_id) if incident.host_id else None
        if host and host.status == "online":
            recovered = True
            detail = f"Inventory host '{host.hostname}' is online (Zabbix event ID not bound)."
        else:
            recovered = False
            detail = "Zabbix not configured or host not verified online."

    ver = RecoveryVerification(
        incident_id=incident.id,
        execution_id=exe.id,
        status="recovered" if recovered else ("escalated" if escalate_on_failure else "failed"),
        interval_seconds=interval_seconds,
        max_duration_seconds=max_duration_seconds,
        attempts=1,
        threshold_summary=f"Zabbix problem cleared and host '{incident.hostname}' healthy.",
        zabbix_check_detail=detail,
        verified_at=datetime.now(timezone.utc) if recovered else None,
    )
    db.add(ver)

    if recovered:
        now = datetime.now(timezone.utc)
        det = incident.detected_at
        if det.tzinfo is None:
            det = det.replace(tzinfo=timezone.utc)
        incident.status = "RESOLVED"
        incident.resolved_at = now
        incident.resolution_seconds = round(max(0.0, (now - det).total_seconds()), 2)
        _record_event(db, incident.id, "INCIDENT_RESOLVED", detail, actor_id=actor.id)
    else:
        incident.status = "ESCALATED" if escalate_on_failure else "FAILED"
        _record_event(db, incident.id, "VERIFICATION_ESCALATED", detail, actor_id=actor.id)

    db.add(
        AuditLog(
            user_id=actor.id,
            action="INCIDENT_VERIFIED",
            target=incident.incident_key,
            details=f"recovered={recovered} status={incident.status}",
        )
    )
    db.commit()
    db.refresh(ver)
    return ver


def export_incidents_csv(db: Session) -> bytes:
    import csv

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Incident Key",
            "Title",
            "Host",
            "Category",
            "Severity",
            "Status",
            "Source",
            "Detected At",
            "Resolved At",
            "Resolution (s)",
        ]
    )
    for inc in db.query(Incident).order_by(Incident.id.desc()).limit(500).all():
        writer.writerow(
            [
                _csv_safe(inc.incident_key),
                _csv_safe(inc.title),
                _csv_safe(inc.hostname),
                _csv_safe(inc.category),
                _csv_safe(inc.severity),
                _csv_safe(inc.status),
                _csv_safe(inc.source),
                inc.detected_at.isoformat() if inc.detected_at else "",
                inc.resolved_at.isoformat() if inc.resolved_at else "",
                f"{inc.resolution_seconds:.2f}" if inc.resolution_seconds is not None else "",
            ]
        )
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def export_incidents_pdf(db: Session) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, topMargin=18 * mm, bottomMargin=16 * mm, leftMargin=14 * mm, rightMargin=14 * mm)
    styles = getSampleStyleSheet()
    elements: List[Any] = [
        Paragraph("INFRABLE — Autonomous Operations Incident Report", styles["Title"]),
        Spacer(1, 4 * mm),
    ]
    rows = [["Key", "Host", "Title", "Severity", "Status", "Resolution (s)"]]
    for inc in db.query(Incident).order_by(Incident.id.desc()).limit(100).all():
        rows.append(
            [
                inc.incident_key,
                inc.hostname[:24],
                inc.title[:36],
                inc.severity.upper(),
                inc.status,
                f"{inc.resolution_seconds:.1f}" if inc.resolution_seconds is not None else "—",
            ]
        )
    tbl = Table(rows, colWidths=[24 * mm, 32 * mm, 56 * mm, 22 * mm, 28 * mm, 20 * mm])
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(tbl)
    doc.build(elements)
    return buf.getvalue()
