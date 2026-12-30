import hmac
import json
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import require_admin, require_operator, require_viewer
from app.models.models import (
    AuditLog,
    Incident,
    IncidentEvent,
    IncidentInvestigation,
    InventoryHost,
    RecoveryVerification,
    RemediationApproval,
    RemediationExecution,
    RemediationRecommendation,
    User,
    ZabbixConfig,
    ZabbixProblem,
)
from app.services.autonomous_ops import (
    ACTIVE_INCIDENT_STATUSES,
    decide_remediation_approval,
    execute_approved_remediation,
    export_incidents_csv,
    export_incidents_pdf,
    generate_recommendation,
    ingest_zabbix_alert,
    investigate_incident,
    verify_incident_recovery,
)
from app.workers.playbook_worker import request_job_cancellation

router = APIRouter(prefix="/api/autonomous-ops", tags=["Autonomous Operations"])


class ZabbixAlertIn(BaseModel):
    hostname: str = Field(..., min_length=1, max_length=255)
    title: str = Field(..., min_length=1, max_length=255)
    severity: str = Field(default="warning", max_length=32)
    zabbix_event_id: Optional[str] = Field(default=None, max_length=64)
    summary: Optional[str] = None


class AssignIn(BaseModel):
    user_id: Optional[int] = None


class RecommendIn(BaseModel):
    playbook_id: Optional[int] = None
    extra_vars: Dict[str, Any] = Field(default_factory=dict)
    request_approval: bool = True


class DecisionIn(BaseModel):
    decision_note: Optional[str] = Field(default=None, max_length=500)


class VerifyIn(BaseModel):
    interval_seconds: int = Field(default=15, ge=5, le=120)
    max_duration_seconds: int = Field(default=180, ge=15, le=1800)
    escalate_on_failure: bool = True


def _serialize_incident(inc: Incident) -> Dict[str, Any]:
    return {
        "id": inc.id,
        "incident_key": inc.incident_key,
        "correlation_key": inc.correlation_key,
        "title": inc.title,
        "category": inc.category,
        "severity": inc.severity,
        "status": inc.status,
        "source": inc.source,
        "zabbix_event_id": inc.zabbix_event_id,
        "host_id": inc.host_id,
        "hostname": inc.hostname,
        "summary": inc.summary,
        "assigned_to_id": inc.assigned_to_id,
        "acknowledged_by_id": inc.acknowledged_by_id,
        "acknowledged_at": inc.acknowledged_at.isoformat() if inc.acknowledged_at else None,
        "detected_at": inc.detected_at.isoformat() if inc.detected_at else None,
        "resolved_at": inc.resolved_at.isoformat() if inc.resolved_at else None,
        "resolution_seconds": inc.resolution_seconds,
    }


@router.get("/dashboard")
def get_autonomous_dashboard(db: Session = Depends(get_db), _: User = Depends(require_viewer)):
    all_inc = db.query(Incident).all()
    monitored_hosts = db.query(InventoryHost).filter(InventoryHost.is_active.is_(True)).count()
    pending_approvals = db.query(RemediationApproval).filter(RemediationApproval.status == "pending").count()
    executions = db.query(RemediationExecution).count()
    failed_executions = db.query(RemediationExecution).filter(RemediationExecution.status == "failed").count()
    resolved = [i for i in all_inc if i.status == "RESOLVED"]
    durations = [i.resolution_seconds for i in resolved if i.resolution_seconds is not None]
    avg_res = round(sum(durations) / len(durations), 2) if durations else 0.0

    return {
        "monitored_hosts": monitored_hosts,
        "active_incidents": sum(1 for i in all_inc if i.status in ACTIVE_INCIDENT_STATUSES),
        "critical_incidents": sum(
            1 for i in all_inc if i.status in ACTIVE_INCIDENT_STATUSES and i.severity in {"disaster", "high", "critical"}
        ),
        "investigating_incidents": sum(1 for i in all_inc if i.status == "INVESTIGATING"),
        "pending_approvals": pending_approvals,
        "remediation_executions": executions,
        "recovered_incidents": len(resolved),
        "failed_remediations": failed_executions,
        "avg_resolution_seconds": avg_res,
        "zabbix_configured": db.query(ZabbixConfig).first() is not None,
    }


@router.get("/incidents")
def list_incidents(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    severity: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(require_viewer),
):
    q = db.query(Incident)
    if status_filter:
        q = q.filter(Incident.status == status_filter)
    if severity:
        q = q.filter(Incident.severity == severity.lower())
    if category:
        q = q.filter(Incident.category == category.lower())
    if search:
        like = f"%{search.strip()}%"
        q = q.filter((Incident.title.ilike(like)) | (Incident.hostname.ilike(like)) | (Incident.incident_key.ilike(like)))
    rows = q.order_by(Incident.id.desc()).limit(200).all()
    return [_serialize_incident(r) for r in rows]


