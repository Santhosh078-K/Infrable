import hashlib
import json
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.init_db import init_db
from app.core.security import create_access_token, get_password_hash
from app.main import app
from app.models.models import (
    AuditLog,
    Incident,
    InventoryHost,
    Job,
    Playbook,
    RemediationRecommendation,
    User,
    ZabbixConfig,
)
from app.services.enterprise_service import encrypt_secret


@pytest.fixture(scope="module")
def client():
    db = SessionLocal()
    try:
        init_db(db)
    finally:
        db.close()
    with TestClient(app) as c:
        yield c


def _make_user(role: str, suffix: str) -> tuple[dict, int]:
    uname = f"auto_{role}_{suffix}"
    db = SessionLocal()
    try:
        u = User(
            username=uname,
            email=f"{uname}@nexusops.local",
            password_hash=get_password_hash("AutoOps@123"),
            role=role,
            is_active=True,
        )
        db.add(u)
        db.commit()
        db.refresh(u)
        tok = create_access_token(uname, role)
        return {"Authorization": f"Bearer {tok}"}, u.id
    finally:
        db.close()


def test_webhook_auth_dedup_and_correlation(client: TestClient):
    suffix = uuid.uuid4().hex[:6]
    # Unconfigured webhook secret fails closed (503)
    res_unconf = client.post(
        "/api/autonomous-ops/webhooks/zabbix",
        json={"hostname": f"srv-{suffix}", "title": "Linux disk usage above 95%", "severity": "high"},
    )
    assert res_unconf.status_code == 503

    with patch("app.api.autonomous_ops.get_settings") as mock_set:
        mock_set.return_value.ZABBIX_WEBHOOK_SECRET = "wh-secret-123"
        # Invalid secret -> 401
        assert client.post(
            "/api/autonomous-ops/webhooks/zabbix",
            headers={"X-NexusOps-Webhook-Secret": "wrong"},
            json={"hostname": f"srv-{suffix}", "title": "Linux disk usage above 95%"},
        ).status_code == 401

        # First alert creates incident
        r1 = client.post(
            "/api/autonomous-ops/webhooks/zabbix",
            headers={"X-NexusOps-Webhook-Secret": "wh-secret-123"},
            json={"hostname": f"srv-{suffix}", "title": "Linux disk usage above 95%", "zabbix_event_id": f"ev-{suffix}"},
        )
        assert r1.status_code == 201
        assert r1.json()["created"] is True
        inc_id = r1.json()["incident"]["id"]

        # Duplicate event ID -> correlated, not duplicated
        r2 = client.post(
            "/api/autonomous-ops/webhooks/zabbix",
            headers={"X-NexusOps-Webhook-Secret": "wh-secret-123"},
            json={"hostname": f"srv-{suffix}", "title": "Linux disk usage above 95%", "zabbix_event_id": f"ev-{suffix}"},
        )
        assert r2.status_code == 201
        assert r2.json()["created"] is False
        assert r2.json()["incident"]["id"] == inc_id

        # Same host + category -> correlated
        r3 = client.post(
            "/api/autonomous-ops/webhooks/zabbix",
            headers={"X-NexusOps-Webhook-Secret": "wh-secret-123"},
            json={"hostname": f"srv-{suffix}", "title": "Filesystem /var space critical", "zabbix_event_id": f"ev2-{suffix}"},
        )
        assert r3.status_code == 201
        assert r3.json()["created"] is False
        assert r3.json()["incident"]["id"] == inc_id

    db = SessionLocal()
    try:
        db.query(Incident).filter(Incident.id == inc_id).delete()
        db.commit()
    finally:
        db.close()


