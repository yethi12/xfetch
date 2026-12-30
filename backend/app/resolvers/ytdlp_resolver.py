from __future__ import annotations

import asyncio
import json
import logging
import subprocess
import sys
from typing import Any, Dict, List, Optional, Tuple

from app.resolvers.base import (
    MediaNotFoundError,
    MediaResolver,
    NoVideoFoundError,
    PrivateMediaError,
    ResolvedMedia,
    ResolverUpstreamError,
    VideoVariant,
)

logger = logging.getLogger("xfetch.ytdlp")

_MANIFEST_PROTOCOLS = frozenset({"m3u8", "m3u8_native", "http_dash_segments", "dash"})
_DEFAULT_TIMEOUT_SECONDS = 30
_MAX_TITLE_LENGTH = 160


def _build_quality_label(width: Optional[int], height: Optional[int]) -> str:
    """Create a human-friendly label such as 'HD (1080p)' or 'Medium (720p)'."""
    if width and height:
        # Use the shorter side so portrait/vertical videos (e.g. 720x1280) report 720p.
        resolution = min(width, height)
    elif height:
        resolution = height
    elif width:
        resolution = width
    else:
        return "Standard MP4"

    if resolution >= 2160:
        tier = "4K"
    elif resolution >= 1440:
        tier = "QHD"
    elif resolution >= 1080:
        tier = "HD"
    elif resolution >= 720:
        tier = "Medium"
    elif resolution >= 480:
        tier = "Standard"
    elif resolution >= 360:
        tier = "Small"
    else:
        tier = "Low"

    return f"{tier} ({resolution}p)"


def _clean_title(info: Dict[str, Any], tweet_id: str) -> str:
    """Extract a clean caption snippet from yt-dlp metadata."""
    raw = info.get("description") or info.get("title") or ""
    cleaned = " ".join(str(raw).split())
    if not cleaned:
        return f"Post {tweet_id}"
    if len(cleaned) > _MAX_TITLE_LENGTH:
        return cleaned[: _MAX_TITLE_LENGTH - 3].rstrip() + "..."
    return cleaned


def _clean_author(info: Dict[str, Any]) -> str:
    """Format the post author name/handle cleanly."""
    uploader = str(info.get("uploader") or "").strip()
    uploader_id = str(info.get("uploader_id") or "").strip().lstrip("@")

    if uploader and uploader_id and uploader_id.lower() != uploader.lower():
        return f"{uploader} (@{uploader_id})"
    if uploader_id:
        return f"@{uploader_id}"
    if uploader:
        return uploader
    return "Unknown"


def _extract_thumbnail(info: Dict[str, Any]) -> Optional[str]:
    """Return the best available thumbnail URL."""
    thumb = info.get("thumbnail")
    if isinstance(thumb, str) and thumb.startswith(("http://", "https://")):
        return thumb

    thumbnails = info.get("thumbnails")
    if isinstance(thumbnails, list):
        for item in reversed(thumbnails):
            if isinstance(item, dict):
                url = item.get("url")
                if isinstance(url, str) and url.startswith(("http://", "https://")):
                    return url
    return None


def _estimate_filesize(fmt: Dict[str, Any], duration: Optional[float]) -> Optional[int]:
    """Return exact or approximate filesize in bytes when available."""
    for key in ("filesize", "filesize_approx"):
        value = fmt.get(key)
        if isinstance(value, (int, float)) and value > 0:
            return int(value)

    tbr = fmt.get("tbr")
    if (
        isinstance(tbr, (int, float))
        and tbr > 0
        and isinstance(duration, (int, float))
        and duration > 0
    ):
        # tbr is reported in kilobits per second.
        return int(tbr * duration * 1000 / 8)

    return None


def _to_int(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) and value > 0:
        return int(value)
    return None


