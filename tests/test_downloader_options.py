from types import SimpleNamespace

from app.services.downloader import (
    DEFAULT_FORMAT,
    DownloadResult,
    DownloadTooLargeError,
    KICK_FORMAT,
    build_gallery_command,
    build_video_normalization_command,
    estimate_preparation_and_upload_seconds,
    estimate_upload_seconds,
    build_ydl_options,
    create_writable_instagram_cookie_copy,
    is_gallery_supported_url,
    is_kick_url,
    is_live_stream,
    media_type_for_paths,
    select_format_for_url,
    should_prefer_gallery_dl,
    stop_if_download_too_large,
    video_probe_is_telegram_compatible,
    _download_instagram_sync,
)
from pathlib import Path


SETTINGS = SimpleNamespace(
    max_file_bytes=49 * 1024 * 1024,
    ytdlp_socket_timeout_seconds=30,
    ytdlp_retries=5,
    ytdlp_fragment_retries=5,
    gallery_dl_timeout_seconds=300,
    max_media_items=10,
    instagram_cookies_file=None,
    video_prepare_mb_per_second=0.30,
    telegram_upload_mb_per_second=1.50,
)


def test_kick_urls_use_kick_hls_format() -> None:
    assert select_format_for_url("https://kick.com/example/videos/abc") == KICK_FORMAT
    assert select_format_for_url("https://www.kick.com/example/videos/abc") == KICK_FORMAT
    assert select_format_for_url("https://clips.kick.com/clips/abc") == KICK_FORMAT


def test_non_kick_urls_use_default_format() -> None:
    assert select_format_for_url("https://instagram.com/reel/abc") == DEFAULT_FORMAT


def test_gallery_supported_urls_are_limited_to_media_urls() -> None:
    assert is_gallery_supported_url("https://www.instagram.com/stories/example/123")
    assert is_gallery_supported_url("https://www.instagram.com/p/abc123/")
    assert is_gallery_supported_url("https://www.instagram.com/reel/abc123/")
    assert is_gallery_supported_url("https://www.tiktok.com/@alice/photo/7641239297982598422")
    assert is_gallery_supported_url("https://x.com/example/status/1234567890")
    assert not is_gallery_supported_url("https://www.tiktok.com/@alice")
    assert not is_gallery_supported_url("https://kick.com/example")


def test_photo_story_urls_prefer_gallery_dl() -> None:
    assert should_prefer_gallery_dl("https://www.instagram.com/stories/example/123")
    assert should_prefer_gallery_dl("https://www.tiktok.com/@alice/photo/7641239297982598422")
    assert not should_prefer_gallery_dl("https://www.instagram.com/reel/abc123/")


def test_media_type_for_paths() -> None:
    assert media_type_for_paths([Path("photo.jpg")]) == "photo"
    assert media_type_for_paths([Path("video.mp4")]) == "video"
    assert media_type_for_paths([Path("photo.jpg"), Path("video.mp4")]) == "mixed"


def test_telegram_video_compatibility_requires_h264_mp4_and_aac() -> None:
    compatible = {
        "streams": [
            {"codec_type": "video", "codec_name": "h264", "pix_fmt": "yuv420p"},
            {"codec_type": "audio", "codec_name": "aac"},
        ]
    }
    vp9_video = {
        "streams": [
            {"codec_type": "video", "codec_name": "vp9", "pix_fmt": "yuv420p"},
            {"codec_type": "audio", "codec_name": "aac"},
        ]
    }

    assert video_probe_is_telegram_compatible(Path("story.mp4"), compatible)
    assert not video_probe_is_telegram_compatible(Path("story.webm"), compatible)
    assert not video_probe_is_telegram_compatible(Path("story.mp4"), vp9_video)


def test_video_normalization_targets_telegram_compatible_codecs() -> None:
    command = build_video_normalization_command(Path("story.mp4"), Path("story.telegram.mp4"))

    assert command[0] == "ffmpeg"
    assert command[command.index("-c:v") + 1] == "libx264"
    assert command[command.index("-pix_fmt") + 1] == "yuv420p"
    assert command[command.index("-c:a") + 1] == "aac"
    assert command[command.index("-movflags") + 1] == "+faststart"


def test_time_estimates_scale_with_actual_file_size() -> None:
    small = 5 * 1024 * 1024
    large = 20 * 1024 * 1024

    assert estimate_upload_seconds(large, SETTINGS) > estimate_upload_seconds(small, SETTINGS)
    assert estimate_preparation_and_upload_seconds(large, SETTINGS) > estimate_preparation_and_upload_seconds(
        small, SETTINGS
    )