def test_end_to_end_incident_to_recovery_rbac_and_tamper_protection(client: TestClient, tmp_path: Path):
    suffix = uuid.uuid4().hex[:6]
    admin_h, admin_id = _make_user("administrator", suffix)
    op_h, op_id = _make_user("operator", suffix)
    vw_h, vw_id = _make_user("viewer", suffix)

    pb_file = tmp_path / f"remediate_{suffix}.yml"
    pb_content = "- hosts: all\n  tasks:\n    - name: Cleanup\n      debug: msg=ok\n"
    pb_file.write_text(pb_content, encoding="utf-8")
    pb_hash = hashlib.sha256(pb_content.encode("utf-8")).hexdigest()

    db = SessionLocal()
    host_id = pb_id = inc_id = None
    try:
        host = InventoryHost(
            hostname=f"auto-lin-{suffix}",
            ip_address="10.95.0.10",
            operating_system="Ubuntu 24.04",
            connection_type="ssh",
            status="online",
            is_active=True,
        )
        pb = Playbook(
            name=f"disk_clean_{suffix}",
            file_path=f"audits/remediate_{suffix}.yml",
            category="audits",
            os_compatibility="linux",
            approved=True,
            validation_status="valid",
            validated_content_hash=pb_hash,
        )
        cfg = db.query(ZabbixConfig).first()
        if not cfg:
            cfg = ZabbixConfig(
                server_url="https://zabbix.company.lan",
                encrypted_token=encrypt_secret("zbx-tok"),
                verify_tls=True,
                timeout_seconds=10,
            )
            db.add(cfg)
        db.add_all([host, pb])
        db.commit()
        db.refresh(host)
        db.refresh(pb)
        host_id, pb_id = host.id, pb.id
    finally:
        db.close()

    try:
        # 1. Viewer cannot ingest
        assert client.post(
            "/api/autonomous-ops/incidents/ingest-zabbix",
            headers=vw_h,
            json={"hostname": f"auto-lin-{suffix}", "title": "Linux disk usage above 95%"},
        ).status_code == 403

        # 2. Operator ingests Zabbix incident
        ing = client.post(
            "/api/autonomous-ops/incidents/ingest-zabbix",
            headers=op_h,
            json={"hostname": f"auto-lin-{suffix}", "title": "Linux disk usage above 95%", "severity": "high", "zabbix_event_id": f"zbx-{suffix}"},
        )
        assert ing.status_code == 201
        inc_id = ing.json()["incident"]["id"]

        # 3. AI investigation (incomplete provider fallback tested cleanly)
        async def _fail_stream(*_a, **_kw):
            raise RuntimeError("Ollama offline")
            yield ""

        with patch("app.services.autonomous_ops.stream_provider_chat", side_effect=_fail_stream):
            inv = client.post(f"/api/autonomous-ops/incidents/{inc_id}/investigate", headers=op_h)
            assert inv.status_code == 200
            assert inv.json()["status"] == "incomplete"

        # 4. Recommendation + Approval request
        rec = client.post(
            f"/api/autonomous-ops/incidents/{inc_id}/recommend",
            headers=op_h,
            json={"playbook_id": pb_id, "extra_vars": {"target_fs": "/var"}, "request_approval": True},
        )
        assert rec.status_code == 200
        appr_id = rec.json()["approval_id"]

        # Operator cannot approve
        assert client.post(f"/api/autonomous-ops/approvals/{appr_id}/approve", headers=op_h, json={}).status_code == 403

        # Admin approves
        assert client.post(f"/api/autonomous-ops/approvals/{appr_id}/approve", headers=admin_h, json={"decision_note": "Approved"}).status_code == 200

        # Parameter tampering invalidates approval
        db = SessionLocal()
        try:
            r_obj = db.query(RemediationRecommendation).filter(RemediationRecommendation.incident_id == inc_id).first()
            r_obj.extra_vars_json = json.dumps({"target_fs": "/"})
            db.commit()
        finally:
            db.close()

        tamper_res = client.post(f"/api/autonomous-ops/incidents/{inc_id}/execute", headers=admin_h)
        assert tamper_res.status_code == 409

        # Restore extra_vars & re-recommend + approve cleanly
        rec2 = client.post(
            f"/api/autonomous-ops/incidents/{inc_id}/recommend",
            headers=op_h,
            json={"playbook_id": pb_id, "extra_vars": {"target_fs": "/var"}, "request_approval": True},
        )
        appr2_id = rec2.json()["approval_id"]
        assert client.post(f"/api/autonomous-ops/approvals/{appr2_id}/approve", headers=admin_h, json={}).status_code == 200

        # 5. Execute Ansible job (mocked enqueue + resolve_playbook_path, real Job row for FK)
        db = SessionLocal()
        try:
            real_job = Job(job_name=f"auto-remed-{suffix}", playbook_id=pb_id, status="queued", started_by=admin_id)
            db.add(real_job)
            db.commit()
            db.refresh(real_job)
            real_job_id = real_job.id
        finally:
            db.close()

        fake_job = MagicMock(id=real_job_id, status="queued")
        with (
            patch("app.services.autonomous_ops.resolve_playbook_path", return_value=pb_file),
            patch("app.services.autonomous_ops.enqueue_playbook_job", return_value=fake_job),
        ):
            exe = client.post(f"/api/autonomous-ops/incidents/{inc_id}/execute", headers=admin_h)
            assert exe.status_code == 200
            assert exe.json()["job_id"] == real_job_id

            # Concurrent/duplicate execute blocked (409)
            assert client.post(f"/api/autonomous-ops/incidents/{inc_id}/execute", headers=admin_h).status_code == 409

        # 6. Zabbix verification confirms problem cleared -> RESOLVED
        with patch("app.services.autonomous_ops.zabbix_rpc_call", new=AsyncMock(return_value=[])):
            ver = client.post(f"/api/autonomous-ops/incidents/{inc_id}/verify", headers=op_h, json={})
            assert ver.status_code == 200
            assert ver.json()["status"] == "recovered"

        detail = client.get(f"/api/autonomous-ops/incidents/{inc_id}", headers=vw_h).json()
        assert detail["incident"]["status"] == "RESOLVED"
        assert detail["incident"]["resolution_seconds"] is not None

        # 7. Dashboard & CSV/PDF exports
        dash = client.get("/api/autonomous-ops/dashboard", headers=vw_h)
        assert dash.status_code == 200 and dash.json()["recovered_incidents"] >= 1
        csv_res = client.get("/api/autonomous-ops/reports/export/csv", headers=vw_h)
        assert csv_res.status_code == 200 and f"auto-lin-{suffix}" in csv_res.text
        pdf_res = client.get("/api/autonomous-ops/reports/export/pdf", headers=vw_h)
        assert pdf_res.status_code == 200 and pdf_res.content.startswith(b"%PDF")
    finally:
        db = SessionLocal()
        try:
            if inc_id:
                db.query(Incident).filter(Incident.id == inc_id).delete()
            if pb_id:
                db.query(Playbook).filter(Playbook.id == pb_id).delete()
            if host_id:
                db.query(InventoryHost).filter(InventoryHost.id == host_id).delete()
            db.query(AuditLog).filter(AuditLog.user_id.in_([admin_id, op_id, vw_id])).delete(synchronize_session=False)
            db.query(User).filter(User.id.in_([admin_id, op_id, vw_id])).delete(synchronize_session=False)
            db.commit()
        finally:
            db.close()
