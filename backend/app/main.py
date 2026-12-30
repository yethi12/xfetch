from __future__ import annotations

import asyncio
import logging
import os
import shutil
import subprocess
import tempfile
from typing import AsyncIterator, Optional

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask

from app.resolvers.base import MediaResolutionError, MediaResolver, ResolvedMedia
from app.resolvers.ytdlp_resolver import YtDlpResolver
from app.security import (
    InvalidDownloadURLError,
    sanitize_filename,
    validate_download_url,
)
from app.utils import InvalidTweetURLError, validate_and_extract_tweet_id

logger = logging.getLogger("xfetch")

_STREAM_CHUNK_SIZE = 65536
_MAX_GIF_BYTES = 100 * 1024 * 1024  # 100 MB safety guard for temp-file processing
_FFMPEG_TIMEOUT_SECONDS = 60
_DOWNLOAD_TIMEOUT = httpx.Timeout(connect=10.0, read=60.0, write=10.0, pool=10.0)
_DEFAULT_ALLOWED_ORIGINS = "http://localhost:3000,http://127.0.0.1:3000"


def _parse_allowed_origins() -> list[str]:
    raw = os.getenv("ALLOWED_ORIGINS", _DEFAULT_ALLOWED_ORIGINS)
    origins = [
        origin.strip().rstrip("/")
        for origin in raw.split(",")
        if origin.strip()
    ]
    return origins or ["http://localhost:3000", "http://127.0.0.1:3000"]


ALLOWED_ORIGINS = _parse_allowed_origins()

app = FastAPI(title="XFetch API", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials="*" not in ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "Content-Length"],
)


class ResolveRequest(BaseModel):
    url: str


_resolver_instance = YtDlpResolver()


def get_resolver() -> MediaResolver:
    """Return the active MediaResolver implementation."""
    return _resolver_instance


def _create_download_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=_DOWNLOAD_TIMEOUT,
        follow_redirects=False,
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    if request.url.path == "/api/download":
        return JSONResponse(
            status_code=400,
            content={"detail": "A valid 'url' query parameter is required."},
        )
    return JSONResponse(
        status_code=422,
        content={
            "detail": "Invalid request body. Please provide a JSON object with a 'url' string."
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled server error while handling %s", request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "Something went wrong on the server. Please try again later."},
    )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/resolve", response_model=ResolvedMedia)
async def resolve_media(
    payload: ResolveRequest,
    resolver: MediaResolver = Depends(get_resolver),
) -> ResolvedMedia:
    try:
        canonical_url, tweet_id = validate_and_extract_tweet_id(payload.url)
    except InvalidTweetURLError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        return await resolver.resolve(canonical_url, tweet_id)
    except MediaResolutionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


def _safe_remove(path: Optional[str]) -> None:
    if not path:
        return
    try:
        os.unlink(path)
    except OSError:
        pass


def _find_ffmpeg() -> Optional[str]:
    return shutil.which("ffmpeg")


def _reencode_gif_for_whatsapp(
    ffmpeg_path: str, input_path: str, output_path: str
) -> None:
    cmd = [
        ffmpeg_path,
        "-y",
        "-i",
        input_path,
        "-c:v",
        "libx264",
        "-profile:v",
        "baseline",
        "-level",
        "3.0",
        "-pix_fmt",
        "yuv420p",
        "-an",
        "-movflags",
        "+faststart",
        "-brand",
        "mp42",
        output_path,
    ]
    completed = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdin=subprocess.DEVNULL,
        timeout=_FFMPEG_TIMEOUT_SECONDS,
        check=False,
    )
    if completed.returncode != 0:
        err_preview = (completed.stderr or "").strip().splitlines()
        logger.warning(
            "ffmpeg re-encode failed (exit %s): %s",
            completed.returncode,
            err_preview[-1] if err_preview else "no stderr output",
        )
        raise RuntimeError("ffmpeg re-encode failed")


