from types import SimpleNamespace

from app.services.downloader import (
    DEFAULT_FORMAT,
    KICK_FORMAT,
    build_ydl_options,
    is_kick_url,
    is_live_stream,
    select_format_for_url,
)


SETTINGS = SimpleNamespace(max_file_bytes=49 * 1024 * 1024)


def test_kick_urls_use_kick_hls_format() -> None:
    assert select_format_for_url("https://kick.com/example/videos/abc") == KICK_FORMAT
    assert select_format_for_url("https://www.kick.com/example/videos/abc") == KICK_FORMAT
    assert select_format_for_url("https://clips.kick.com/clips/abc") == KICK_FORMAT


def test_non_kick_urls_use_default_format() -> None:
    assert select_format_for_url("https://instagram.com/reel/abc") == DEFAULT_FORMAT


def test_kick_options_prefer_native_hls() -> None:
    options = build_ydl_options("https://kick.com/example/videos/abc", "/tmp/%(title)s.%(ext)s", SETTINGS)
    assert options["format"] == KICK_FORMAT
    assert "height<=" not in options["format"]
    assert options["hls_prefer_native"] is True
    assert options["format_sort"] == ["res", "fps", "br"]
    assert options["merge_output_format"] == "mp4"


def test_is_kick_url() -> None:
    assert is_kick_url("https://kick.com/example")
    assert is_kick_url("https://www.kick.com/example")
    assert not is_kick_url("https://x.com/example/status/123")


def test_live_stream_detection() -> None:
    assert is_live_stream({"is_live": True})
    assert is_live_stream({"live_status": "is_live"})
    assert not is_live_stream({"live_status": "was_live"})
