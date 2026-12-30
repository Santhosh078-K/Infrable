import hashlib
import io
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from app.core.config import get_settings
from app.core.database import SessionLocal, engine
from app.core.init_db import init_db
from app.core.redaction import redact_secrets
from app.core.security import create_access_token, get_password_hash
from app.core.url_safety import is_local_url, validate_outbound_url
from app.main import app
from app.models.models import (
    ApprovalRequest,
    AuditLog,
    InventoryHost,
    Job,
    Playbook,
    SoftwareDeployment,
    SoftwarePackage,
    User,
    UserSession,
)
from app.services.ai.tools import execute_tool_with_timeout
from app.services.enterprise_service import verify_backup_checksum
from app.services.onboarding_service import validate_ssh_username
from app.services.playbook_service import verify_playbook_ready_for_execution
from app.services.report_service import _csv_safe
from app.services.software_service import download_and_cache_package


@pytest.fixture(scope="module")
def client():
    db = SessionLocal()
    try:
        init_db(db)
    finally:
        db.close()
    with TestClient(app) as c:
        yield c


def _create_user(username: str, role: str, password: str = "StrongPass@123") -> int:
    db = SessionLocal()
    try:
        u = User(
            username=username,
            email=f"{username}@nexusops.local",
            password_hash=get_password_hash(password),
            role=role,
            is_active=True,
        )
        db.add(u)
        db.commit()
        db.refresh(u)
        return u.id
    finally:
        db.close()


def _cleanup_user(uid: int, username: str) -> None:
    db = SessionLocal()
    try:
        db.query(UserSession).filter(UserSession.user_id == uid).delete()
        db.query(AuditLog).filter(AuditLog.user_id == uid).delete()
        db.query(AuditLog).filter(AuditLog.target == username).delete()
        db.query(User).filter(User.id == uid).delete()
        db.commit()
    finally:
        db.close()


def test_readiness_endpoint_and_ai_indexes_migration(client: TestClient):
    res = client.get("/api/health/ready")
    assert res.status_code == 200
    assert res.json()["database"] == "ok"

    inspector = inspect(engine)
    session_indexes = {ix["name"] for ix in inspector.get_indexes("ai_sessions")}
    assert "ix_ai_sessions_agent_id" in session_indexes
    assert "ix_ai_sessions_provider_id" in session_indexes
    assert "ix_ai_sessions_host_id" in session_indexes
    usage_indexes = {ix["name"] for ix in inspector.get_indexes("ai_usage_logs")}
    assert "ix_ai_usage_logs_session_id" in usage_indexes
    assert "ix_ai_usage_logs_user_id" in usage_indexes
    assert "ix_ai_usage_logs_provider_id" in usage_indexes


def test_jwt_session_persistence_logout_and_password_reset_revocation(client: TestClient):
    suffix = uuid.uuid4().hex[:6]
    admin_name = f"exc_admin_{suffix}"
    user_name = f"exc_user_{suffix}"
    admin_id = _create_user(admin_name, "administrator")
    user_id = _create_user(user_name, "operator")
    try:
        login_res = client.post(
            "/api/auth/login",
            data={"username": user_name, "password": "StrongPass@123"},
        )
        assert login_res.status_code == 200
        tok = login_res.cookies.get("nexusops_session")
        h = {"Authorization": f"Bearer {tok}"}

        assert client.get("/api/auth/me", headers=h).status_code == 200

        # Logout revokes JWT server-side
        lo = client.post("/api/auth/logout", headers=h)
        assert lo.status_code == 200
        assert client.get("/api/auth/me", headers=h).status_code == 401

        # Re-login then admin resets password -> active JWT invalidated
        tok2 = client.post(
            "/api/auth/login",
            data={"username": user_name, "password": "StrongPass@123"},
        ).cookies.get("nexusops_session")
        h2 = {"Authorization": f"Bearer {tok2}"}
        assert client.get("/api/auth/me", headers=h2).status_code == 200

        admin_tok = client.post(
            "/api/auth/login",
            data={"username": admin_name, "password": "StrongPass@123"},
        ).cookies.get("nexusops_session")
        admin_h = {"Authorization": f"Bearer {admin_tok}"}
        rp = client.post(
            f"/api/users/{user_id}/reset-password",
            headers=admin_h,
            json={"new_password": "NewStrongPassword@99"},
        )
        assert rp.status_code == 200
        assert client.get("/api/auth/me", headers=h2).status_code == 401
    finally:
        _cleanup_user(user_id, user_name)
        _cleanup_user(admin_id, admin_name)