@app.get("/api/download")
async def download_media(
    url: str = Query(..., description="Direct video.twimg.com MP4 URL"),
    filename: Optional[str] = Query(
        default=None, description="Optional filename for the downloaded MP4"
    ),
    is_gif: bool = Query(
        default=False,
        description="When true, re-encode silent GIF MP4s with FFmpeg for WhatsApp compatibility",
    ),
) -> StreamingResponse:
    try:
        validated_url = validate_download_url(url)
    except InvalidDownloadURLError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    safe_filename = sanitize_filename(filename)

    client = _create_download_client()
    try:
        request = client.build_request("GET", validated_url)
        upstream = await client.send(request, stream=True)
    except httpx.TimeoutException as exc:
        await client.aclose()
        raise HTTPException(
            status_code=504,
            detail="Timed out while connecting to the video host. Please try again.",
        ) from exc
    except httpx.RequestError as exc:
        await client.aclose()
        raise HTTPException(
            status_code=502,
            detail="Could not fetch the video stream right now. Please try again.",
        ) from exc

    if upstream.status_code != 200:
        status_code = upstream.status_code
        await upstream.aclose()
        await client.aclose()
        if status_code == 404:
            raise HTTPException(
                status_code=404,
                detail="This video file is no longer available on the server.",
            )
        if status_code in (401, 403):
            raise HTTPException(
                status_code=403,
                detail="Access to this video file was denied by the upstream host.",
            )
        if status_code == 429:
            raise HTTPException(
                status_code=429,
                detail="The video host is temporarily rate-limiting requests. Please try again shortly.",
            )
        raise HTTPException(
            status_code=502,
            detail="Upstream video server returned an unexpected response.",
        )

    ffmpeg_path = _find_ffmpeg() if is_gif else None
    if is_gif and not ffmpeg_path:
        logger.warning(
            "ffmpeg is not installed; falling back to direct MP4 streaming for GIF download."
        )

    if is_gif and ffmpeg_path:
        input_path: Optional[str] = None
        output_path: Optional[str] = None
        try:
            with tempfile.NamedTemporaryFile(
                prefix="xfetch-in-", suffix=".mp4", delete=False
            ) as tmp_in:
                input_path = tmp_in.name
                total_bytes = 0
                async for chunk in upstream.aiter_bytes(chunk_size=_STREAM_CHUNK_SIZE):
                    total_bytes += len(chunk)
                    if total_bytes > _MAX_GIF_BYTES:
                        raise HTTPException(
                            status_code=413,
                            detail="This GIF file is too large to process right now.",
                        )
                    tmp_in.write(chunk)
        except HTTPException:
            await upstream.aclose()
            await client.aclose()
            _safe_remove(input_path)
            raise
        except httpx.HTTPError as exc:
            await upstream.aclose()
            await client.aclose()
            _safe_remove(input_path)
            raise HTTPException(
                status_code=502,
                detail="Could not download the GIF stream right now. Please try again.",
            ) from exc
        finally:
            await upstream.aclose()
            await client.aclose()

        try:
            fd_out, output_path = tempfile.mkstemp(prefix="xfetch-out-", suffix=".mp4")
            os.close(fd_out)
            await asyncio.to_thread(
                _reencode_gif_for_whatsapp, ffmpeg_path, input_path, output_path
            )
            file_size = os.path.getsize(output_path)
        except subprocess.TimeoutExpired as exc:
            _safe_remove(output_path)
            raise HTTPException(
                status_code=504,
                detail="Timed out while preparing this GIF for download. Please try again.",
            ) from exc
        except (OSError, RuntimeError) as exc:
            _safe_remove(output_path)
            raise HTTPException(
                status_code=502,
                detail="Could not prepare this GIF for WhatsApp right now. Please try again.",
            ) from exc
        finally:
            _safe_remove(input_path)

        headers = {
            "Content-Disposition": f'attachment; filename="{safe_filename}"',
            "Content-Length": str(file_size),
            "X-Content-Type-Options": "nosniff",
        }

        async def stream_file() -> AsyncIterator[bytes]:
            file_obj = open(output_path, "rb")
            try:
                while True:
                    chunk = file_obj.read(_STREAM_CHUNK_SIZE)
                    if not chunk:
                        break
                    yield chunk
            finally:
                file_obj.close()
                _safe_remove(output_path)

        return StreamingResponse(
            stream_file(),
            status_code=200,
            media_type="video/mp4",
            headers=headers,
            background=BackgroundTask(_safe_remove, output_path),
        )

    headers = {
        "Content-Disposition": f'attachment; filename="{safe_filename}"',
        "X-Content-Type-Options": "nosniff",
    }
    content_length = upstream.headers.get("content-length")
    if content_length and content_length.isdigit():
        headers["Content-Length"] = content_length

    async def stream_bytes() -> AsyncIterator[bytes]:
        try:
            async for chunk in upstream.aiter_bytes(chunk_size=_STREAM_CHUNK_SIZE):
                yield chunk
        except httpx.HTTPError:
            logger.warning("Upstream video stream interrupted mid-transfer.")
        finally:
            await upstream.aclose()
            await client.aclose()

    return StreamingResponse(
        stream_bytes(),
        status_code=200,
        media_type="video/mp4",
        headers=headers,
    )