@router.get("/incidents/{incident_id}")
def get_incident_detail(incident_id: int, db: Session = Depends(get_db), _: User = Depends(require_viewer)):
    inc = db.get(Incident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    events = db.query(IncidentEvent).filter(IncidentEvent.incident_id == inc.id).order_by(IncidentEvent.id.asc()).all()
    invs = db.query(IncidentInvestigation).filter(IncidentInvestigation.incident_id == inc.id).order_by(IncidentInvestigation.id.desc()).all()
    recs = db.query(RemediationRecommendation).filter(RemediationRecommendation.incident_id == inc.id).order_by(RemediationRecommendation.id.desc()).all()
    apprs = db.query(RemediationApproval).filter(RemediationApproval.incident_id == inc.id).order_by(RemediationApproval.id.desc()).all()
    exes = db.query(RemediationExecution).filter(RemediationExecution.incident_id == inc.id).order_by(RemediationExecution.id.desc()).all()
    vers = db.query(RecoveryVerification).filter(RecoveryVerification.incident_id == inc.id).order_by(RecoveryVerification.id.desc()).all()

    return {
        "incident": _serialize_incident(inc),
        "events": [
            {
                "id": e.id,
                "event_type": e.event_type,
                "external_event_id": e.external_event_id,
                "message": e.message,
                "created_at": e.created_at.isoformat() if e.created_at else None,
            }
            for e in events
        ],
        "investigations": [
            {
                "id": i.id,
                "status": i.status,
                "confirmed_facts": json.loads(i.confirmed_facts_json or "[]"),
                "hypotheses": json.loads(i.hypotheses_json or "[]"),
                "operational_impact": i.operational_impact,
                "confidence": i.confidence,
                "incomplete_reason": i.incomplete_reason,
                "provider_name": i.provider_name,
                "model_name": i.model_name,
                "created_at": i.created_at.isoformat() if i.created_at else None,
            }
            for i in invs
        ],
        "recommendations": [
            {
                "id": r.id,
                "root_cause_hypothesis": r.root_cause_hypothesis,
                "supporting_evidence": r.supporting_evidence,
                "proposed_action": r.proposed_action,
                "playbook_id": r.playbook_id,
                "extra_vars": json.loads(r.extra_vars_json or "{}"),
                "parameters_hash": r.parameters_hash,
                "risk_level": r.risk_level,
                "expected_result": r.expected_result,
                "rollback_strategy": r.rollback_strategy,
                "requires_approval": r.requires_approval,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in recs
        ],
        "approvals": [
            {
                "id": a.id,
                "recommendation_id": a.recommendation_id,
                "status": a.status,
                "parameters_hash": a.parameters_hash,
                "approved_by_id": a.approved_by_id,
                "decision_note": a.decision_note,
                "decided_at": a.decided_at.isoformat() if a.decided_at else None,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in apprs
        ],
        "executions": [
            {
                "id": x.id,
                "job_id": x.job_id,
                "status": x.status,
                "timeout_seconds": x.timeout_seconds,
                "error_message": x.error_message,
                "started_at": x.started_at.isoformat() if x.started_at else None,
                "completed_at": x.completed_at.isoformat() if x.completed_at else None,
            }
            for x in exes
        ],
        "verifications": [
            {
                "id": v.id,
                "status": v.status,
                "attempts": v.attempts,
                "threshold_summary": v.threshold_summary,
                "zabbix_check_detail": v.zabbix_check_detail,
                "verified_at": v.verified_at.isoformat() if v.verified_at else None,
            }
            for v in vers
        ],
    }


@router.post("/incidents/ingest-zabbix", status_code=status.HTTP_201_CREATED)
def ingest_from_zabbix_or_alert(
    payload: Optional[ZabbixAlertIn] = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_operator),
):
    if payload is not None:
        inc, created = ingest_zabbix_alert(
            db,
            hostname=payload.hostname,
            title=payload.title,
            severity=payload.severity,
            zabbix_event_id=payload.zabbix_event_id,
            summary=payload.summary,
            actor_id=user.id,
        )
        return {"incident": _serialize_incident(inc), "created": created}

    problems = db.query(ZabbixProblem).filter(ZabbixProblem.status == "problem").all()
    created_count = 0
    correlated_count = 0
    for p in problems:
        _, created = ingest_zabbix_alert(
            db,
            hostname=p.hostname,
            title=p.problem_name,
            severity=p.severity,
            zabbix_event_id=p.event_id,
            actor_id=user.id,
        )
        if created:
            created_count += 1
        else:
            correlated_count += 1
    return {"created": created_count, "correlated": correlated_count}


@router.post("/webhooks/zabbix", status_code=status.HTTP_201_CREATED)
def zabbix_webhook_ingest(
    payload: ZabbixAlertIn,
    x_nexusops_webhook_secret: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    secret = get_settings().ZABBIX_WEBHOOK_SECRET.strip()
    if not secret:
        raise HTTPException(status_code=503, detail="Zabbix webhook secret is not configured.")
    if not x_nexusops_webhook_secret or not hmac.compare_digest(x_nexusops_webhook_secret, secret):
        raise HTTPException(status_code=401, detail="Invalid webhook secret.")
    inc, created = ingest_zabbix_alert(
        db,
        hostname=payload.hostname,
        title=payload.title,
        severity=payload.severity,
        zabbix_event_id=payload.zabbix_event_id,
        summary=payload.summary,
        source="zabbix_webhook",
    )
    return {"incident": _serialize_incident(inc), "created": created}


@router.post("/incidents/{incident_id}/acknowledge")
def acknowledge_incident(incident_id: int, db: Session = Depends(get_db), user: User = Depends(require_operator)):
    inc = db.get(Incident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    inc.acknowledged_by_id = user.id
    inc.acknowledged_at = datetime.now(timezone.utc)
    db.add(AuditLog(user_id=user.id, action="INCIDENT_ACKNOWLEDGED", target=inc.incident_key, details=f"by={user.username}"))
    db.commit()
    return _serialize_incident(inc)


@router.post("/incidents/{incident_id}/assign")
def assign_incident(incident_id: int, payload: AssignIn, db: Session = Depends(get_db), user: User = Depends(require_operator)):
    inc = db.get(Incident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    if payload.user_id is not None and not db.get(User, payload.user_id):
        raise HTTPException(status_code=404, detail="Assignee user not found")
    inc.assigned_to_id = payload.user_id
    db.commit()
    return _serialize_incident(inc)


@router.post("/incidents/{incident_id}/investigate")
async def trigger_investigation(incident_id: int, db: Session = Depends(get_db), user: User = Depends(require_operator)):
    inc = db.get(Incident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    inv = await investigate_incident(db, inc, user)
    return {"id": inv.id, "status": inv.status, "confidence": inv.confidence, "incomplete_reason": inv.incomplete_reason}


@router.post("/incidents/{incident_id}/recommend")
def trigger_recommendation(
    incident_id: int,
    payload: RecommendIn = RecommendIn(),
    db: Session = Depends(get_db),
    user: User = Depends(require_operator),
):
    inc = db.get(Incident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    rec, appr = generate_recommendation(
        db,
        inc,
        user,
        playbook_id=payload.playbook_id,
        extra_vars=payload.extra_vars,
        request_approval=payload.request_approval,
    )
    return {"recommendation_id": rec.id, "approval_id": appr.id if appr else None, "parameters_hash": rec.parameters_hash}


@router.post("/approvals/{approval_id}/approve")
def approve_remediation(approval_id: int, payload: DecisionIn = DecisionIn(), db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    appr = db.get(RemediationApproval, approval_id)
    if not appr:
        raise HTTPException(status_code=404, detail="Approval not found")
    res = decide_remediation_approval(db, appr, admin, approve=True, note=payload.decision_note)
    return {"approval_id": res.id, "status": res.status}


@router.post("/approvals/{approval_id}/reject")
def reject_remediation(approval_id: int, payload: DecisionIn = DecisionIn(), db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    appr = db.get(RemediationApproval, approval_id)
    if not appr:
        raise HTTPException(status_code=404, detail="Approval not found")
    res = decide_remediation_approval(db, appr, admin, approve=False, note=payload.decision_note)
    return {"approval_id": res.id, "status": res.status}


@router.post("/incidents/{incident_id}/execute")
def execute_remediation(incident_id: int, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    inc = db.get(Incident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    exe = execute_approved_remediation(db, inc, admin)
    return {"execution_id": exe.id, "job_id": exe.job_id, "status": exe.status}


@router.post("/incidents/{incident_id}/cancel")
def cancel_remediation(incident_id: int, db: Session = Depends(get_db), user: User = Depends(require_operator)):
    inc = db.get(Incident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    exe = db.query(RemediationExecution).filter(RemediationExecution.incident_id == inc.id).order_by(RemediationExecution.id.desc()).first()
    if exe and exe.job_id:
        request_job_cancellation(exe.job_id)
    inc.status = "CANCELLED"
    db.add(AuditLog(user_id=user.id, action="INCIDENT_CANCELLED", target=inc.incident_key, details=f"by={user.username}"))
    db.commit()
    return _serialize_incident(inc)


@router.post("/incidents/{incident_id}/verify")
async def verify_recovery(
    incident_id: int,
    payload: VerifyIn = VerifyIn(),
    db: Session = Depends(get_db),
    user: User = Depends(require_operator),
):
    inc = db.get(Incident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    ver = await verify_incident_recovery(
        db,
        inc,
        user,
        interval_seconds=payload.interval_seconds,
        max_duration_seconds=payload.max_duration_seconds,
        escalate_on_failure=payload.escalate_on_failure,
    )
    return {"verification_id": ver.id, "status": ver.status, "detail": ver.zabbix_check_detail}


@router.get("/reports/export/csv")
def export_incident_csv_endpoint(db: Session = Depends(get_db), _: User = Depends(require_viewer)):
    return Response(
        content=export_incidents_csv(db),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="nexusops_incidents.csv"'},
    )


@router.get("/reports/export/pdf")
def export_incident_pdf_endpoint(db: Session = Depends(get_db), _: User = Depends(require_viewer)):
    return Response(
        content=export_incidents_pdf(db),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="nexusops_incidents.pdf"'},
    )
