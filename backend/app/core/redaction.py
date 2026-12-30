"""Centralized secret redaction utilities for logs, outputs, and AI prompts."""

import re

_PEM_PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
    re.DOTALL,
)

# Quoted key/value secrets (e.g. password="a b", api_key='foo bar')
_QUOTED_KV_RE = re.compile(
    r"(?P<key>password|passwd|pwd|secret|token|api[_-]?key|access[_-]?token|refresh[_-]?token|"
    r"client[_-]?secret|passphrase|private[_-]?key|ansible_password|ansible_ssh_pass|"
    r"ansible_winrm_password|authorization)\s*(?P<sep>[:=])\s*"
    r"(?P<quote>[\"'])(?:\\.|(?!\3).)*?(?P=quote)",
    re.IGNORECASE,
)

# Unquoted key/value secrets (e.g. password=hunter2, x-api-key: abc123)
_UNQUOTED_KV_RE = re.compile(
    r"(?P<key>password|passwd|pwd|secret|token|api[_-]?key|x-api-key|access[_-]?token|"
    r"refresh[_-]?token|client[_-]?secret|passphrase|private[_-]?key|ansible_password|"
    r"ansible_ssh_pass|ansible_winrm_password)\s*(?P<sep>[:=])\s*[^\s\"',;]+",
    re.IGNORECASE,
)

_AUTH_HEADER_RE = re.compile(
    r"\b(?P<scheme>Bearer|Basic)\s+[A-Za-z0-9\-._~+/=]+",
    re.IGNORECASE,
)

# URL userinfo credentials (e.g. https://user:pass@host/path)
_URL_USERINFO_RE = re.compile(r"(://[^:/\s@]+):([^/\s@]+)@")


def redact_secrets(text: str) -> str:
    """Redact passwords, API keys, tokens, auth headers, URL credentials, and PEM keys."""
    if not text:
        return text
    redacted = _PEM_PRIVATE_KEY_RE.sub("[REDACTED_PRIVATE_KEY]", text)
    redacted = _URL_USERINFO_RE.sub(r"\1:[REDACTED]@", redacted)
    redacted = _AUTH_HEADER_RE.sub("[REDACTED]", redacted)
    redacted = _QUOTED_KV_RE.sub("[REDACTED]", redacted)
    redacted = _UNQUOTED_KV_RE.sub("[REDACTED]", redacted)
    return redacted
