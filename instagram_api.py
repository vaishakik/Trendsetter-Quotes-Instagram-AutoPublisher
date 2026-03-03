import os
import time
import hashlib
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

import requests
from loguru import logger
from PIL import Image

from config import Config


class InstagramAPI:
    """
    Instagram Graph API wrapper for publishing single-image and carousel posts.

    Important:
    - Graph API requires public image URLs (it cannot upload local files directly).
    - You can provide URLs using:
      1) PUBLIC_IMAGE_BASE_URL (your own static hosting), or
      2) Cloudinary fallback (auto-upload local files).
    """

    def __init__(self) -> None:
        self.access_token = Config.INSTAGRAM_ACCESS_TOKEN
        self.ig_user_id = Config.INSTAGRAM_BUSINESS_ACCOUNT_ID
        self.api_version = Config.INSTAGRAM_GRAPH_API_VERSION
        self.base_url = f"https://graph.facebook.com/{self.api_version}"
        self.public_image_base_url = (Config.PUBLIC_IMAGE_BASE_URL or "").strip()
        self.cloudinary_cloud_name = (Config.CLOUDINARY_CLOUD_NAME or "").strip()
        self.cloudinary_upload_preset = (Config.CLOUDINARY_UPLOAD_PRESET or "").strip()
        self.cloudinary_api_key = (Config.CLOUDINARY_API_KEY or "").strip()
        self.cloudinary_api_secret = (Config.CLOUDINARY_API_SECRET or "").strip()
        self.cloudinary_folder = (Config.CLOUDINARY_FOLDER or "autopublisher").strip()
        self.request_timeout = 45
        self._uploaded_url_cache: Dict[str, str] = {}

        if not self.access_token or not self.ig_user_id:
            raise ValueError(
                "Missing Graph API configuration. Please set INSTAGRAM_ACCESS_TOKEN "
                "and INSTAGRAM_BUSINESS_ACCOUNT_ID in .env"
            )

        # Graph publishing expects a Facebook Page token (commonly starts with EAA...),
        # not an Instagram Basic Display token (commonly starts with IGA...).
        if self.access_token.startswith("IGA"):
            logger.warning(
                "INSTAGRAM_ACCESS_TOKEN looks like an Instagram Basic Display token (IGA...). "
                "For Graph publishing, use a Facebook Page access token from /me/accounts."
            )

        self.authenticated = self.validate_credentials()

    def _request(
        self,
        method: str,
        endpoint: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        data: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Make an authenticated Graph API request and return JSON."""
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        req_params = dict(params or {})
        req_params["access_token"] = self.access_token

        try:
            response = requests.request(
                method=method.upper(),
                url=url,
                params=req_params,
                data=data or {},
                timeout=self.request_timeout,
            )
            payload = response.json() if response.text else {}
        except Exception as e:
            error_message = str(e)
            if self.access_token:
                error_message = error_message.replace(self.access_token, "[REDACTED_TOKEN]")
            logger.error(f"Graph API request failed: {error_message}")
            return None

        if response.status_code >= 400 or "error" in payload:
            error_payload = payload.get("error", payload)
            logger.error(f"Graph API error at {endpoint}: {error_payload}")
            return None

        return payload

    def validate_credentials(self) -> bool:
        """
        Validate token and normalize IG business account id.
        This keeps validation lightweight and avoids brittle field checks.
        """
        me = self._request("GET", "me", params={"fields": "id"})
        if not me:
            logger.error("Failed to validate Graph API token")
            return False

        current_id = str(self.ig_user_id)
        if current_id.startswith("178"):
            logger.info(f"Graph API token validated. Using IG Business ID: {current_id}")
            return True

        resolved_ig_id = self._resolve_ig_id_from_page(current_id)
        if not resolved_ig_id:
            resolved_ig_id = self._resolve_ig_id_from_token_context()

        if resolved_ig_id:
            self.ig_user_id = resolved_ig_id
            logger.info(f"Graph API token validated. Auto-resolved IG Business ID: {self.ig_user_id}")
            return True

        logger.warning(
            "Token is valid, but IG Business ID could not be auto-resolved. "
            "Set INSTAGRAM_BUSINESS_ACCOUNT_ID to your IG user id (usually starts with 178...)."
        )
        return True

    def _resolve_ig_id_from_page(self, page_id: str) -> Optional[str]:
        """Resolve a linked instagram_business_account id from a Facebook Page id."""
        page = self._request(
            "GET",
            str(page_id),
            params={"fields": "id,name,instagram_business_account{id},connected_instagram_account{id}"},
        )

        if not page:
            return None

        ig_data = page.get("instagram_business_account") or page.get("connected_instagram_account") or {}
        ig_id = (ig_data or {}).get("id")
        if not ig_id:
            return None

        logger.warning(
            "INSTAGRAM_BUSINESS_ACCOUNT_ID appears to be a Page ID. "
            f"Auto-resolved linked IG Business ID: {ig_id}. "
            "Update .env to this IG ID to avoid future confusion."
        )
        return str(ig_id)

    def _resolve_ig_id_from_token_context(self) -> Optional[str]:
        """
        Discover IG business id directly from token context.
        Works with page tokens and user tokens that can read pages.
        """
        accounts = self._request(
            "GET",
            "me/accounts",
            params={"fields": "id,name,instagram_business_account{id},connected_instagram_account{id}", "limit": 100},
        )
        if accounts and isinstance(accounts.get("data"), list):
            for page in accounts["data"]:
                ig_data = page.get("instagram_business_account") or page.get("connected_instagram_account") or {}
                ig_id = (ig_data or {}).get("id")
                if ig_id:
                    logger.warning(
                        f"Auto-discovered IG Business ID {ig_id} from page {page.get('id')}. "
                        "Update .env with this value."
                    )
                    return str(ig_id)

        return None

    def get_account_info(self) -> Optional[Dict]:
        """Get IG business account profile info."""
        info = self._request("GET", self.ig_user_id, params={"fields": "id,media_count"})
        if info:
            return info
        return self._request("GET", self.ig_user_id, params={"fields": "id"})

    def get_recent_posts(self, limit: int = 10) -> List[Dict]:
        """Get recent published media for the account."""
        result = self._request(
            "GET",
            f"{self.ig_user_id}/media",
            params={
                "fields": "id,caption,media_type,media_url,permalink,timestamp",
                "limit": limit,
            },
        )
        if not result:
            return []
        return result.get("data", [])

    def build_caption(self, content: Dict[str, Any]) -> str:
        """
        Public helper that returns the caption text the API will publish.
        """
        return self._build_caption(content)

    def _build_caption(self, content: Dict[str, Any]) -> str:
        """Build Instagram caption text from generated content."""
        caption_parts: List[str] = []

        title = content.get("title") or content.get("caption_hook")
        caption = content.get("caption") or content.get("content")
        verse_reference = content.get("verse_reference") or content.get("shloka_ref")
        practical_advice = content.get("practical_advice")
        hashtags = content.get("hashtags") or Config.HASHTAGS_BASE[:10]

        if title:
            caption_parts.append(str(title).strip())
        if caption:
            caption_parts.append(str(caption).strip())
        if verse_reference:
            caption_parts.append(f"Reference: {verse_reference}")
        if practical_advice:
            caption_parts.append(str(practical_advice).strip())

        if isinstance(hashtags, list) and hashtags:
            normalized_hashtags = [
                tag if str(tag).startswith("#") else f"#{str(tag).strip()}"
                for tag in hashtags
                if str(tag).strip()
            ]
            caption_parts.append(" ".join(normalized_hashtags))

        return "\n\n".join(part for part in caption_parts if part).strip()

    def _convert_to_jpg(self, path: str) -> str:
        """
        Graph API image publishing is most reliable with JPEG files.
        Convert local non-JPEG images to output/upload_ready/*.jpg.
        """
        suffix = Path(path).suffix.lower()
        if suffix in {".jpg", ".jpeg"}:
            return path

        output_root = Path(Config.OUTPUT_DIR).resolve()
        upload_ready_dir = output_root / "upload_ready"
        upload_ready_dir.mkdir(parents=True, exist_ok=True)

        converted = upload_ready_dir / f"{Path(path).stem}.jpg"
        with Image.open(path) as image:
            image.convert("RGB").save(converted, format="JPEG", quality=95)
        return str(converted)

    def _to_public_image_url(self, image_path: str) -> Optional[str]:
        """Resolve an input path/URL to a public URL usable by Graph API."""
        candidate = image_path.strip()
        if candidate.startswith("http://") or candidate.startswith("https://"):
            return candidate

        if not os.path.exists(candidate):
            logger.error(f"Image file not found: {candidate}")
            return None

        local_path = self._convert_to_jpg(candidate)
        if local_path in self._uploaded_url_cache:
            return self._uploaded_url_cache[local_path]

        if not self.public_image_base_url:
            cloudinary_url = self._upload_to_cloudinary(local_path)
            if cloudinary_url:
                self._uploaded_url_cache[local_path] = cloudinary_url
                return cloudinary_url

            logger.error(
                "Graph API requires public image URLs. Set PUBLIC_IMAGE_BASE_URL "
                "or configure Cloudinary in .env."
            )
            return None

        base = self.public_image_base_url.rstrip("/") + "/"
        local_file = Path(local_path).resolve()
        output_root = Path(Config.OUTPUT_DIR).resolve()

        try:
            relative_path = local_file.relative_to(output_root).as_posix()
        except Exception:
            relative_path = local_file.name

        final_url = urljoin(base, relative_path)
        self._uploaded_url_cache[local_path] = final_url
        return final_url

    def _upload_to_cloudinary(self, local_path: str) -> Optional[str]:
        """Upload a local image to Cloudinary and return a public URL."""
        if not self.cloudinary_cloud_name:
            return None

        upload_url = f"https://api.cloudinary.com/v1_1/{self.cloudinary_cloud_name}/image/upload"
        logger.info(f"Uploading image to Cloudinary for Graph API: {Path(local_path).name}")

        files = None
        try:
            with open(local_path, "rb") as image_file:
                files = {"file": image_file}
                data: Dict[str, Any] = {}

                # Prefer unsigned upload preset when available.
                if self.cloudinary_upload_preset:
                    data["upload_preset"] = self.cloudinary_upload_preset
                    if self.cloudinary_folder:
                        data["folder"] = self.cloudinary_folder
                elif self.cloudinary_api_key and self.cloudinary_api_secret:
                    timestamp = int(time.time())
                    sign_params = {"timestamp": str(timestamp)}
                    if self.cloudinary_folder:
                        sign_params["folder"] = self.cloudinary_folder

                    to_sign = "&".join(f"{k}={v}" for k, v in sorted(sign_params.items()))
                    signature = hashlib.sha1(f"{to_sign}{self.cloudinary_api_secret}".encode("utf-8")).hexdigest()

                    data.update(sign_params)
                    data["api_key"] = self.cloudinary_api_key
                    data["signature"] = signature
                else:
                    return None

                response = requests.post(
                    upload_url,
                    data=data,
                    files=files,
                    timeout=self.request_timeout,
                )
            payload = response.json() if response.text else {}
        except Exception as e:
            logger.error(f"Cloudinary upload request failed: {e}")
            return None

        if response.status_code >= 400 or payload.get("error"):
            logger.error(f"Cloudinary upload failed: {payload.get('error', payload)}")
            return None

        url = payload.get("secure_url") or payload.get("url")
        if not url:
            logger.error("Cloudinary upload response missing URL")
            return None

        return str(url)

    def _wait_for_container_ready(self, creation_id: str, max_attempts: int = 20) -> bool:
        """
        Poll media container status until it is ready to publish.
        """
        for _ in range(max_attempts):
            result = self._request(
                "GET",
                creation_id,
                params={"fields": "status_code,status"},
            )
            if not result:
                return False

            status_code = (result.get("status_code") or "").upper()
            status = (result.get("status") or "").upper()
            final_status = status_code or status

            if final_status in {"FINISHED", "PUBLISHED"}:
                return True
            if final_status in {"ERROR", "EXPIRED"}:
                logger.error(f"Container {creation_id} failed with status: {final_status}")
                return False

            time.sleep(3)

        logger.error(f"Container {creation_id} did not become ready in time")
        return False

    def _create_image_container(
        self,
        image_url: str,
        *,
        caption: Optional[str] = None,
        is_carousel_item: bool = False,
    ) -> Optional[str]:
        data: Dict[str, Any] = {"image_url": image_url}
        if caption:
            data["caption"] = caption
        if is_carousel_item:
            data["is_carousel_item"] = "true"

        result = self._request("POST", f"{self.ig_user_id}/media", data=data)
        if not result or "id" not in result:
            logger.error("Failed to create image media container")
            return None
        return result["id"]

    def _create_carousel_container(self, children: List[str], caption: str) -> Optional[str]:
        data = {
            "media_type": "CAROUSEL",
            "children": ",".join(children),
            "caption": caption,
        }
        result = self._request("POST", f"{self.ig_user_id}/media", data=data)
        if not result or "id" not in result:
            logger.error("Failed to create carousel container")
            return None
        return result["id"]

    def _publish_media(self, creation_id: str) -> Optional[str]:
        result = self._request(
            "POST",
            f"{self.ig_user_id}/media_publish",
            data={"creation_id": creation_id},
        )
        if not result or "id" not in result:
            logger.error("Failed to publish media container")
            return None
        return result["id"]

    def _post_single_image_two_step(self, image_url: str, caption: str) -> bool:
        """
        Two-step Graph API flow (as in the transcript):
        1) POST /{ig-user-id}/media
        2) POST /{ig-user-id}/media_publish
        """
        creation_id = self._create_image_container(image_url, caption=caption)
        if not creation_id:
            return False

        media_id = self._publish_media(creation_id)
        if not media_id:
            return False

        logger.info(f"Successfully published media id: {media_id}")
        return True

    def post_content(self, content: Dict, image_paths: List[str]) -> bool:
        """
        Publish content to Instagram via Graph API.
        """
        if not self.authenticated:
            self.authenticated = self.validate_credentials()
            if not self.authenticated:
                logger.error("Cannot post: Graph API authentication failed")
                return False

        if not image_paths:
            logger.error("No image paths provided for posting")
            return False

        caption = self._build_caption(content if isinstance(content, dict) else {"content": str(content)})
        public_urls: List[str] = []
        try:
            for image_path in image_paths:
                public_url = self._to_public_image_url(image_path)
                if not public_url:
                    return False
                public_urls.append(public_url)

            logger.info(
                f"Publishing {'carousel' if len(public_urls) > 1 else 'single image'} via Graph API "
                f"with {len(public_urls)} image(s)"
            )

            if len(public_urls) == 1:
                return self._post_single_image_two_step(public_urls[0], caption)

            children: List[str] = []
            for url in public_urls:
                child_id = self._create_image_container(url, is_carousel_item=True)
                if not child_id:
                    return False
                if not self._wait_for_container_ready(child_id):
                    return False
                children.append(child_id)

            carousel_creation_id = self._create_carousel_container(children, caption)
            if not carousel_creation_id:
                return False
            if not self._wait_for_container_ready(carousel_creation_id):
                return False

            media_id = self._publish_media(carousel_creation_id)
            if not media_id:
                return False

            logger.info(f"Successfully published carousel media id: {media_id}")
            return True
        except Exception as e:
            logger.error(f"Unexpected error publishing to Instagram Graph API: {e}")
            return False

    def close(self) -> None:
        """No-op for Graph API client compatibility."""
        return None


if __name__ == "__main__":
    try:
        api = InstagramAPI()
        if api.validate_credentials():
            print("✅ Instagram Graph API credentials are valid")
            account_info = api.get_account_info()
            if account_info:
                print(f"Account info: {account_info}")
            recent_posts = api.get_recent_posts(5)
            print(f"Recent posts count: {len(recent_posts)}")
        else:
            print("❌ Invalid Instagram Graph API credentials")
    except Exception as e:
        print(f"❌ Error testing Instagram API: {e}")
