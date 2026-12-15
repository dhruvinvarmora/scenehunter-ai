"""Google Drive OAuth 2.0 PKCE & secure credential storage for SceneHunter AI."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
import secrets
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import requests

from src.config import settings

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"

# Narrowest Drive scope supporting app-created folders, manifests, uploads, and verification
DRIVE_SCOPES = [
    "https://www.googleapis.com/auth/drive.file",
    "openid",
    "email",
    "profile",
]

CREDENTIAL_TARGET = "SceneHunterAI/GoogleDriveOAuth"


@dataclass
class OAuthAppConfig:
    client_id: str
    client_secret: str
    redirect_uri: str

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret)


def get_oauth_app_config(
    redirect_uri: str = "http://127.0.0.1:8000/api/drive/oauth/callback",
) -> OAuthAppConfig:
    """Read developer-configured OAuth Desktop app credentials from environment."""
    client_id = (
        os.getenv("SCENEHUNTER_GOOGLE_CLIENT_ID")
        or os.getenv("GOOGLE_OAUTH_CLIENT_ID")
        or ""
    ).strip()
    client_secret = (
        os.getenv("SCENEHUNTER_GOOGLE_CLIENT_SECRET")
        or os.getenv("GOOGLE_OAUTH_CLIENT_SECRET")
        or ""
    ).strip()
    return OAuthAppConfig(
        client_id=client_id,
        client_secret=client_secret,
        redirect_uri=redirect_uri,
    )


def _fallback_token_path() -> Path:
    p = settings.data_dir / ".drive_oauth_dpapi.bin"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _dpapi_protect(raw: bytes) -> bytes:
    """Encrypt bytes using Windows DPAPI (CryptProtectData) when available."""
    if platform.system() != "Windows":
        return raw
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    in_blob = DATA_BLOB(len(raw), ctypes.create_string_buffer(raw, len(raw)))
    out_blob = DATA_BLOB()
    if not crypt32.CryptProtectData(
        ctypes.byref(in_blob), "SceneHunterAI", None, None, None, 0, ctypes.byref(out_blob)
    ):
        return raw
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(enc: bytes) -> bytes:
    if platform.system() != "Windows":
        return enc
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    in_blob = DATA_BLOB(len(enc), ctypes.create_string_buffer(enc, len(enc)))
    out_blob = DATA_BLOB()
    if not crypt32.CryptUnprotectData(
        ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)
    ):
        return enc
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


class CredentialStore:
    """Secure token persistence backed by Windows Credential Manager (+ DPAPI fallback)."""

    def save_tokens(self, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        if platform.system() == "Windows" and len(raw) <= 2400:
            if self._win_cred_write(CREDENTIAL_TARGET, raw):
                # Remove fallback file if Windows CredMan succeeded
                fb = _fallback_token_path()
                if fb.exists():
                    fb.unlink(missing_ok=True)
                return
        # DPAPI-encrypted local fallback (never plain text on Windows)
        _fallback_token_path().write_bytes(_dpapi_protect(raw))

    def load_tokens(self) -> Optional[dict[str, Any]]:
        if platform.system() == "Windows":
            raw = self._win_cred_read(CREDENTIAL_TARGET)
            if raw:
                try:
                    return json.loads(raw.decode("utf-8"))
                except Exception:
                    pass
        fb = _fallback_token_path()
        if fb.exists():
            try:
                raw = _dpapi_unprotect(fb.read_bytes())
                return json.loads(raw.decode("utf-8"))
            except Exception:
                return None
        return None

    def clear_tokens(self) -> None:
        if platform.system() == "Windows":
            self._win_cred_delete(CREDENTIAL_TARGET)
        fb = _fallback_token_path()
        if fb.exists():
            fb.unlink(missing_ok=True)

    @staticmethod
    def _win_cred_write(target: str, secret: bytes) -> bool:
        try:
            import ctypes
            from ctypes import wintypes

            class CREDENTIALW(ctypes.Structure):
                _fields_ = [
                    ("Flags", wintypes.DWORD),
                    ("Type", wintypes.DWORD),
                    ("TargetName", wintypes.LPWSTR),
                    ("Comment", wintypes.LPWSTR),
                    ("LastWritten", wintypes.FILETIME),
                    ("CredentialBlobSize", wintypes.DWORD),
                    ("CredentialBlob", ctypes.POINTER(ctypes.c_byte)),
                    ("Persist", wintypes.DWORD),
                    ("AttributeCount", wintypes.DWORD),
                    ("Attributes", ctypes.c_void_p),
                    ("TargetAlias", wintypes.LPWSTR),
                    ("UserName", wintypes.LPWSTR),
                ]

            advapi32 = ctypes.windll.advapi32
            buf = (ctypes.c_byte * len(secret)).from_buffer_copy(secret)
            cred = CREDENTIALW()
            cred.Type = 1  # CRED_TYPE_GENERIC
            cred.TargetName = target
            cred.CredentialBlobSize = len(secret)
            cred.CredentialBlob = ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte))
            cred.Persist = 2  # CRED_PERSIST_LOCAL_MACHINE
            cred.UserName = "SceneHunterAI"
            return bool(advapi32.CredWriteW(ctypes.byref(cred), 0))
        except Exception:
            return False

    @staticmethod
    def _win_cred_read(target: str) -> Optional[bytes]:
        try:
            import ctypes
            from ctypes import wintypes

            class CREDENTIALW(ctypes.Structure):
                _fields_ = [
                    ("Flags", wintypes.DWORD),
                    ("Type", wintypes.DWORD),
                    ("TargetName", wintypes.LPWSTR),
                    ("Comment", wintypes.LPWSTR),
                    ("LastWritten", wintypes.FILETIME),
                    ("CredentialBlobSize", wintypes.DWORD),
                    ("CredentialBlob", ctypes.POINTER(ctypes.c_byte)),
                    ("Persist", wintypes.DWORD),
                    ("AttributeCount", wintypes.DWORD),
                    ("Attributes", ctypes.c_void_p),
                    ("TargetAlias", wintypes.LPWSTR),
                    ("UserName", wintypes.LPWSTR),
                ]

            advapi32 = ctypes.windll.advapi32
            pcred = ctypes.POINTER(CREDENTIALW)()
            if not advapi32.CredReadW(target, 1, 0, ctypes.byref(pcred)):
                return None
            try:
                cred = pcred.contents
                return ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize)
            finally:
                advapi32.CredFree(pcred)
        except Exception:
            return None

    @staticmethod
    def _win_cred_delete(target: str) -> None:
        try:
            import ctypes

            ctypes.windll.advapi32.CredDeleteW(target, 1, 0)
        except Exception:
            pass


# Ephemeral in-memory PKCE state store keyed by OAuth state nonce
_PENDING_PKCE: dict[str, dict[str, Any]] = {}


def create_pkce_auth_url(
    config: OAuthAppConfig,
    return_to: str = "/drive",
) -> tuple[str, str]:
    """Generate Google OAuth 2.0 PKCE authorization URL and state."""
    if not config.configured:
        raise RuntimeError(
            "Google OAuth is not configured for this build. "
            "Set SCENEHUNTER_GOOGLE_CLIENT_ID and SCENEHUNTER_GOOGLE_CLIENT_SECRET."
        )
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    state = secrets.token_urlsafe(24)
    _PENDING_PKCE[state] = {
        "verifier": verifier,
        "return_to": return_to,
        "created_at": time.time(),
    }
    params = {
        "client_id": config.client_id,
        "redirect_uri": config.redirect_uri,
        "response_type": "code",
        "scope": " ".join(DRIVE_SCOPES),
        "access_type": "offline",
        "prompt": "select_account consent",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urllib.parse.urlencode(params)}", state


def exchange_oauth_code(
    config: OAuthAppConfig,
    code: str,
    state: str,
    store: Optional[CredentialStore] = None,
) -> tuple[dict[str, Any], str]:
    """Exchange authorization code for tokens, fetch user email, and persist securely."""
    pending = _PENDING_PKCE.pop(state, None)
    if not pending:
        raise ValueError("Invalid or expired OAuth state. Please try signing in again.")

    resp = requests.post(
        GOOGLE_TOKEN_URL,
        data={
            "client_id": config.client_id,
            "client_secret": config.client_secret,
            "code": code,
            "code_verifier": pending["verifier"],
            "grant_type": "authorization_code",
            "redirect_uri": config.redirect_uri,
        },
        timeout=20,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Google token exchange failed ({resp.status_code}): {resp.text[:250]}")

    tok = resp.json()
    access_token = tok.get("access_token", "")
    expires_in = int(tok.get("expires_in") or 3600)

    email = ""
    name = ""
    if access_token:
        uinfo = requests.get(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=15,
        )
        if uinfo.status_code == 200:
            udata = uinfo.json()
            email = udata.get("email", "")
            name = udata.get("name", "")

    saved = {
        "access_token": access_token,
        "refresh_token": tok.get("refresh_token", ""),
        "expires_at": time.time() + expires_in,
        "scope": tok.get("scope", " ".join(DRIVE_SCOPES)),
        "email": email,
        "name": name,
    }
    (store or CredentialStore()).save_tokens(saved)
    return saved, pending.get("return_to", "/drive")


def refresh_access_token(
    config: OAuthAppConfig,
    tokens: dict[str, Any],
    store: Optional[CredentialStore] = None,
) -> dict[str, Any]:
    """Refresh expired Google OAuth access token using stored refresh_token."""
    refresh_token = tokens.get("refresh_token", "")
    if not refresh_token:
        raise PermissionError("Google Drive authorization expired and no refresh token is available.")
    if not config.configured:
        raise RuntimeError("Google OAuth client credentials are not configured.")

    resp = requests.post(
        GOOGLE_TOKEN_URL,
        data={
            "client_id": config.client_id,
            "client_secret": config.client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
        timeout=20,
    )
    if resp.status_code != 200:
        raise PermissionError(
            f"Google Drive authorization was revoked or expired ({resp.status_code}). Please reconnect."
        )
    data = resp.json()
    updated = {
        **tokens,
        "access_token": data["access_token"],
        "expires_at": time.time() + int(data.get("expires_in") or 3600),
        "scope": data.get("scope", tokens.get("scope", "")),
    }
    (store or CredentialStore()).save_tokens(updated)
    return updated


def get_valid_tokens(
    config: Optional[OAuthAppConfig] = None,
    store: Optional[CredentialStore] = None,
) -> Optional[dict[str, Any]]:
    """Return valid credentials, automatically refreshing if expired."""
    st = store or CredentialStore()
    tokens = st.load_tokens()
    if not tokens:
        return None
    if time.time() < float(tokens.get("expires_at") or 0) - 60:
        return tokens
    cfg = config or get_oauth_app_config()
    return refresh_access_token(cfg, tokens, st)


def disconnect_google_drive(store: Optional[CredentialStore] = None) -> None:
    """Revoke token best-effort and clear local credentials without touching Drive files."""
    st = store or CredentialStore()
    tokens = st.load_tokens()
    if tokens and tokens.get("access_token"):
        try:
            requests.post(
                GOOGLE_REVOKE_URL,
                params={"token": tokens["access_token"]},
                timeout=8,
            )
        except Exception:
            pass
    st.clear_tokens()
