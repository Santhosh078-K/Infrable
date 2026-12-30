import base64
import hashlib
import hmac
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.core.config import get_settings

BACKUP_DIR = Path(__file__).resolve().parents[2] / "data" / "backups"
BACKUP_DIR.mkdir(parents=True, exist_ok=True)
try:
    os.chmod(BACKUP_DIR, 0o700)
except OSError:
    pass


class CredentialEncryptionError(RuntimeError):
    """Raised when credential encryption/decryption configuration is missing or invalid."""


def _fernet_from_secret_key(secret_key: str) -> Fernet:
    key_bytes = hashlib.sha256(secret_key.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(key_bytes))


def _get_multi_fernet() -> MultiFernet:
    """Build a MultiFernet preferring dedicated CREDENTIAL_ENCRYPTION_KEY.

    Falls back to SECRET_KEY-derived key for decrypting legacy secrets created
    before CREDENTIAL_ENCRYPTION_KEY was introduced. New encryptions always use
    the primary (first) key.
    """
    settings = get_settings()
    fernets: list[Fernet] = []

    dedicated = settings.CREDENTIAL_ENCRYPTION_KEY.strip()
    if dedicated:
        try:
            fernets.append(Fernet(dedicated.encode("utf-8")))
        except Exception as exc:
            raise CredentialEncryptionError(
                "CREDENTIAL_ENCRYPTION_KEY is invalid; expected a URL-safe base64 32-byte Fernet key."
            ) from exc

    secret_key = settings.SECRET_KEY.strip()
    if secret_key:
        fernets.append(_fernet_from_secret_key(secret_key))

    if not fernets:
        raise CredentialEncryptionError(
            "No credential encryption key configured (set CREDENTIAL_ENCRYPTION_KEY)."
        )

    return MultiFernet(fernets)


def encrypt_secret(plaintext: str) -> str:
    return _get_multi_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    if not ciphertext:
        raise CredentialEncryptionError("Encrypted credential payload is empty.")
    try:
        return _get_multi_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise CredentialEncryptionError(
            "Failed to decrypt stored credential with configured encryption key."
        ) from exc


def rotate_secret_ciphertext(ciphertext: str) -> str:
    """Re-encrypt an existing ciphertext using the primary encryption key."""
    return _get_multi_fernet().rotate(ciphertext.encode("utf-8")).decode("utf-8")


def create_sqlite_backup() -> tuple[str, str, int, str]:
    """Create a consistent SQLite backup using sqlite3.Connection.backup()."""
    settings = get_settings()
    raw_path = settings.DATABASE_URL.replace("sqlite:///", "", 1).split("?", 1)[0]
    if not raw_path or raw_path == ":memory:":
        raise ValueError("Cannot back up an in-memory SQLite database.")
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    filename = f"nexusops_backup_{ts}_{uuid.uuid4().hex[:6]}.db"
    dest = (BACKUP_DIR / filename).resolve()
    dest.relative_to(BACKUP_DIR.resolve())

    src_conn = sqlite3.connect(raw_path)
    dst_conn = sqlite3.connect(str(dest))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    try:
        os.chmod(dest, 0o600)
    except OSError:
        pass

    sha256 = hashlib.sha256()
    with open(dest, "rb") as f:
        while chunk := f.read(1024 * 1024):
            sha256.update(chunk)

    return filename, str(dest), dest.stat().st_size, sha256.hexdigest()


def verify_backup_checksum(file_path: str, expected_sha256: str) -> bool:
    try:
        p = Path(file_path).resolve()
        p.relative_to(BACKUP_DIR.resolve())
    except (ValueError, OSError):
        return False
    if not p.is_file():
        return False
    sha256 = hashlib.sha256()
    with open(p, "rb") as f:
        while chunk := f.read(1024 * 1024):
            sha256.update(chunk)
    return hmac.compare_digest(sha256.hexdigest(), (expected_sha256 or "").lower())