def test_viewer_cannot_access_other_users_jobs_deployments_or_reports(client: TestClient):
    suffix = uuid.uuid4().hex[:6]
    admin_name = f"rbac_adm_{suffix}"
    viewer_name = f"rbac_vw_{suffix}"
    admin_id = _create_user(admin_name, "administrator")
    viewer_id = _create_user(viewer_name, "viewer")
    job_id = dep_id = None
    try:
        db = SessionLocal()
        try:
            job = Job(job_name=f"secret-job-{suffix}", status="completed", started_by=admin_id)
            dep = SoftwareDeployment(
                package_name=f"pkg-{suffix}",
                package_version="1.0",
                target_os="linux",
                target_hosts="test-host",
                status="success",
                started_by=admin_id,
            )
            db.add_all([job, dep])
            db.commit()
            db.refresh(job)
            db.refresh(dep)
            job_id, dep_id = job.id, dep.id
        finally:
            db.close()

        vh = {"Authorization": f"Bearer {create_access_token(viewer_name, 'viewer')}"}
        assert client.get(f"/api/jobs/{job_id}", headers=vh).status_code == 403
        assert client.get(f"/api/software/deployments/{dep_id}", headers=vh).status_code == 403
        assert all(j["id"] != job_id for j in client.get("/api/jobs", headers=vh).json())
        assert all(d["id"] != dep_id for d in client.get("/api/software/deployments", headers=vh).json())
        rep_items = client.get("/api/reports/executions", headers=vh).json()["items"]
        assert all(r["id"] != job_id for r in rep_items)
    finally:
        db = SessionLocal()
        try:
            if job_id:
                db.query(Job).filter(Job.id == job_id).delete()
            if dep_id:
                db.query(SoftwareDeployment).filter(SoftwareDeployment.id == dep_id).delete()
            db.commit()
        finally:
            db.close()
        _cleanup_user(viewer_id, viewer_name)
        _cleanup_user(admin_id, admin_name)


def test_centralized_redaction_and_csv_formula_neutralization():
    assert redact_secrets("password=SuperSecret123") == "[REDACTED]"
    assert redact_secrets("Bearer abc.def.ghi") == "[REDACTED]"
    assert "my secret pass" not in redact_secrets('password="my secret pass"')
    assert "privbody" not in redact_secrets("-----BEGIN RSA PRIVATE KEY-----\nprivbody\n-----END RSA PRIVATE KEY-----")
    assert "pass123" not in redact_secrets("https://alice:pass123@example.com/pkg.deb")
    assert "tok999" not in redact_secrets("x-api-key: tok999")
    assert "Basic " not in redact_secrets("Authorization: Basic dXNlcjpwYXNz")

    assert _csv_safe("=cmd|' /C calc'!A0").startswith("'")
    assert _csv_safe("+SUM(A1)").startswith("'")
    assert _csv_safe("-1+1").startswith("'")
    assert _csv_safe("@mention").startswith("'")
    assert _csv_safe("normal-host") == "normal-host"


def test_url_safety_ssrf_and_ssh_username_validation():
    assert is_local_url("http://127.0.0.1:11434") is True
    assert is_local_url("http://192.168.1.10:8000") is True
    assert is_local_url("https://172.0.0.1") is False
    assert is_local_url("https://10.example.com") is False

    for bad in ("file:///etc/passwd", "http://169.254.169.254/latest/meta-data", "https://user:pass@example.com", "https://metadata.google.internal"):
        with pytest.raises(ValueError):
            validate_outbound_url(bad, allow_private=True, resolve_dns=False)

    with pytest.raises(Exception):
        validate_ssh_username("-oProxyCommand=id")
    with pytest.raises(Exception):
        validate_ssh_username("bad user")
    assert validate_ssh_username("ansible_ops") == "ansible_ops"


@pytest.mark.asyncio
async def test_software_download_blocks_ssrf_redirect():
    pkg = SoftwarePackage(
        id=999999,
        name="ssrf-test",
        version="1.0",
        operating_system="linux",
        package_type="deb",
    )
    redirect_resp = httpx.Response(
        302, headers={"location": "http://169.254.169.254/latest/meta-data"}
    )

    class _FakeStream:
        async def __aenter__(self):
            return redirect_resp

        async def __aexit__(self, *_a):
            return False

    fake_client = MagicMock()
    fake_client.stream = MagicMock(return_value=_FakeStream())
    fake_client.__aenter__ = AsyncMock(return_value=fake_client)
    fake_client.__aexit__ = AsyncMock(return_value=None)

    with (
        patch("app.services.software_service.validate_outbound_url", side_effect=[
            "https://downloads.example.org/pkg.deb",
            ValueError("Blocked metadata IP"),
        ]),
        patch("httpx.AsyncClient", return_value=fake_client),
    ):
        with pytest.raises(Exception) as exc:
            await download_and_cache_package(
                pkg, "https://downloads.example.org/pkg.deb", allowed_domain="downloads.example.org"
            )
        assert "redirect" in str(exc.value).lower()


