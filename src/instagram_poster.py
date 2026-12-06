"""100% Free Instagram Reels auto-publisher via Cloudinary (temp URL) + Meta Graph API."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path
from typing import Any

import requests

from .config import Settings


def _cloudinary_signature(params: dict[str, Any], api_secret: str) -> str:
    sorted_items = sorted((k, v) for k, v in params.items() if v is not None and v != "")
    to_sign = "&".join(f"{k}={v}" for k, v in sorted_items) + api_secret
    return hashlib.sha1(to_sign.encode("utf-8")).hexdigest()


def upload_to_cloudinary(video_path: Path, settings: Settings) -> tuple[str, str]:
    """Upload MP4 temporarily to Cloudinary free tier and return (secure_url, public_id)."""
    if not (
        settings.cloudinary_cloud_name
        and settings.cloudinary_api_key
        and settings.cloudinary_api_secret
    ):
        raise ValueError(
            "Cloudinary credentials missing in .env "
            "(CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, CLOUDINARY_API_SECRET)."
        )

    timestamp = int(time.time())
    public_id = f"tech_reels_tmp/{video_path.stem}_{timestamp}"
    sign_params = {"public_id": public_id, "timestamp": timestamp}
    signature = _cloudinary_signature(sign_params, settings.cloudinary_api_secret)

    upload_url = (
        f"https://api.cloudinary.com/v1_1/{settings.cloudinary_cloud_name}/video/upload"
    )
    with video_path.open("rb") as fh:
        resp = requests.post(
            upload_url,
            data={
                "api_key": settings.cloudinary_api_key,
                "timestamp": timestamp,
                "public_id": public_id,
                "signature": signature,
            },
            files={"file": (video_path.name, fh, "video/mp4")},
            timeout=120,
        )
    resp.raise_for_status()
    data = resp.json()
    return data["secure_url"], data["public_id"]


def delete_from_cloudinary(public_id: str, settings: Settings) -> None:
    """Remove temporary video from Cloudinary after Instagram finishes downloading it."""
    timestamp = int(time.time())
    sign_params = {"public_id": public_id, "timestamp": timestamp}
    signature = _cloudinary_signature(sign_params, settings.cloudinary_api_secret)
    destroy_url = (
        f"https://api.cloudinary.com/v1_1/{settings.cloudinary_cloud_name}/video/destroy"
    )
    requests.post(
        destroy_url,
        data={
            "api_key": settings.cloudinary_api_key,
            "timestamp": timestamp,
            "public_id": public_id,
            "signature": signature,
        },
        timeout=30,
    )


def publish_reel_to_instagram(
    video_path: Path,
    caption: str,
    settings: Settings,
    share_to_feed: bool = True,
) -> str:
    """Upload MP4 temporarily and publish as an Instagram Reel via official Graph API."""
    if not (settings.ig_user_id and settings.ig_access_token):
        raise ValueError(
            "Instagram credentials missing in .env (IG_USER_ID, IG_ACCESS_TOKEN)."
        )

    base_graph = f"{settings.ig_graph_base_url}/{settings.ig_graph_version}"
    secure_url, public_id = upload_to_cloudinary(video_path, settings)

    try:
        # 1. Create REELS media container
        create_resp = requests.post(
            f"{base_graph}/{settings.ig_user_id}/media",
            data={
                "media_type": "REELS",
                "video_url": secure_url,
                "caption": caption,
                "share_to_feed": "true" if share_to_feed else "false",
                "access_token": settings.ig_access_token,
            },
            timeout=60,
        )
        create_resp.raise_for_status()
        creation_id = create_resp.json()["id"]

        # 2. Poll container status until FINISHED
        for _ in range(36):  # up to ~3 minutes
            status_resp = requests.get(
                f"{base_graph}/{creation_id}",
                params={
                    "fields": "status_code,status",
                    "access_token": settings.ig_access_token,
                },
                timeout=30,
            )
            status_resp.raise_for_status()
            status_data = status_resp.json()
            code = status_data.get("status_code")
            if code == "FINISHED":
                break
            if code in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"Instagram processing failed: {status_data}")
            time.sleep(5)
        else:
            raise TimeoutError("Timed out waiting for Instagram Reel container to process.")

        # 3. Publish container
        pub_resp = requests.post(
            f"{base_graph}/{settings.ig_user_id}/media_publish",
            data={
                "creation_id": creation_id,
                "access_token": settings.ig_access_token,
            },
            timeout=60,
        )
        pub_resp.raise_for_status()
        media_id = pub_resp.json()["id"]
        return media_id
    finally:
        try:
            delete_from_cloudinary(public_id, settings)
        except Exception:
            pass


def fetch_media_permalink(media_id: str, settings: Settings) -> str:
    """Fetch public Instagram Reel URL for a published media_id."""
    try:
        base_graph = f"{settings.ig_graph_base_url}/{settings.ig_graph_version}"
        resp = requests.get(
            f"{base_graph}/{media_id}",
            params={"fields": "permalink", "access_token": settings.ig_access_token},
            timeout=15,
        )
        if resp.ok:
            return str(resp.json().get("permalink", ""))
    except Exception:
        pass
    return ""
