from types import SimpleNamespace

from app.services.downloader import (
    DEFAULT_FORMAT,
    DownloadTooLargeError,
    KICK_FORMAT,
    build_ydl_options,
    is_gallery_supported_url,
    is_kick_url,
    is_live_stream,
    media_type_for_paths,
    select_format_for_url,
    should_prefer_gallery_dl,
    stop_if_download_too_large,
)
from pathlib import Path


SETTINGS = SimpleNamespace(
    max_file_bytes=49 * 1024 * 1024,
    ytdlp_socket_timeout_seconds=30,
    ytdlp_retries=5,
    ytdlp_fragment_retries=5,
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
