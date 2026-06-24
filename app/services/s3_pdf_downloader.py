from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import unquote, urlparse

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import settings
from app.core.logging import logger


class S3UrlError(ValueError):
    pass


class S3DownloadError(RuntimeError):
    pass


@dataclass(frozen=True)
class S3ObjectLocation:
    bucket: str
    key: str


class S3PdfDownloader:
    def download(self, s3_url: str, destination_path: str) -> S3ObjectLocation:
        location = self.parse_url(s3_url)

        try:
            self._client().download_file(location.bucket, location.key, destination_path)
        except (BotoCoreError, ClientError, OSError) as exc:
            raise S3DownloadError(f"S3 PDF download failed: {exc}") from exc

        if not location.key.lower().endswith(".pdf"):
            logger.warning(
                "Downloaded S3 object does not have a .pdf suffix: s3://%s/%s",
                location.bucket,
                location.key,
            )
        return location

    def parse_url(self, s3_url: str) -> S3ObjectLocation:
        parsed = urlparse(s3_url)

        if parsed.scheme == "s3":
            bucket = parsed.netloc
            key = unquote(parsed.path.lstrip("/"))
        elif parsed.scheme in {"http", "https"}:
            bucket, key = self._parse_http_url(parsed.netloc, parsed.path)
        elif not parsed.scheme:
            bucket = settings.aws_storage_pdf_bucket_name
            key = unquote(s3_url.lstrip("/"))
        else:
            raise S3UrlError(f"Unsupported S3 URL scheme: {parsed.scheme or 'missing'}")

        if not bucket or not key:
            raise S3UrlError("S3 URL must include both bucket and object key")
        return S3ObjectLocation(bucket=bucket, key=key)

    def _parse_http_url(self, netloc: str, path: str) -> tuple[str, str]:
        host_parts = netloc.split(".")
        path_parts = [unquote(part) for part in path.lstrip("/").split("/") if part]

        if ".s3." in netloc or netloc.endswith('.s3.amazonaws.com'):
            return host_parts[0], "/".join(path_parts)
        if host_parts[0] == "s3" and path_parts:
            return path_parts[0], "/".join(path_parts[1:])

        raise S3UrlError(f"Unsupported S3 URL format: https://{netloc}{path}")

    def _client(self):
        client_kwargs: dict[str, str] = {"region_name": settings.aws_region}
        # if settings.aws_s3_endpoint_url:
        #     client_kwargs["endpoint_url"] = settings.aws_s3_endpoint_url 
        if settings.aws_access_key_id:
            client_kwargs["aws_access_key_id"] = settings.aws_access_key_id
        if settings.aws_secret_access_key:
            client_kwargs["aws_secret_access_key"] = settings.aws_secret_access_key
        if settings.aws_session_token:
            client_kwargs["aws_session_token"] = settings.aws_session_token
        from botocore.config import Config
        return boto3.client("s3", config=Config(signature_version="s3v4"), **client_kwargs)