def test_playbook_drift_check_and_backup_path_containment(tmp_path: Path):
    pb_file = tmp_path / "drift.yml"
    pb_file.write_text("- hosts: all\n  tasks: []\n", encoding="utf-8")
    good_hash = hashlib.sha256(pb_file.read_text(encoding="utf-8").encode("utf-8")).hexdigest()
    pb = Playbook(
        name="drift",
        file_path="audits/drift.yml",
        approved=True,
        validation_status="valid",
        validated_content_hash=good_hash,
    )
    verify_playbook_ready_for_execution(pb, pb_file)

    pb_file.write_text("- hosts: all\n  tasks:\n    - name: tamper\n      debug: msg=hi\n", encoding="utf-8")
    with pytest.raises(PermissionError, match="changed since validation"):
        verify_playbook_ready_for_execution(pb, pb_file)

    # Backup path traversal must return False
    assert verify_backup_checksum("/etc/passwd", "0" * 64) is False


def test_external_ai_provider_policy_and_inventory_schema_and_approval_redecision(client: TestClient):
    suffix = uuid.uuid4().hex[:6]
    admin_name = f"pol_adm_{suffix}"
    admin_id = _create_user(admin_name, "administrator")
    op_name = f"pol_op_{suffix}"
    op_id = _create_user(op_name, "operator")
    admin_h = {"Authorization": f"Bearer {create_access_token(admin_name, 'administrator')}"}
    try:
        # External cloud AI provider blocked by default policy
        res = client.post(
            "/api/ai/command-center/providers",
            headers=admin_h,
            json={"name": f"Cloud-{suffix}", "provider_type": "openai", "base_url": "https://api.openai.com"},
        )
        assert res.status_code == 403

        # INI header injection blocked by GroupCreateRequest validation
        bad_grp = client.post("/api/inventory/groups", headers=admin_h, json={"name": "bad]\n[evil"})
        assert bad_grp.status_code == 422

        # SSH option injection blocked in HostCreateRequest
        bad_host = client.post(
            "/api/inventory/hosts",
            headers=admin_h,
            json={"hostname": f"h-{suffix}", "ip_address": "10.99.9.9", "ansible_user": "-oProxyCommand=id"},
        )
        assert bad_host.status_code == 422

        # Approval cannot be flipped after decision
        db = SessionLocal()
        try:
            req = ApprovalRequest(
                request_type="schedule",
                target_name=f"tgt-{suffix}",
                requested_by=op_id,
                status="pending",
            )
            db.add(req)
            db.commit()
            db.refresh(req)
            req_id = req.id
        finally:
            db.close()
        assert client.post(f"/api/approvals/{req_id}/decide", headers=admin_h, json={"decision": "approved"}).status_code == 200
        assert client.post(f"/api/approvals/{req_id}/decide", headers=admin_h, json={"decision": "rejected"}).status_code == 400
    finally:
        db = SessionLocal()
        try:
            db.query(ApprovalRequest).filter(ApprovalRequest.target_name == f"tgt-{suffix}").delete()
            db.commit()
        finally:
            db.close()
        _cleanup_user(op_id, op_name)
        _cleanup_user(admin_id, admin_name)


def test_silent_args_update_resets_args_approved(client: TestClient):
    suffix = uuid.uuid4().hex[:6]
    admin_name = f"pkg_adm_{suffix}"
    admin_id = _create_user(admin_name, "administrator")
    admin_h = {"Authorization": f"Bearer {create_access_token(admin_name, 'administrator')}"}
    pkg_id = None
    try:
        res = client.post(
            "/api/software/packages",
            headers=admin_h,
            json={
                "name": f"exe-{suffix}",
                "version": "1.0",
                "operating_system": "windows",
                "package_type": "exe",
                "silent_args": "/S",
                "args_approved": True,
            },
        )
        assert res.status_code == 201
        pkg_id = res.json()["id"]
        assert res.json()["args_approved"] is True

        upd = client.put(
            f"/api/software/packages/{pkg_id}",
            headers=admin_h,
            json={"silent_args": "/SILENT /NORESTART"},
        )
        assert upd.status_code == 200
        assert upd.json()["args_approved"] is False
    finally:
        if pkg_id:
            client.delete(f"/api/software/packages/{pkg_id}", headers=admin_h)
        _cleanup_user(admin_id, admin_name)