def _extract_mp4_variants(
    formats: List[Dict[str, Any]], duration: Optional[float]
) -> Tuple[List[VideoVariant], bool]:
    """Filter direct MP4 video formats, deduplicate by resolution, and sort high-to-low.

    Returns (variants, is_gif) where is_gif is True when the media looks like an
    X/Twitter GIF (tweet_video URL or no audio track on any selected MP4 variant).
    """
    best_by_key: Dict[
        Tuple[Optional[int], Optional[int]],
        Tuple[Tuple[int, float, int], VideoVariant, str],
    ] = {}
    seen_urls: set[str] = set()

    for fmt in formats:
        if not isinstance(fmt, dict):
            continue

        url = fmt.get("url")
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
            continue

        ext = str(fmt.get("ext") or "").lower()
        protocol = str(fmt.get("protocol") or "").lower()
        vcodec = str(fmt.get("vcodec") or "").lower()
        acodec = str(fmt.get("acodec") or "").lower()

        if ext != "mp4":
            continue
        if protocol in _MANIFEST_PROTOCOLS:
            continue
        if vcodec == "none":
            continue
        if url in seen_urls:
            continue
        seen_urls.add(url)

        width = _to_int(fmt.get("width"))
        height = _to_int(fmt.get("height"))
        filesize_bytes = _estimate_filesize(fmt, duration)
        tbr = float(fmt["tbr"]) if isinstance(fmt.get("tbr"), (int, float)) else 0.0
        has_audio = 1 if (acodec and acodec != "none") else 0

        variant = VideoVariant(
            label=_build_quality_label(width, height),
            url=url,
            width=width,
            height=height,
            filesize_bytes=filesize_bytes,
        )

        # Rank duplicates of the same resolution: prefer audio, higher bitrate, larger file.
        rank = (has_audio, tbr, filesize_bytes or 0)
        key = (width, height)
        existing = best_by_key.get(key)
        if existing is None or rank > existing[0]:
            best_by_key[key] = (rank, variant, acodec)

    ranked_variants = list(best_by_key.values())
    ranked_variants.sort(
        key=lambda item: (
            item[1].height or 0,
            item[1].width or 0,
            item[0][1],  # tbr
            item[1].filesize_bytes or 0,
        ),
        reverse=True,
    )
    variants = [variant for _, variant, _ in ranked_variants]
    has_tweet_video_url = any("/tweet_video/" in v.url.lower() for v in variants)
    all_explicitly_silent = bool(ranked_variants) and all(
        acodec == "none" for _, _, acodec in ranked_variants
    )
    return variants, (has_tweet_video_url or all_explicitly_silent)


def _pick_media_entry(info: Dict[str, Any]) -> Dict[str, Any]:
    """Handle single-video payloads and multi-media playlist payloads."""
    if info.get("_type") != "playlist":
        return info

    entries = info.get("entries")
    if not isinstance(entries, list) or not entries:
        raise NoVideoFoundError("No downloadable video was found in this post.")

    for entry in entries:
        if isinstance(entry, dict) and entry.get("formats"):
            merged = dict(entry)
            for shared_key in ("uploader", "uploader_id", "description", "title", "id"):
                if not merged.get(shared_key) and info.get(shared_key):
                    merged[shared_key] = info[shared_key]
            return merged

    raise NoVideoFoundError("No downloadable video was found in this post.")


def _map_ytdlp_error(stderr: str) -> ResolverUpstreamError | MediaNotFoundError | PrivateMediaError | NoVideoFoundError:
    """Translate yt-dlp stderr into a friendly domain exception."""
    text = (stderr or "").lower()

    if any(
        token in text
        for token in (
            "getaddrinfo failed",
            "temporary failure in name resolution",
            "failed to resolve",
            "name or service not known",
        )
    ):
        return ResolverUpstreamError(
            "Couldn't reach X right now. Please check your internet connection and try again.",
            status_code=503,
        )

    if "domain not found" in text or "amp.twimg.com" in text:
        return MediaNotFoundError(
            "This older video is no longer available on X."
        )

    if any(
        token in text
        for token in (
            "no video could be found",
            "there is no video",
            "no video formats found",
            "no media",
            "video is unavailable",
            "unsupported url",
        )
    ):
        return NoVideoFoundError(
            "This post does not contain a downloadable video."
        )

    if any(
        token in text
        for token in (
            "protected",
            "private",
            "login required",
            "sign in",
            "nsfw",
            "age-restricted",
            "sensitive content",
            "authorization",
            "withheld",
            "http error 401",
            "http error 403",
        )
    ):
        return PrivateMediaError(
            "This post is private, protected, or restricted and cannot be accessed."
        )

    if any(
        token in text
        for token in (
            "status not found",
            "tweet not found",
            "no status found",
            "deleted",
            "does not exist",
            "could not find",
            "suspended",
            "http error 404",
        )
    ):
        return MediaNotFoundError(
            "This post could not be found. It may have been deleted or the account may be unavailable."
        )

    if any(token in text for token in ("http error 429", "rate limit", "too many requests")):
        return ResolverUpstreamError(
            "X is temporarily rate-limiting requests. Please wait a moment and try again.",
            status_code=429,
        )

    return ResolverUpstreamError(
        "Unable to retrieve video details from this post right now. Please try again later.",
        status_code=502,
    )