def test_kick_options_prefer_native_hls() -> None:
    options = build_ydl_options("https://kick.com/example/videos/abc", "/tmp/%(title)s.%(ext)s", SETTINGS)
    assert options["format"] == KICK_FORMAT
    assert "height<=" not in options["format"]
    assert options["hls_prefer_native"] is True
    assert options["format_sort"] == ["res", "fps", "br"]
    assert options["merge_output_format"] == "mp4"
    assert options["socket_timeout"] == 30
    assert options["retries"] == 5
    assert options["fragment_retries"] == 5
    assert options["extractor_retries"] == 5
    assert options["file_access_retries"] == 5
    assert options["continuedl"] is True
    assert options["progress_hooks"]
    assert "max_filesize" not in options


def test_public_instagram_ydlp_is_anonymous_and_gallery_can_authenticate() -> None:
    settings = SimpleNamespace(**{**SETTINGS.__dict__, "instagram_cookies_file": Path("/run/secrets/instagram-cookies.txt")})

    ydl_options = build_ydl_options("https://instagram.com/reel/abc", "/tmp/%(title)s.%(ext)s", settings)
    gallery_command = build_gallery_command("https://instagram.com/stories/alice/123", Path("/tmp/job"), settings)

    assert "cookiefile" not in ydl_options
    assert gallery_command[-5:] == [
        "--option",
        "cookies-update=false",
        "--cookies",
        "/run/secrets/instagram-cookies.txt",
        "https://instagram.com/stories/alice/123",
    ]


def test_gallery_can_run_anonymously_for_public_instagram_media() -> None:
    settings = SimpleNamespace(**{**SETTINGS.__dict__, "instagram_cookies_file": Path("/run/secrets/instagram-cookies.txt")})

    command = build_gallery_command(
        "https://instagram.com/reel/abc",
        Path("/tmp/job"),
        settings,
        use_instagram_cookies=False,
    )

    assert "--cookies" not in command


def test_authenticated_ydlp_uses_writable_per_job_cookie_copy(tmp_path) -> None:
    secret = tmp_path / "secret-cookies.txt"
    secret.write_text("cookie data")
    secret.chmod(0o400)
    job_dir = tmp_path / "job"
    job_dir.mkdir()
    settings = SimpleNamespace(**{**SETTINGS.__dict__, "instagram_cookies_file": secret})

    cookie_copy = create_writable_instagram_cookie_copy(job_dir, settings)
    options = build_ydl_options(
        "https://instagram.com/reel/abc",
        "/tmp/%(title)s.%(ext)s",
        settings,
        cookie_file=cookie_copy,
    )

    assert cookie_copy is not None
    assert cookie_copy.read_text() == "cookie data"
    assert cookie_copy.stat().st_mode & 0o777 == 0o600
    assert options["cookiefile"] == str(cookie_copy)


def test_public_instagram_success_does_not_attempt_authenticated_fallback(monkeypatch, tmp_path) -> None:
    calls = []

    def fake_ytdlp(url, job_dir, settings, progress_callback=None, *, cookie_file=None):
        calls.append(("yt_dlp", cookie_file))
        return DownloadResult(True, "/tmp/video.mp4", "video.mp4", 10, 1, "title", None, "completed")

    def unexpected_gallery(*args, **kwargs):
        raise AssertionError("gallery-dl should not run after anonymous yt-dlp succeeds")

    monkeypatch.setattr("app.services.downloader._download_ytdlp_sync", fake_ytdlp)
    monkeypatch.setattr("app.services.downloader._download_gallery_sync", unexpected_gallery)

    result = _download_instagram_sync("https://instagram.com/reel/abc", tmp_path, SETTINGS)

    assert result.success
    assert calls == [("yt_dlp", None)]


def test_instagram_cookie_file_is_not_used_for_other_sites() -> None:
    settings = SimpleNamespace(**{**SETTINGS.__dict__, "instagram_cookies_file": Path("/run/secrets/instagram-cookies.txt")})

    ydl_options = build_ydl_options("https://youtube.com/watch?v=abc", "/tmp/%(title)s.%(ext)s", settings)
    gallery_command = build_gallery_command("https://x.com/alice/status/123", Path("/tmp/job"), settings)

    assert "cookiefile" not in ydl_options
    assert "--cookies" not in gallery_command


def test_is_kick_url() -> None:
    assert is_kick_url("https://kick.com/example")
    assert is_kick_url("https://www.kick.com/example")
    assert not is_kick_url("https://x.com/example/status/123")


def test_live_stream_detection() -> None:
    assert is_live_stream({"is_live": True})
    assert is_live_stream({"live_status": "is_live"})
    assert not is_live_stream({"live_status": "was_live"})


def test_download_size_hook_rejects_oversized_file() -> None:
    hook = stop_if_download_too_large(100)

    try:
        hook({"total_bytes": 101})
    except DownloadTooLargeError as exc:
        assert exc.file_size_bytes == 101
    else:
        raise AssertionError("expected oversized download to be rejected")


def test_download_size_hook_allows_unknown_or_small_size() -> None:
    hook = stop_if_download_too_large(100)

    hook({})
    hook({"total_bytes": 100})
    hook({"total_bytes_estimate": 99})
