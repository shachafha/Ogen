from __future__ import annotations

import mimetypes
from dataclasses import dataclass
from pathlib import Path

import httpx


class SupabaseStorageError(RuntimeError):
    pass


@dataclass(frozen=True)
class StoredObject:
    path: str
    public_url: str | None
    content_type: str


class SupabaseStorageClient:
    """Small Supabase Storage REST client for service-role backend usage."""

    def __init__(
        self,
        *,
        url: str,
        service_role_key: str,
        bucket: str,
        public_base_url: str | None = None,
        timeout_seconds: float = 30.0,
    ):
        self.url = url.rstrip("/")
        self.service_role_key = service_role_key
        self.bucket = bucket.strip("/")
        self.public_base_url = public_base_url.rstrip("/") if public_base_url else None
        self.timeout_seconds = timeout_seconds

    def upload_bytes(
        self,
        *,
        object_path: str,
        content: bytes,
        content_type: str | None = None,
    ) -> StoredObject:
        object_path = self._safe_object_path(object_path)
        content_type = content_type or self._guess_content_type(object_path)
        endpoint = f"{self.url}/storage/v1/object/{self.bucket}/{object_path}"
        response = httpx.put(
            endpoint,
            content=content,
            headers={
                **self._headers(),
                "content-type": content_type,
                "x-upsert": "true",
            },
            timeout=self.timeout_seconds,
        )
        self._raise_for_storage_error(response)
        return StoredObject(
            path=object_path,
            public_url=self.public_url(object_path),
            content_type=content_type,
        )

    def download_bytes(self, object_path: str) -> bytes:
        object_path = self._safe_object_path(object_path)
        endpoint = f"{self.url}/storage/v1/object/{self.bucket}/{object_path}"
        response = httpx.get(endpoint, headers=self._headers(), timeout=self.timeout_seconds)
        self._raise_for_storage_error(response)
        return response.content

    def download_to_path(self, *, object_path: str, destination: Path) -> Path:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(self.download_bytes(object_path))
        return destination

    def public_url(self, object_path: str) -> str | None:
        object_path = self._safe_object_path(object_path)
        if self.public_base_url:
            return f"{self.public_base_url}/{self.bucket}/{object_path}"
        return f"{self.url}/storage/v1/object/public/{self.bucket}/{object_path}"

    def remove_prefix(self, prefix: str) -> None:
        prefix = self._safe_object_path(prefix).rstrip("/")
        endpoint = f"{self.url}/storage/v1/object/list/{self.bucket}"
        response = httpx.post(
            endpoint,
            json={"prefix": prefix, "limit": 1000, "offset": 0},
            headers=self._headers(),
            timeout=self.timeout_seconds,
        )
        self._raise_for_storage_error(response)
        paths = [
            f"{prefix}/{item['name']}"
            for item in response.json()
            if isinstance(item, dict) and item.get("name")
        ]
        if not paths:
            return
        self.remove_objects(paths)

    def remove_objects(self, object_paths: list[str]) -> None:
        paths = [self._safe_object_path(path) for path in object_paths]
        if not paths:
            return
        delete_endpoint = f"{self.url}/storage/v1/object/{self.bucket}"
        delete_response = httpx.request(
            "DELETE",
            delete_endpoint,
            json={"prefixes": paths},
            headers=self._headers(),
            timeout=self.timeout_seconds,
        )
        self._raise_for_storage_error(delete_response)

    def _headers(self) -> dict[str, str]:
        return {
            "authorization": f"Bearer {self.service_role_key}",
            "apikey": self.service_role_key,
        }

    def _raise_for_storage_error(self, response: httpx.Response) -> None:
        if response.status_code < 400:
            return
        raise SupabaseStorageError(
            f"Supabase Storage request failed ({response.status_code}): {response.text}"
        )

    def _safe_object_path(self, object_path: str) -> str:
        normalized = "/".join(part for part in object_path.split("/") if part and part != ".")
        if not normalized or normalized.startswith("../") or "/../" in normalized:
            raise SupabaseStorageError(f"Unsafe storage object path: {object_path}")
        return normalized

    def _guess_content_type(self, object_path: str) -> str:
        return mimetypes.guess_type(object_path)[0] or "application/octet-stream"
