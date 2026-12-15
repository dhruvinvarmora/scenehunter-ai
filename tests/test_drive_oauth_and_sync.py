"""Tests for one-click Google Drive OAuth PKCE, Windows Credential store, sync, and recovery."""

from __future__ import annotations

import time
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
import numpy as np

from src.drive.credentials import (
    CredentialStore,
    OAuthAppConfig,
    create_pkce_auth_url,
    exchange_oauth_code,
    get_valid_tokens,
)
from src.drive.sync_manager import DriveSyncManager
from src.storage.pg_database import PGDatabase
from src.web.app import app


def test_pkce_oauth_flow_and_token_refresh(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("src.drive.credentials._fallback_token_path", lambda: tmp_path / "tok.bin")
    store = CredentialStore()
    # Force fallback file in tmp_path so real Windows CredMan is untouched
    monkeypatch.setattr(store, "_win_cred_write", lambda *_a: False)
    monkeypatch.setattr(store, "_win_cred_read", lambda *_a: None)
    monkeypatch.setattr(store, "_win_cred_delete", lambda *_a: None)

    cfg = OAuthAppConfig(
        client_id="dev-client-id",
        client_secret="dev-client-secret",
        redirect_uri="http://127.0.0.1:8000/api/drive/oauth/callback",
    )
    auth_url, state = create_pkce_auth_url(cfg, return_to="/drive")
    assert "accounts.google.com" in auth_url
    assert "drive.file" in auth_url
    assert "code_challenge=" in auth_url

    token_resp = MagicMock(status_code=200)
    token_resp.json.return_value = {
        "access_token": "acc_1",
        "refresh_token": "ref_1",
        "expires_in": 3600,
        "scope": "https://www.googleapis.com/auth/drive.file email",
    }
    userinfo_resp = MagicMock(status_code=200)
    userinfo_resp.json.return_value = {"email": "creator@example.com", "name": "Creator"}

    with patch("src.drive.credentials.requests.post", return_value=token_resp), patch(
        "src.drive.credentials.requests.get", return_value=userinfo_resp
    ):
        saved, ret = exchange_oauth_code(cfg, "auth_code_123", state, store=store)

    assert ret == "/drive"
    assert saved["email"] == "creator@example.com"
    assert saved["refresh_token"] == "ref_1"

    # Simulate expired access token and verify automatic refresh
    expired = {**saved, "expires_at": time.time() - 10}
    store.save_tokens(expired)

    refresh_resp = MagicMock(status_code=200)
    refresh_resp.json.return_value = {"access_token": "acc_refreshed", "expires_in": 3600}
    with patch("src.drive.credentials.requests.post", return_value=refresh_resp):
        refreshed = get_valid_tokens(cfg, store=store)

    assert refreshed is not None
    assert refreshed["access_token"] == "acc_refreshed"


def test_startup_sync_reconciliation_and_upload_retry(tmp_path: Path, monkeypatch) -> None:
    db = PGDatabase(f"sqlite:///{tmp_path / 'test.db'}")
    char_img = tmp_path / "ref.jpg"
    char_img.write_bytes(b"img")
    db.upsert_character("Jethalal", "jethalal", str(char_img), np.zeros(4, dtype=np.float32))

    store = CredentialStore()
    monkeypatch.setattr(store, "load_tokens", lambda: {"access_token": "tok", "expires_at": time.time() + 3600, "email": "u@example.com"})
    monkeypatch.setattr(store, "save_tokens", lambda *_a: None)

    mgr = DriveSyncManager(store=store)
    mgr._folder_cache_path = tmp_path / "folder_cache.json"

    fake_client = MagicMock()
    fake_client.verify_access.return_value = {"user": {"emailAddress": "u@example.com"}}
    fake_client.find_or_create_folder.side_effect = lambda name, _p=None: f"id_{name}"
    fake_client.find_file.return_value = {"id": "prog_1"}
    fake_client.read_json_file.return_value = {
        "completed_episodes": list(range(1, 26)),
        "created_at": "2026-12-01T00:00:00Z",
    }
    fake_client.upsert_json_file.return_value = "file_1"

    monkeypatch.setattr(mgr, "_make_client", lambda: fake_client)

    summary = mgr.run_startup_sync(db, project_name="TMKOC")
    assert summary["connected"] is True
    assert summary["connection_verified"] is True
    assert summary["startup_state"] == "ready"
    assert summary["reconciliation"]["last_completed_episode"] == 25
    assert summary["reconciliation"]["next_pending_episode"] == 26

    # Enqueue clip + screenshot, fail once, then retry successfully
    clip_file = tmp_path / "clip_001.mp4"
    shot_file = tmp_path / "frame_001.jpg"
    clip_file.write_bytes(b"mp4bytes")
    shot_file.write_bytes(b"jpgbytes")

    added = mgr.enqueue_episode_outputs(
        db,
        "TMKOC",
        "jethalal",
        26,
        [{"clip_path": str(clip_file), "frame_path": str(shot_file)}],
    )
    assert added == 2

    fake_client.upload_file_resumable.side_effect = RuntimeError("Temporary network drop")
    r1 = mgr.process_pending_uploads(db)
    assert r1["failed"] == 2

    fake_client.upload_file_resumable.side_effect = None
    fake_client.upload_file_resumable.return_value = {"id": "drv_1", "name": "ok", "size": 8}
    r2 = mgr.retry_failed_uploads(db)
    assert r2["uploaded"] == 2
    assert r2["failed"] == 0


def test_drive_routes_when_not_configured(monkeypatch) -> None:
    monkeypatch.delenv("SCENEHUNTER_GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("SCENEHUNTER_GOOGLE_CLIENT_SECRET", raising=False)
    client = TestClient(app)

    r_status = client.get("/api/drive/status")
    assert r_status.status_code == 200
    data = r_status.json()
    assert data["oauth_configured"] is False
    assert "uploads" in data

    r_start = client.get("/api/drive/oauth/start")
    assert r_start.status_code == 503

    r_cfg = client.patch("/api/drive/config", json={"destination_folder": "TMKOC_Extracted"})
    assert r_cfg.status_code == 200
    assert r_cfg.json()["destination_folder"] == "TMKOC_Extracted"

    r_pause = client.post("/api/drive/uploads/pause")
    assert r_pause.status_code == 200
    assert r_pause.json()["uploads_paused"] is True

    r_resume = client.post("/api/drive/uploads/resume")
    assert r_resume.status_code == 200
    assert r_resume.json()["uploads_paused"] is False


def test_strict_upload_boundaries(tmp_path: Path) -> None:
    db = PGDatabase(f"sqlite:///{tmp_path / 'test.db'}")
    mgr = DriveSyncManager()
    bad_db = tmp_path / "library.db"
    bad_db.write_bytes(b"sqlite")
    empty_mp4 = tmp_path / "empty.mp4"
    empty_mp4.write_bytes(b"")

    added = mgr.enqueue_episode_outputs(
        db,
        "TMKOC",
        "jethalal",
        1,
        [{"clip_path": str(empty_mp4), "frame_path": str(bad_db)}],
    )
    assert added == 0
