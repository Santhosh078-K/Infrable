import ipaddress
import json
import os
import re
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import ansible_runner

from app.core.config import get_settings
from app.models.models import InventoryHost

HOSTNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,253}$")
USERNAME_RE = re.compile(r"^[A-Za-z0-9._@-]{1,128}$")
ALLOWED_CONNECTION_TYPES = {"ssh", "winrm"}
APPROVED_HOST_VARS = {
    "ansible_winrm_transport",
    "ansible_winrm_scheme",
    "ansible_winrm_server_cert_validation",
    "ansible_python_interpreter",
    "ansible_shell_type",
}


def validate_host_for_execution(host: InventoryHost) -> None:
    """Strictly validate host fields to prevent Ansible inventory injection."""
    if not host.hostname or not HOSTNAME_RE.match(host.hostname):
        raise ValueError("Invalid hostname format.")

    if not host.ip_address or any(c in host.ip_address for c in ("\n", "\r", " ", "\t", "[", "]")):
        raise ValueError("Invalid IP address or host target.")
    try:
        ipaddress.ip_address(host.ip_address)
    except ValueError:
        if not HOSTNAME_RE.match(host.ip_address):
            raise ValueError("Invalid IP address or DNS hostname.")

    if host.connection_type not in ALLOWED_CONNECTION_TYPES:
        raise ValueError(f"Unsupported connection type: {host.connection_type}")

    if host.ansible_port is not None:
        if not isinstance(host.ansible_port, int) or not (1 <= host.ansible_port <= 65535):
            raise ValueError("Invalid ansible_port: must be an integer between 1 and 65535.")

    if host.ansible_user is not None:
        if not USERNAME_RE.match(host.ansible_user):
            raise ValueError("Invalid ansible_user format.")


def _classify_error(connection_type: str, raw_msg: str) -> Tuple[str, str]:
    lower = raw_msg.lower()
    if any(
        k in lower
        for k in [
            "host key verification failed",
            "remote host identification has changed",
            "is not in the known_hosts",
            "are you sure you want to continue connecting",
        ]
    ):
        return (
            "host_key_error",
            "SSH host key verification failed: unknown or changed host key. Add/verify the host key in known_hosts.",
        )
    if any(k in lower for k in ["permission denied", "authentication failed", "401", "unauthorized", "credentials"]):
        return "auth_error", f"Authentication failed ({connection_type.upper()}): check Ansible user/key/credentials."
    if any(k in lower for k in ["timed out", "timeout", "operation timed out"]):
        return "timeout", f"Connection timed out ({connection_type.upper()}): host did not respond in time."
    if connection_type == "winrm" and any(k in lower for k in ["winrm", "ssl", "http", "5985", "5986"]):
        return "winrm_error", f"WinRM connection error: {raw_msg.strip()[:300]}"
    if any(k in lower for k in ["unreachable", "connection refused", "no route to host", "could not resolve"]):
        return "unreachable", f"Host unreachable ({connection_type.upper()}): {raw_msg.strip()[:300]}"
    return "unknown", raw_msg.strip()[:300] or "Connectivity check failed."


def _build_structured_inventory(host: InventoryHost) -> Dict[str, Any]:
    """Build a structured JSON inventory dict (never raw string interpolation)."""
    validate_host_for_execution(host)

    host_vars: Dict[str, Any] = {
        "ansible_host": host.ip_address,
        "ansible_connection": host.connection_type,
    }
    if host.ansible_user:
        host_vars["ansible_user"] = host.ansible_user
    if host.ansible_port is not None:
        host_vars["ansible_port"] = host.ansible_port

    if host.host_vars:
        try:
            extra = json.loads(host.host_vars)
        except json.JSONDecodeError as exc:
            raise ValueError("Malformed host_vars JSON.") from exc
        if not isinstance(extra, dict):
            raise ValueError("host_vars must be a JSON object.")
        for k, v in extra.items():
            if k in APPROVED_HOST_VARS:
                if not isinstance(v, (str, int, bool)) or (
                    isinstance(v, str) and any(c in v for c in ("\n", "\r", "\x00"))
                ):
                    raise ValueError(f"Invalid value for host variable '{k}'.")
                host_vars[k] = v

    return {
        "target": {
            "hosts": {
                host.hostname: host_vars
            }
        }
    }


