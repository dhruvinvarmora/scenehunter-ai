"""Lightweight Google Drive REST API v3 client with resumable uploads & backoff."""

from __future__ import annotations

import json
import mimetypes
import time
from pathlib import Path
from typing import Any, Callable, Optional

import requests

DRIVE_FILES_URL = "https://www.googleapis.com/drive/v3/files"
DRIVE_UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3/files"
DRIVE_ABOUT_URL = "https://www.googleapis.com/drive/v3/about"


class DriveApiError(RuntimeError):
    """Raised when a Google Drive API call fails."""


class DriveClient:
    """Thin wrapper over Google Drive REST v3 using bearer access tokens."""

    def __init__(self, token_provider: Callable[[], str]) -> None:
        self._token_provider = token_provider

    def _headers(self, extra: Optional[dict[str, str]] = None) -> dict[str, str]:
        h = {"Authorization": f"Bearer {self._token_provider()}"}
        if extra:
            h.update(extra)
        return h

    def _request(
        self,
        method: str,
        url: str,
        *,
        retries: int = 3,
        **kwargs: Any,
    ) -> requests.Response:
        last_exc: Optional[Exception] = None
        for attempt in range(retries):
            try:
                headers = self._headers(kwargs.pop("headers", None))
                resp = requests.request(method, url, headers=headers, timeout=30, **kwargs)
                if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                    time.sleep(min(8.0, 1.0 * (2**attempt)))
                    continue
                return resp
            except requests.RequestException as exc:
                last_exc = exc
                if attempt < retries - 1:
                    time.sleep(min(8.0, 1.0 * (2**attempt)))
                    continue
                raise DriveApiError(f"Network error contacting Google Drive: {exc}") from exc
        raise DriveApiError(f"Google Drive request failed: {last_exc}")

    def verify_access(self) -> dict[str, Any]:
        resp = self._request(
            "GET",
            DRIVE_ABOUT_URL,
            params={"fields": "user(displayName,emailAddress),storageQuota(limit,usage)"},
        )
        if resp.status_code != 200:
            raise DriveApiError(f"Drive verification failed ({resp.status_code}): {resp.text[:200]}")
        return resp.json()

    def find_folder(self, name: str, parent_id: Optional[str] = None) -> Optional[str]:
        escaped = name.replace("'", "\\'")
        q_parts = [
            f"name = '{escaped}'",
            "mimeType = 'application/vnd.google-apps.folder'",
            "trashed = false",
        ]
        if parent_id:
            q_parts.append(f"'{parent_id}' in parents")
        else:
            q_parts.append("'root' in parents")
        resp = self._request(
            "GET",
            DRIVE_FILES_URL,
            params={
                "q": " and ".join(q_parts),
                "fields": "files(id,name)",
                "pageSize": 5,
            },
        )
        if resp.status_code != 200:
            raise DriveApiError(f"Folder search failed ({resp.status_code}): {resp.text[:200]}")
        files = resp.json().get("files") or []
        return files[0]["id"] if files else None

    def find_or_create_folder(self, name: str, parent_id: Optional[str] = None) -> str:
        existing = self.find_folder(name, parent_id)
        if existing:
            return existing
        meta: dict[str, Any] = {
            "name": name,
            "mimeType": "application/vnd.google-apps.folder",
        }
        if parent_id:
            meta["parents"] = [parent_id]
        resp = self._request("POST", DRIVE_FILES_URL, json=meta, params={"fields": "id,name"})
        if resp.status_code not in (200, 201):
            raise DriveApiError(f"Folder creation failed ({resp.status_code}): {resp.text[:200]}")
        return resp.json()["id"]

    def find_file(self, name: str, parent_id: str) -> Optional[dict[str, Any]]:
        escaped = name.replace("'", "\\'")
        q = f"name = '{escaped}' and '{parent_id}' in parents and trashed = false"
        resp = self._request(
            "GET",
            DRIVE_FILES_URL,
            params={"q": q, "fields": "files(id,name,size,md5Checksum)", "pageSize": 5},
        )
        if resp.status_code != 200:
            raise DriveApiError(f"File lookup failed ({resp.status_code}): {resp.text[:200]}")
        files = resp.json().get("files") or []
        return files[0] if files else None

    def read_json_file(self, file_id: str) -> dict[str, Any]:
        resp = self._request("GET", f"{DRIVE_FILES_URL}/{file_id}", params={"alt": "media"})
        if resp.status_code != 200:
            raise DriveApiError(f"Failed reading manifest ({resp.status_code})")
        return resp.json()

    def upsert_json_file(
        self,
        name: str,
        parent_id: str,
        payload: dict[str, Any],
        existing_file_id: Optional[str] = None,
    ) -> str:
        raw = json.dumps(payload, indent=2).encode("utf-8")
        if not existing_file_id:
            found = self.find_file(name, parent_id)
            if found:
                existing_file_id = found["id"]

        if existing_file_id:
            resp = self._request(
                "PATCH",
                f"{DRIVE_UPLOAD_URL}/{existing_file_id}",
                params={"uploadType": "media", "fields": "id"},
                headers={"Content-Type": "application/json"},
                data=raw,
            )
            if resp.status_code not in (200, 201):
                raise DriveApiError(f"Manifest update failed ({resp.status_code}): {resp.text[:200]}")
            return resp.json()["id"]

        boundary = "===SceneHunterBoundary==="
        meta_part = json.dumps({"name": name, "parents": [parent_id]}).encode("utf-8")
        body = (
            f"--{boundary}\r\n"
            f"Content-Type: application/json; charset=UTF-8\r\n\r\n"
        ).encode("utf-8") + meta_part + (
            f"\r\n--{boundary}\r\n"
            f"Content-Type: application/json; charset=UTF-8\r\n\r\n"
        ).encode("utf-8") + raw + f"\r\n--{boundary}--\r\n".encode("utf-8")

        resp = self._request(
            "POST",
            DRIVE_UPLOAD_URL,
            params={"uploadType": "multipart", "fields": "id"},
            headers={"Content-Type": f"multipart/related; boundary={boundary}"},
            data=body,
        )
        if resp.status_code not in (200, 201):
            raise DriveApiError(f"Manifest create failed ({resp.status_code}): {resp.text[:200]}")
        return resp.json()["id"]

    def upload_file_resumable(
        self,
        local_path: Path,
        parent_id: str,
        filename: Optional[str] = None,
        chunk_size: int = 4 * 1024 * 1024,
    ) -> dict[str, Any]:
        """Upload a clip or screenshot using resumable upload and verify size."""
        if not local_path.exists():
            raise FileNotFoundError(f"Local output missing: {local_path}")
        name = filename or local_path.name
        size_bytes = local_path.stat().st_size

        # Duplicate prevention: reuse verified file if same name & size already in folder
        existing = self.find_file(name, parent_id)
        if existing and int(existing.get("size") or 0) == size_bytes:
            return {
                "id": existing["id"],
                "name": existing["name"],
                "size": size_bytes,
                "deduplicated": True,
            }

        mime_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
        init_resp = self._request(
            "POST",
            DRIVE_UPLOAD_URL,
            params={"uploadType": "resumable", "fields": "id,name,size"},
            headers={
                "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Type": mime_type,
                "X-Upload-Content-Length": str(size_bytes),
            },
            json={"name": name, "parents": [parent_id]},
        )
        if init_resp.status_code not in (200, 201):
            raise DriveApiError(
                f"Failed starting resumable upload ({init_resp.status_code}): {init_resp.text[:200]}"
            )
        upload_uri = init_resp.headers.get("Location")
        if not upload_uri:
            raise DriveApiError("Missing resumable upload Location header from Google Drive.")

        with local_path.open("rb") as fh:
            offset = 0
            while offset < size_bytes or size_bytes == 0:
                chunk = fh.read(chunk_size)
                end = offset + len(chunk) - 1
                headers = {
                    "Content-Length": str(len(chunk)),
                    "Content-Range": f"bytes {offset}-{max(0, end)}/{size_bytes}",
                }
                put_resp = requests.put(upload_uri, headers=headers, data=chunk, timeout=60)
                if put_resp.status_code in (200, 201):
                    data = put_resp.json()
                    remote_size = int(data.get("size") or size_bytes)
                    if remote_size != size_bytes:
                        raise DriveApiError(
                            f"Upload verification mismatch for {name}: {remote_size} != {size_bytes}"
                        )
                    return {
                        "id": data["id"],
                        "name": data.get("name", name),
                        "size": remote_size,
                        "deduplicated": False,
                    }
                if put_resp.status_code == 308:
                    offset += len(chunk)
                    continue
                raise DriveApiError(
                    f"Chunk upload failed ({put_resp.status_code}): {put_resp.text[:200]}"
                )
        raise DriveApiError(f"Resumable upload ended unexpectedly for {name}")
