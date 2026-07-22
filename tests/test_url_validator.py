from app.services.url_validator import validate_url

ALLOWED = [
    "youtube.com",
    "youtu.be",
    "instagram.com",
    "tiktok.com",
    "vm.tiktok.com",
    "kick.com",
    "clips.kick.com",
    "x.com",
    "twitter.com",
    "mobile.twitter.com",
]


def test_valid_youtube_url() -> None:
    result = validate_url("watch this https://www.youtube.com/watch?v=abc123", ALLOWED)
    assert result.is_valid
    assert result.domain == "youtube.com"
    assert result.url == "https://youtube.com/watch?v=abc123"


def test_valid_youtu_be_url() -> None:
    result = validate_url("https://youtu.be/abc123", ALLOWED)
    assert result.is_valid
    assert result.domain == "youtu.be"


def test_valid_instagram_url() -> None:
    result = validate_url("https://instagram.com/reel/abc123/", ALLOWED)
    assert result.is_valid
    assert result.domain == "instagram.com"


def test_valid_tiktok_url() -> None:
    result = validate_url("https://vm.tiktok.com/ZMabc123/", ALLOWED)
    assert result.is_valid
    assert result.domain == "vm.tiktok.com"


def test_valid_tiktok_photo_url() -> None:
    result = validate_url("https://www.tiktok.com/@alice/photo/7641239297982598422", ALLOWED)
    assert result.is_valid
    assert result.domain == "tiktok.com"
    assert result.url == "https://tiktok.com/@alice/photo/7641239297982598422"


def test_valid_kick_url() -> None:
    result = validate_url("https://kick.com/example/videos/abc123", ALLOWED)
    assert result.is_valid
    assert result.domain == "kick.com"


def test_valid_www_kick_url_normalizes() -> None:
    result = validate_url("https://www.kick.com/example/videos/abc123", ALLOWED)
    assert result.is_valid
    assert result.domain == "kick.com"
    assert result.url == "https://kick.com/example/videos/abc123"


def test_valid_kick_clip_url() -> None:
    result = validate_url("https://clips.kick.com/clips/abc123", ALLOWED)
    assert result.is_valid
    assert result.domain == "clips.kick.com"


def test_valid_x_url() -> None:
    result = validate_url("https://x.com/example/status/1234567890?s=20", ALLOWED)
    assert result.is_valid
    assert result.domain == "x.com"


def test_valid_twitter_mobile_url() -> None:
    result = validate_url("https://mobile.twitter.com/example/status/1234567890", ALLOWED)
    assert result.is_valid
    assert result.domain == "mobile.twitter.com"


def test_valid_twitter_url() -> None:
    result = validate_url("https://twitter.com/example/status/1234567890", ALLOWED)
    assert result.is_valid
    assert result.domain == "twitter.com"


def test_invalid_unsupported_domain() -> None:
    result = validate_url("https://example.com/video", ALLOWED)
    assert not result.is_valid
    assert result.reason == "unsupported_domain"


def test_text_with_no_url() -> None:
    result = validate_url("hello there", ALLOWED)
    assert not result.is_valid
    assert result.reason == "no_url"
