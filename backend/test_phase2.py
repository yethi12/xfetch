"""Verification checks for Phase 2 (/api/download SSRF protection, filename sanitization, and streaming)."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from unittest.mock import patch

import httpx

from app.main import app
from app.resolvers.ytdlp_resolver import _extract_mp4_variants
from app.security import sanitize_filename

BASE_URL = "http://localhost:8000"


def check_live_ssrf_rejections() -> None:
    rejected_urls = [
        ("evil domain", "https://example.com/evil.mp4"),
        ("non-https twimg", "http://video.twimg.com/test.mp4"),
        ("subdomain spoof", "https://video.twimg.com.evil.com/test.mp4"),
        ("non-video twimg", "https://pbs.twimg.com/media/test.jpg"),
        ("ipv4 address", "https://127.0.0.1/test.mp4"),
        ("custom port", "https://video.twimg.com:8443/test.mp4"),
        ("credentials", "https://user:pass@video.twimg.com/test.mp4"),
    ]

    with httpx.Client(base_url=BASE_URL, timeout=10.0) as client:
        for label, bad_url in rejected_urls:
            resp = client.get("/api/download", params={"url": bad_url})
            assert resp.status_code == 400, (
                f"[{label}] expected 400, got {resp.status_code}: {resp.text}"
            )
            body = resp.json()
            assert "detail" in body and body["detail"], f"[{label}] missing friendly detail"
            print(f"PASS [live 400] {label}: {body['detail']}")


def check_filename_sanitization() -> None:
    cases = [
        (None, "xfetch-video.mp4"),
        ("", "xfetch-video.mp4"),
        ("../../", "xfetch-video.mp4"),
        ("../../etc/passwd", "passwd.mp4"),
        ("../../evil.mp4", "evil.mp4"),
        (r"..\..\windows\clip_01.MP4", "clip_01.mp4"),
        ("My Cool Video! (1080p)", "My-Cool-Video-1080p.mp4"),
        ("bad\r\nheader;name\".mp4", "badheadername.mp4"),
        ("!!!???.mp4", "xfetch-video.mp4"),
        ("valid_name-720p.mp4", "valid_name-720p.mp4"),
    ]
    for raw, expected in cases:
        result = sanitize_filename(raw)
        assert result == expected, f"sanitize_filename({raw!r}) -> {result!r}, expected {expected!r}"
        assert ".." not in result and "/" not in result and "\\" not in result
        assert result.endswith(".mp4")
    print(f"PASS [sanitize_filename] {len(cases)} cases verified")


async def check_streaming_headers_and_body() -> None:
    """Verify StreamingResponse forwards Content-Type, Content-Length, and Content-Disposition."""
    import app.main as main_module

    fake_mp4 = b"\x00\x00\x00\x18ftypmp42" + b"x" * 2048

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://video.twimg.com/ext_tw_video/123/pu/vid/test.mp4"
        return httpx.Response(
            200,
            headers={
                "Content-Type": "video/mp4",
                "Content-Length": str(len(fake_mp4)),
            },
            content=fake_mp4,
        )

    original_factory = main_module._create_download_client
    main_module._create_download_client = lambda: httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        follow_redirects=False,
    )
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get(
                "/api/download",
                params={
                    "url": "https://video.twimg.com/ext_tw_video/123/pu/vid/test.mp4",
                    "filename": "../../my clip!.mp4",
                },
            )
            assert resp.status_code == 200, resp.text
            assert resp.headers["content-type"] == "video/mp4"
            assert resp.headers["content-length"] == str(len(fake_mp4))
            assert (
                resp.headers["content-disposition"]
                == 'attachment; filename="my-clip.mp4"'
            )
            assert resp.content == fake_mp4
            print("PASS [streaming mock] Content-Type, Content-Length, Content-Disposition, and body verified")
    finally:
        main_module._create_download_client = original_factory


def check_gif_detection() -> None:
    gif_formats = [
        {
            "url": "https://video.twimg.com/tweet_video/abc123.mp4",
            "ext": "mp4",
            "protocol": "https",
            "vcodec": "avc1",
            "acodec": "none",
            "width": 480,
            "height": 270,
        }
    ]
    variants, is_gif = _extract_mp4_variants(gif_formats, duration=3.0)
    assert len(variants) == 1 and is_gif is True, (variants, is_gif)

    silent_formats = [
        {
            "url": "https://video.twimg.com/ext_tw_video/999/pu/vid/640x360/silent.mp4",
            "ext": "mp4",
            "protocol": "https",
            "vcodec": "avc1",
            "acodec": "none",
            "width": 640,
            "height": 360,
        }
    ]
    _, is_silent_gif = _extract_mp4_variants(silent_formats, duration=3.0)
    assert is_silent_gif is True

    video_with_audio = [
        {
            "url": "https://video.twimg.com/ext_tw_video/999/pu/vid/1280x720/video.mp4",
            "ext": "mp4",
            "protocol": "https",
            "vcodec": "avc1",
            "acodec": "mp4a.40.2",
            "width": 1280,
            "height": 720,
        }
    ]
    _, is_video_gif = _extract_mp4_variants(video_with_audio, duration=5.0)
    assert is_video_gif is False
    print("PASS [is_gif detection] tweet_video, silent MP4, and audio MP4 verified")


async def check_gif_ffmpeg_and_fallback() -> None:
    """Verify is_gif fallback without ffmpeg and re-encode + cleanup with ffmpeg."""
    import app.main as main_module

    source_bytes = b"\x00\x00\x00\x18ftypisom" + b"a" * 512
    encoded_bytes = b"\x00\x00\x00\x18ftypmp42" + b"b" * 768

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={
                "Content-Type": "video/mp4",
                "Content-Length": str(len(source_bytes)),
            },
            content=source_bytes,
        )

    original_factory = main_module._create_download_client
    main_module._create_download_client = lambda: httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        follow_redirects=False,
    )
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1) Fallback when ffmpeg is missing
            with patch.object(main_module, "_find_ffmpeg", return_value=None):
                resp = await client.get(
                    "/api/download",
                    params={
                        "url": "https://video.twimg.com/tweet_video/abc123.mp4",
                        "filename": "looping-gif.mp4",
                        "is_gif": "true",
                    },
                )
                assert resp.status_code == 200, resp.text
                assert resp.headers["content-type"] == "video/mp4"
                assert resp.headers["content-disposition"] == 'attachment; filename="looping-gif.mp4"'
                assert resp.content == source_bytes
            print("PASS [is_gif fallback] streams directly when ffmpeg is absent")

            # 2) FFmpeg path (mocked subprocess writing output file + verifying flags & cleanup)
            captured_cmd: list[str] = []
            captured_paths: list[str] = []

            def fake_run(cmd, **kwargs):
                captured_cmd.extend(cmd)
                in_path = cmd[cmd.index("-i") + 1]
                out_path = cmd[-1]
                captured_paths.extend([in_path, out_path])
                assert os.path.exists(in_path)
                with open(out_path, "wb") as f:
                    f.write(encoded_bytes)
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            with patch.object(main_module, "_find_ffmpeg", return_value="ffmpeg"):
                with patch.object(main_module.subprocess, "run", side_effect=fake_run):
                    resp = await client.get(
                        "/api/download",
                        params={
                            "url": "https://video.twimg.com/tweet_video/abc123.mp4",
                            "filename": "../../my gif!.mp4",
                            "is_gif": "true",
                        },
                    )
                    assert resp.status_code == 200, resp.text
                    assert resp.headers["content-type"] == "video/mp4"
                    assert resp.headers["content-length"] == str(len(encoded_bytes))
                    assert resp.headers["content-disposition"] == 'attachment; filename="my-gif.mp4"'
                    assert resp.headers["x-content-type-options"] == "nosniff"
                    assert resp.content == encoded_bytes

            for flag in ("libx264", "baseline", "3.0", "yuv420p", "-an", "+faststart", "mp42"):
                assert flag in captured_cmd, f"Missing ffmpeg arg: {flag}"
            for path in captured_paths:
                assert not os.path.exists(path), f"Temp file not cleaned up: {path}"
            print("PASS [is_gif ffmpeg] WhatsApp flags, Content-Length, and temp cleanup verified")
    finally:
        main_module._create_download_client = original_factory


def main() -> int:
    check_filename_sanitization()
    check_gif_detection()
    check_live_ssrf_rejections()
    asyncio.run(check_streaming_headers_and_body())
    asyncio.run(check_gif_ffmpeg_and_fallback())
    print("\nALL PHASE 2 CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