def _extract_facts(facts_raw: Dict[str, Any], connection_type: str) -> Tuple[Optional[str], Optional[str], Dict[str, Any]]:
    if not facts_raw:
        return None, None, {}
    os_name = facts_raw.get("ansible_os_family") or facts_raw.get("ansible_system")
    dist = facts_raw.get("ansible_distribution")
    dist_ver = facts_raw.get("ansible_distribution_version")
    os_version = " ".join(p for p in [dist, dist_ver] if p) or facts_raw.get("ansible_os_name")

    curated: Dict[str, Any] = {}
    keys = [
        "ansible_fqdn",
        "ansible_hostname",
        "ansible_system",
        "ansible_os_family",
        "ansible_distribution",
        "ansible_distribution_version",
        "ansible_kernel",
        "ansible_architecture",
        "ansible_memtotal_mb",
        "ansible_processor_vcpus",
        "ansible_default_ipv4",
        "ansible_interfaces",
        "ansible_os_name",
    ]
    for k in keys:
        if k in facts_raw and facts_raw[k] is not None:
            curated[k] = facts_raw[k]

    if not os_name and connection_type == "winrm":
        os_name = "Windows"
    return os_name, os_version, curated


def test_host_connectivity(host: InventoryHost) -> Dict[str, Any]:
    """Run Ansible ping (or win_ping) and gather facts on success with SSH host key checking."""
    settings = get_settings()
    module = "win_ping" if host.connection_type == "winrm" else "ping"
    inventory_data = _build_structured_inventory(host)

    known_hosts = Path(settings.ANSIBLE_KNOWN_HOSTS_FILE).expanduser().resolve()
    known_hosts.parent.mkdir(parents=True, exist_ok=True)
    if not known_hosts.exists():
        known_hosts.touch(mode=0o600)

    host_key_checking = "True" if settings.ANSIBLE_HOST_KEY_CHECKING else "False"
    ssh_args = f"-o UserKnownHostsFile={known_hosts}"
    if settings.ANSIBLE_HOST_KEY_CHECKING:
        ssh_args += " -o StrictHostKeyChecking=yes"

    envvars = {
        "ANSIBLE_HOST_KEY_CHECKING": host_key_checking,
        "ANSIBLE_SSH_ARGS": ssh_args,
        "ANSIBLE_TIMEOUT": "10",
    }

    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="nexusops_conn_") as tmpdir:
        os.chmod(tmpdir, 0o700)
        inv_path = Path(tmpdir) / "hosts.json"
        inv_path.write_text(json.dumps(inventory_data), encoding="utf-8")
        os.chmod(inv_path, 0o600)

        runner = ansible_runner.run(
            private_data_dir=tmpdir,
            inventory=str(inv_path),
            host_pattern=host.hostname,
            module=module,
            quiet=True,
            timeout=15,
            envvars=envvars,
        )

        latency_ms = int((time.monotonic() - start) * 1000)
        now = datetime.now(timezone.utc)

        if runner.rc == 0:
            facts_runner = ansible_runner.run(
                private_data_dir=tmpdir,
                inventory=str(inv_path),
                host_pattern=host.hostname,
                module="setup",
                quiet=True,
                timeout=20,
                envvars=envvars,
            )
            facts_raw: Dict[str, Any] = {}
            for ev in facts_runner.events:
                if ev.get("event") == "runner_on_ok":
                    res = ev.get("event_data", {}).get("res", {})
                    if isinstance(res.get("ansible_facts"), dict):
                        facts_raw = res["ansible_facts"]
                        break

            os_name, os_ver, curated_facts = _extract_facts(facts_raw, host.connection_type)
            return {
                "status": "online",
                "error_type": None,
                "message": f"Ansible ({host.connection_type.upper()}) check succeeded in {latency_ms} ms.",
                "latency_ms": latency_ms,
                "checked_at": now,
                "os_name": os_name,
                "os_version": os_ver,
                "facts": curated_facts if curated_facts else None,
            }

        err_msgs = []
        for ev in runner.events:
            if ev.get("event") in {"runner_on_unreachable", "runner_on_failed"}:
                res = ev.get("event_data", {}).get("res", {})
                msg = res.get("msg") or res.get("stderr") or res.get("module_stderr") or ""
                if msg:
                    err_msgs.append(str(msg))
        raw_err = " | ".join(err_msgs) or f"Ansible exited with code {runner.rc}"
        err_type, friendly_msg = _classify_error(host.connection_type, raw_err)

        return {
            "status": "offline",
            "error_type": err_type,
            "message": friendly_msg,
            "latency_ms": latency_ms,
            "checked_at": now,
            "os_name": None,
            "os_version": None,
            "facts": None,
        }


# ---------------------------------------------------------------------------
# High-performance native ICMP ping, concurrency, and TTL cache
# ---------------------------------------------------------------------------

import platform
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List

_RTT_RE = re.compile(r"time[=<]\s*([\d.]+)\s*ms", re.IGNORECASE)
_CONNECTIVITY_CACHE: Dict[Tuple[int, str], Tuple[float, Dict[str, Any]]] = {}
_CACHE_SUCCESS_TTL_SEC = 12.0
_CACHE_FAILURE_TTL_SEC = 4.0


