from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List, Optional

from pydantic import BaseModel, Field


class VideoVariant(BaseModel):
    """A single downloadable MP4 video option."""

    label: str = Field(..., description="Human-friendly quality label, e.g. HD (1080p)")
    url: str = Field(..., description="Direct MP4 URL")
    width: Optional[int] = None
    height: Optional[int] = None
    filesize_bytes: Optional[int] = None


class ResolvedMedia(BaseModel):
    """Normalized metadata returned by any MediaResolver implementation."""

    tweet_id: str
    title: str
    author: str
    thumbnail: Optional[str] = None
    duration: Optional[float] = None
    is_gif: bool = False
    variants: List[VideoVariant] = Field(default_factory=list)


class MediaResolutionError(Exception):
    """Base exception for expected, user-facing media resolution failures."""

    status_code: int = 502
    default_message: str = (
        "Could not fetch video information right now. Please try again later."
    )

    def __init__(
        self, message: Optional[str] = None, status_code: Optional[int] = None
    ) -> None:
        self.message = message or self.default_message
        if status_code is not None:
            self.status_code = status_code
        super().__init__(self.message)


class MediaNotFoundError(MediaResolutionError):
    status_code = 404
    default_message = (
        "This post could not be found. It may have been deleted or the URL may be incorrect."
    )


class PrivateMediaError(MediaResolutionError):
    status_code = 403
    default_message = (
        "This post is private, protected, or restricted and cannot be accessed."
    )


class NoVideoFoundError(MediaResolutionError):
    status_code = 422
    default_message = "No downloadable video was found in this post."


class ResolverUpstreamError(MediaResolutionError):
    status_code = 502
    default_message = (
        "Unable to retrieve video details from X right now. Please try again shortly."
    )


class MediaResolver(ABC):
    """Abstract interface for resolving public X/Twitter video metadata.

    Implementations (e.g., yt-dlp today, official X API v2 later) can be
    swapped without changing FastAPI route handlers.
    """

    @abstractmethod
    async def resolve(self, url: str, tweet_id: str) -> ResolvedMedia:
        """Resolve metadata and direct MP4 variants for a validated status URL."""
