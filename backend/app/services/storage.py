from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional
import mimetypes

import boto3
from botocore.config import Config as BotoConfig

from app.core.config import get_settings
from app.core.security import generate_signed_file_token


STORAGE_PREFIXES = (
    "originals",
    "corrected",
    "segmented",
    "masks",
    "models",
    "textures",
    "glb",
    "mindar-targets",
    "previews",
)


class StorageBackend(ABC):
    @abstractmethod
    def save_bytes(self, storage_key: str, content: bytes, content_type: str = "application/octet-stream") -> str:
        raise NotImplementedError

    @abstractmethod
    def read_bytes(self, storage_key: str) -> bytes:
        raise NotImplementedError

    @abstractmethod
    def exists(self, storage_key: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def delete(self, storage_key: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def get_temporary_url(self, storage_key: str, expires_in: Optional[int] = None) -> str:
        raise NotImplementedError


class LocalStorageBackend(StorageBackend):
    def __init__(self, base_dir: str) -> None:
        self.base_path = Path(base_dir).resolve()
        self.base_path.mkdir(parents=True, exist_ok=True)
        for prefix in STORAGE_PREFIXES:
            (self.base_path / prefix).mkdir(parents=True, exist_ok=True)

    def _resolve_safe_path(self, storage_key: str) -> Path:
        clean_key = storage_key.lstrip("/\\").replace("\\", "/")
        candidate = (self.base_path / clean_key).resolve()
        if not str(candidate).startswith(str(self.base_path)):
            raise ValueError("Caminho de arquivo inválido fora do diretório de storage.")
        return candidate

    def save_bytes(self, storage_key: str, content: bytes, content_type: str = "application/octet-stream") -> str:
        target = self._resolve_safe_path(storage_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return storage_key.replace("\\", "/")

    def read_bytes(self, storage_key: str) -> bytes:
        target = self._resolve_safe_path(storage_key)
        if not target.is_file():
            raise FileNotFoundError(f"Arquivo não encontrado: {storage_key}")
        return target.read_bytes()

    def exists(self, storage_key: str) -> bool:
        try:
            return self._resolve_safe_path(storage_key).is_file()
        except ValueError:
            return False

    def delete(self, storage_key: str) -> None:
        try:
            target = self._resolve_safe_path(storage_key)
            if target.is_file():
                target.unlink()
        except ValueError:
            return

    def get_temporary_url(self, storage_key: str, expires_in: Optional[int] = None) -> str:
        settings = get_settings()
        clean_key = storage_key.lstrip("/\\").replace("\\", "/")
        token = generate_signed_file_token(clean_key, expires_in_seconds=expires_in)
        base = settings.PUBLIC_API_BASE_URL.rstrip("/")
        path = f"{settings.API_V1_PREFIX}/files/{token}/{clean_key}"
        return f"{base}{path}" if base else path


class S3StorageBackend(StorageBackend):
    """Compatível com Cloudflare R2, AWS S3 e MinIO."""

    def __init__(self) -> None:
        settings = get_settings()
        self.bucket = settings.S3_BUCKET_NAME
        self.default_ttl = settings.SIGNED_URL_EXPIRE_SECONDS
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.S3_ENDPOINT_URL or None,
            aws_access_key_id=settings.S3_ACCESS_KEY_ID or None,
            aws_secret_access_key=settings.S3_SECRET_ACCESS_KEY or None,
            region_name=settings.S3_REGION or "auto",
            config=BotoConfig(signature_version="s3v4"),
        )

    def save_bytes(self, storage_key: str, content: bytes, content_type: str = "application/octet-stream") -> str:
        clean_key = storage_key.lstrip("/\\").replace("\\", "/")
        self.client.put_object(
            Bucket=self.bucket,
            Key=clean_key,
            Body=content,
            ContentType=content_type,
        )
        return clean_key

    def read_bytes(self, storage_key: str) -> bytes:
        clean_key = storage_key.lstrip("/\\").replace("\\", "/")
        resp = self.client.get_object(Bucket=self.bucket, Key=clean_key)
        return resp["Body"].read()

    def exists(self, storage_key: str) -> bool:
        clean_key = storage_key.lstrip("/\\").replace("\\", "/")
        try:
            self.client.head_object(Bucket=self.bucket, Key=clean_key)
            return True
        except Exception:
            return False

    def delete(self, storage_key: str) -> None:
        clean_key = storage_key.lstrip("/\\").replace("\\", "/")
        try:
            self.client.delete_object(Bucket=self.bucket, Key=clean_key)
        except Exception:
            return

    def get_temporary_url(self, storage_key: str, expires_in: Optional[int] = None) -> str:
        clean_key = storage_key.lstrip("/\\").replace("\\", "/")
        ttl = expires_in if expires_in is not None else self.default_ttl
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": clean_key},
            ExpiresIn=ttl,
        )


def guess_content_type(filename: str) -> str:
    lower = filename.lower()
    if lower.endswith(".glb"):
        return "model/gltf-binary"
    if lower.endswith(".gltf"):
        return "model/gltf+json"
    if lower.endswith(".mind"):
        return "application/octet-stream"
    guessed, _ = mimetypes.guess_type(filename)
    return guessed or "application/octet-stream"


_storage_instance: Optional[StorageBackend] = None


def get_storage() -> StorageBackend:
    global _storage_instance
    settings = get_settings()
    if _storage_instance is None:
        if settings.STORAGE_BACKEND == "s3":
            _storage_instance = S3StorageBackend()
        else:
            _storage_instance = LocalStorageBackend(settings.LOCAL_STORAGE_PATH)
    return _storage_instance


def reset_storage_cache() -> None:
    global _storage_instance
    _storage_instance = None
