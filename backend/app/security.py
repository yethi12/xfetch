from __future__ import annotations

import ipaddress
import re
from typing import Optional
from urllib.parse import urlsplit

ALLOWED_DOWNLOAD_HOST = "video.twimg.com"
DEFAULT_FILENAME = "xfetch-video.mp4"
_MAX_FILENAME_STEM_LENGTH = 100
_INVALID_FILENAME_CHARS_RE = re.compile(r"[^A-Za-z0-9_-]+")
_MULTI_DASH_RE = re.compile(r"-{2,}")


class InvalidDownloadURLError(ValueError):
    """Raised when a download URL fails SSRF validation."""


def _is_ip_literal(hostname: str) -> bool:
    try:
        ipaddress.ip_address(hostname)
        return True
    except ValueError:
        return False


def validate_download_url(raw_url: str) -> str:
    """Strictly validate a video download URL to prevent SSRF attacks.

    Only HTTPS URLs targeting video.twimg.com (no credentials, no custom port,
    no IP addresses) are permitted.
    """
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise InvalidDownloadURLError("A video URL is required.")

    url = raw_url.strip()
    if any(ch in url for ch in ("\r", "\n", "\x00")):
        raise InvalidDownloadURLError("Invalid characters in download URL.")

    try:
        parsed = urlsplit(url)
    except ValueError as exc:
        raise InvalidDownloadURLError(
            "That doesn't look like a valid download URL."
        ) from exc

    if parsed.scheme.lower() != "https":
        raise InvalidDownloadURLError(
            "Only HTTPS video.twimg.com URLs are allowed for downloads."
        )

    if parsed.username or parsed.password or parsed.port is not None:
        raise InvalidDownloadURLError(
            "Download URLs cannot include credentials or custom ports."
        )

    hostname = (parsed.hostname or "").lower().rstrip(".")
    if not hostname or _is_ip_literal(hostname):
        raise InvalidDownloadURLError(
            "IP addresses and invalid hosts are not allowed for downloads."
        )

    if hostname != ALLOWED_DOWNLOAD_HOST or not hostname.endswith(".twimg.com"):
        raise InvalidDownloadURLError(
            "Only direct video URLs hosted on video.twimg.com are allowed."
        )

    if not parsed.path or not parsed.path.startswith("/"):
        raise InvalidDownloadURLError("The download URL is missing a valid video path.")

    return url


def sanitize_filename(raw_filename: Optional[str]) -> str:
    """Sanitize a download filename to [A-Za-z0-9_-] ending in .mp4."""
    if not raw_filename or not isinstance(raw_filename, str):
        return DEFAULT_FILENAME

    # Remove control characters and strip any directory path (POSIX or Windows).
    cleaned = re.sub(r"[\x00-\x1f\x7f]", "", raw_filename).strip()
    if not cleaned:
        return DEFAULT_FILENAME

    basename = re.split(r"[\\/]+", cleaned)[-1].strip()
    if not basename or basename in {".", ".."}:
        return DEFAULT_FILENAME

    # Strip trailing .mp4 (case-insensitive) so we always normalize to one lowercase extension.
    if basename.lower().endswith(".mp4"):
        stem = basename[:-4]
    else:
        stem = basename

    # Convert whitespace to hyphens, then drop any disallowed characters.
    stem = re.sub(r"\s+", "-", stem)
    stem = _INVALID_FILENAME_CHARS_RE.sub("", stem)
    stem = _MULTI_DASH_RE.sub("-", stem).strip("-_")

    if not stem:
        return DEFAULT_FILENAME

    stem = stem[:_MAX_FILENAME_STEM_LENGTH].rstrip("-_")
    if not stem:
        return DEFAULT_FILENAME

    return f"{stem}.mp4"