def ping_host_icmp(target: str, timeout_sec: float = 1.5) -> Dict[str, Any]:
    """Execute a single-packet native ICMP ping and parse actual packet RTT."""
    if not target or any(c in target for c in ("\n", "\r", " ", "\t", ";", "&", "|", "$", "`")):
        raise ValueError("Invalid ping target.")
    try:
        ipaddress.ip_address(target)
    except ValueError:
        if not HOSTNAME_RE.match(target):
            raise ValueError("Invalid IP address or DNS hostname.")

    is_windows = platform.system().lower() == "windows"
    if is_windows:
        cmd = ["ping", "-n", "1", "-w", str(max(200, int(timeout_sec * 1000))), target]
    else:
        cmd = ["ping", "-c", "1", "-W", str(max(1, int(round(timeout_sec)))), target]

    started = time.monotonic()
    now = datetime.now(timezone.utc)
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=max(timeout_sec + 1.0, 2.5),
            shell=False,
        )
        exec_ms = int((time.monotonic() - started) * 1000)
        output = f"{proc.stdout}\n{proc.stderr}".strip()
        lower = output.lower()

        if proc.returncode == 0:
            m = _RTT_RE.search(output)
            rtt_ms = int(round(float(m.group(1)))) if m else exec_ms
            return {
                "status": "online",
                "check_type": "icmp",
                "error_type": None,
                "message": f"ICMP ping succeeded (RTT {rtt_ms} ms, total {exec_ms} ms).",
                "latency_ms": rtt_ms,
                "execution_ms": exec_ms,
                "checked_at": now,
                "from_cache": False,
            }

        if any(k in lower for k in ["name or service not known", "temporary failure in name resolution", "could not find host", "unknown host"]):
            err_type = "dns_failure"
            msg = f"DNS resolution failed for '{target}'."
        elif "operation not permitted" in lower or "permission denied" in lower:
            err_type = "permission_error"
            msg = "ICMP ping permission denied on control node."
        elif "100% packet loss" in lower or "timed out" in lower or "0 received" in lower:
            err_type = "timeout"
            msg = f"ICMP ping timed out after {timeout_sec}s."
        else:
            err_type = "unreachable"
            msg = output[:250] or f"ICMP ping failed (exit {proc.returncode})."

        return {
            "status": "offline",
            "check_type": "icmp",
            "error_type": err_type,
            "message": msg,
            "latency_ms": None,
            "execution_ms": exec_ms,
            "checked_at": now,
            "from_cache": False,
        }
    except subprocess.TimeoutExpired:
        exec_ms = int((time.monotonic() - started) * 1000)
        return {
            "status": "offline",
            "check_type": "icmp",
            "error_type": "timeout",
            "message": f"ICMP ping timed out after {timeout_sec}s.",
            "latency_ms": None,
            "execution_ms": exec_ms,
            "checked_at": now,
            "from_cache": False,
        }


def get_cached_or_test_host(
    host: InventoryHost,
    check_type: str = "ansible",
    force_refresh: bool = False,
    timeout_sec: float = 1.5,
) -> Dict[str, Any]:
    """Run connectivity check with lightweight TTL caching."""
    cache_key = (host.id, check_type)
    now_mono = time.monotonic()
    if not force_refresh and cache_key in _CONNECTIVITY_CACHE:
        expires_at, cached = _CONNECTIVITY_CACHE[cache_key]
        if now_mono < expires_at:
            return {**cached, "from_cache": True}

    if check_type == "icmp":
        res = ping_host_icmp(host.ip_address, timeout_sec=timeout_sec)
    else:
        res = test_host_connectivity(host)
        res.setdefault("check_type", check_type)
        res.setdefault("from_cache", False)

    ttl = _CACHE_SUCCESS_TTL_SEC if res.get("status") == "online" else _CACHE_FAILURE_TTL_SEC
    _CONNECTIVITY_CACHE[cache_key] = (now_mono + ttl, res)
    return res


def test_hosts_concurrently(
    hosts: List[InventoryHost],
    check_type: str = "icmp",
    max_concurrency: int = 10,
    timeout_sec: float = 1.5,
    force_refresh: bool = False,
) -> Dict[int, Dict[str, Any]]:
    """Concurrently test multiple hosts with bounded worker pool."""
    if not hosts:
        return {}
    workers = max(1, min(max_concurrency, len(hosts)))
    results: Dict[int, Dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        future_map = {
            pool.submit(get_cached_or_test_host, h, check_type, force_refresh, timeout_sec): h.id
            for h in hosts
        }
        for fut in as_completed(future_map):
            hid = future_map[fut]
            try:
                results[hid] = fut.result()
            except Exception as exc:
                results[hid] = {
                    "status": "offline",
                    "check_type": check_type,
                    "error_type": "execution_error",
                    "message": str(exc)[:250],
                    "latency_ms": None,
                    "checked_at": datetime.now(timezone.utc),
                    "from_cache": False,
                }
    return results