class YtDlpResolver(MediaResolver):
    """Resolves public X/Twitter video metadata via yt-dlp JSON dump mode.

    No video or metadata files are ever written to disk.
    """

    def __init__(self, timeout_seconds: int = _DEFAULT_TIMEOUT_SECONDS) -> None:
        self.timeout_seconds = timeout_seconds

    def _run_ytdlp_json_dump(self, url: str) -> Dict[str, Any]:
        cmd = [
            sys.executable,
            "-m",
            "yt_dlp",
            "--dump-single-json",
            "--skip-download",
            "--no-playlist",
            "--no-warnings",
            "--no-write-info-json",
            "--no-progress",
            "--",
            url,
        ]

        try:
            completed = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                stdin=subprocess.DEVNULL,
                timeout=self.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            logger.warning("yt-dlp timed out for %s", url)
            raise ResolverUpstreamError(
                "Timed out while fetching video info from X. Please try again.",
                status_code=504,
            ) from exc
        except OSError as exc:
            logger.exception("Failed to launch yt-dlp for %s", url)
            raise ResolverUpstreamError(
                "The video resolver tool could not be started on the server.",
                status_code=500,
            ) from exc

        if completed.returncode != 0:
            err_preview = (completed.stderr or "").strip().splitlines()
            logger.warning(
                "yt-dlp failed for %s (exit %s): %s",
                url,
                completed.returncode,
                err_preview[-1] if err_preview else "no stderr output",
            )
            raise _map_ytdlp_error(completed.stderr)

        stdout = completed.stdout.strip()
        if not stdout:
            raise NoVideoFoundError("No video metadata was returned for this post.")

        try:
            payload = json.loads(stdout)
        except json.JSONDecodeError as exc:
            raise ResolverUpstreamError(
                "Received unreadable metadata from the video resolver. Please try again.",
                status_code=502,
            ) from exc

        if not isinstance(payload, dict):
            raise ResolverUpstreamError(
                "Unexpected metadata format received from the video resolver.",
                status_code=502,
            )

        return payload

    async def resolve(self, url: str, tweet_id: str) -> ResolvedMedia:
        raw_info = await asyncio.to_thread(self._run_ytdlp_json_dump, url)
        entry = _pick_media_entry(raw_info)

        raw_duration = entry.get("duration")
        duration = (
            float(raw_duration)
            if isinstance(raw_duration, (int, float)) and raw_duration >= 0
            else None
        )

        formats = entry.get("formats") or []
        variants, variants_look_like_gif = _extract_mp4_variants(formats, duration)
        if not variants:
            raise NoVideoFoundError(
                "No direct MP4 video was found in this post. It may contain only images, text, or an unsupported stream."
            )

        ext_hint = str(entry.get("ext") or "").lower()
        media_type_hint = str(entry.get("media_type") or "").lower()
        is_gif = (
            variants_look_like_gif
            or ext_hint == "gif"
            or media_type_hint == "animated_gif"
        )

        resolved_tweet_id = tweet_id or str(entry.get("id") or "")
        return ResolvedMedia(
            tweet_id=resolved_tweet_id,
            title=_clean_title(entry, resolved_tweet_id),
            author=_clean_author(entry),
            thumbnail=_extract_thumbnail(entry),
            duration=duration,
            is_gif=is_gif,
            variants=variants,
        )
