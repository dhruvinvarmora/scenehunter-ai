"""Meta Graph API publisher for approved Facebook Page & Instagram Reels."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import requests

from src.config import settings
from src.storage.database import Database

GRAPH_API_BASE = "https://graph.facebook.com/v21.0"
RUPLOAD_BASE = "https://rupload.facebook.com"


class MetaPublisher:
    """Publishes approved compilations/Reels to Facebook Fan Pages and Instagram."""

    def __init__(
        self,
        db: Database,
        page_id: str | None = None,
        ig_user_id: str | None = None,
        access_token: str | None = None,
        session: requests.Session | None = None,
    ) -> None:
        self.db = db
        self.page_id = page_id if page_id is not None else settings.meta_page_id
        self.ig_user_id = (
            ig_user_id if ig_user_id is not None else settings.meta_ig_user_id
        )
        self.access_token = (
            access_token
            if access_token is not None
            else settings.meta_page_access_token
        )
        self.http = session or requests.Session()

    def _require_approved(self, compilation_id: int) -> dict[str, Any]:
        comp = self.db.get_compilation(compilation_id)
        if not comp:
            raise ValueError(f"Compilation {compilation_id} not found.")
        if comp["status"] not in ("approved", "published"):
            raise PermissionError(
                f"Compilation {compilation_id} is '{comp['status']}'. "
                "It must be approved before publishing."
            )
        if not Path(comp["output_path"]).exists():
            raise FileNotFoundError(
                f"Compiled video not found at {comp['output_path']}"
            )
        return comp

    def publish(
        self,
        compilation_id: int,
        platform: str,
        caption: str = "",
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Publish an approved compilation to 'facebook' or 'instagram'."""
        platform = platform.lower().strip()
        if platform not in ("facebook", "instagram"):
            raise ValueError("Platform must be 'facebook' or 'instagram'.")

        comp = self._require_approved(compilation_id)

        if dry_run or not self.access_token:
            reason = "dry_run requested" if dry_run else "missing META_PAGE_ACCESS_TOKEN"
            fake_id = f"dryrun_{platform}_{compilation_id}"
            self.db.log_publish(
                compilation_id=compilation_id,
                platform=platform,
                status="dry_run",
                post_id=fake_id,
                caption=caption,
                error_message=f"Simulated publish ({reason})",
            )
            return {
                "status": "dry_run",
                "platform": platform,
                "post_id": fake_id,
                "reason": reason,
            }

        try:
            if platform == "facebook":
                post_id = self._publish_facebook_reel(comp["output_path"], caption)
            else:
                post_id = self._publish_instagram_reel(comp["output_path"], caption)

            self.db.mark_compilation_published(compilation_id)
            self.db.log_publish(
                compilation_id=compilation_id,
                platform=platform,
                status="published",
                post_id=post_id,
                caption=caption,
            )
            return {"status": "published", "platform": platform, "post_id": post_id}
        except Exception as exc:
            self.db.log_publish(
                compilation_id=compilation_id,
                platform=platform,
                status="failed",
                caption=caption,
                error_message=str(exc),
            )
            raise

    def _publish_facebook_reel(self, video_path: str, caption: str) -> str:
        if not self.page_id:
            raise ValueError("META_PAGE_ID is required for Facebook publishing.")

        file_path = Path(video_path)
        file_size = file_path.stat().st_size

        # 1. Start upload session
        start_resp = self.http.post(
            f"{GRAPH_API_BASE}/{self.page_id}/video_reels",
            data={
                "upload_phase": "start",
                "access_token": self.access_token,
            },
            timeout=30,
        )
        start_resp.raise_for_status()
        start_data = start_resp.json()
        video_id = start_data["video_id"]
        upload_url = start_data.get(
            "upload_url", f"{RUPLOAD_BASE}/video-upload/v21.0/{video_id}"
        )

        # 2. Upload binary video bytes
        with open(file_path, "rb") as fh:
            up_resp = self.http.post(
                upload_url,
                headers={
                    "Authorization": f"OAuth {self.access_token}",
                    "offset": "0",
                    "file_size": str(file_size),
                },
                data=fh,
                timeout=300,
            )
        up_resp.raise_for_status()

        # 3. Finish & publish
        fin_resp = self.http.post(
            f"{GRAPH_API_BASE}/{self.page_id}/video_reels",
            data={
                "upload_phase": "finish",
                "video_id": video_id,
                "video_state": "PUBLISHED",
                "description": caption,
                "access_token": self.access_token,
            },
            timeout=30,
        )
        fin_resp.raise_for_status()
        return str(video_id)

    def _publish_instagram_reel(self, video_path: str, caption: str) -> str:
        if not self.ig_user_id:
            raise ValueError("META_IG_USER_ID is required for Instagram publishing.")

        file_path = Path(video_path)
        file_size = file_path.stat().st_size

        # 1. Create resumable IG Reels media container
        init_resp = self.http.post(
            f"{GRAPH_API_BASE}/{self.ig_user_id}/media",
            data={
                "media_type": "REELS",
                "upload_type": "resumable",
                "caption": caption,
                "access_token": self.access_token,
            },
            timeout=30,
        )
        init_resp.raise_for_status()
        init_data = init_resp.json()
        container_id = init_data["id"]
        upload_uri = init_data.get(
            "uri", f"{RUPLOAD_BASE}/ig-api-upload/v21.0/{container_id}"
        )

        # 2. Upload video bytes
        with open(file_path, "rb") as fh:
            up_resp = self.http.post(
                upload_uri,
                headers={
                    "Authorization": f"OAuth {self.access_token}",
                    "offset": "0",
                    "file_size": str(file_size),
                },
                data=fh,
                timeout=300,
            )
        up_resp.raise_for_status()

        # 3. Publish container
        pub_resp = self.http.post(
            f"{GRAPH_API_BASE}/{self.ig_user_id}/media_publish",
            data={
                "creation_id": container_id,
                "access_token": self.access_token,
            },
            timeout=30,
        )
        pub_resp.raise_for_status()
        return str(pub_resp.json().get("id", container_id))
