import pytest

from app.services.telegram_sender import VideoMetadata, send_download_result, send_download_results, video_metadata_from_probe


class FakeBot:
    def __init__(self) -> None:
        self.calls = []

    async def send_photo(self, chat_id, upload):
        self.calls.append(("photo", chat_id, upload.filename))

    async def send_video(self, chat_id, upload, **kwargs):
        self.calls.append(("video", chat_id, upload.filename, kwargs))

    async def send_document(self, chat_id, upload):
        self.calls.append(("document", chat_id, upload.filename))

    async def send_message(self, chat_id, text):
        self.calls.append(("message", chat_id, text))


def test_video_metadata_uses_stream_dimensions() -> None:
    metadata = video_metadata_from_probe(
        {
            "streams": [
                {
                    "width": 1920,
                    "height": 1080,
                    "duration": "12.4",
                }
            ],
            "format": {"duration": "12.4"},
        }
    )

    assert metadata == VideoMetadata(width=1920, height=1080, duration=12)


@pytest.mark.asyncio
async def test_send_download_result_sends_photo_for_image() -> None:
    bot = FakeBot()

    await send_download_result(bot, 123, "/tmp/photo.jpg", "photo.jpg")

    assert bot.calls == [("photo", 123, "photo.jpg")]


@pytest.mark.asyncio
async def test_send_download_result_sends_document_for_unknown_file() -> None:
    bot = FakeBot()

    await send_download_result(bot, 123, "/tmp/archive.bin", "archive.bin")

    assert bot.calls == [("document", 123, "archive.bin")]


@pytest.mark.asyncio
async def test_send_download_results_announces_batch() -> None:
    bot = FakeBot()

    await send_download_results(bot, 123, ["/tmp/one.jpg", "/tmp/two.jpg"])

    assert bot.calls[0] == ("message", 123, "Uploading 2 media items to Telegram...")
    assert [call[0] for call in bot.calls[1:]] == ["photo", "photo"]


def test_video_metadata_swaps_dimensions_for_rotation_tag() -> None:
    metadata = video_metadata_from_probe(
        {
            "streams": [
                {
                    "width": 1080,
                    "height": 1920,
                    "tags": {"rotate": "90"},
                }
            ],
            "format": {"duration": "20.8"},
        }
    )

    assert metadata == VideoMetadata(width=1920, height=1080, duration=21)


def test_video_metadata_swaps_dimensions_for_side_data_rotation() -> None:
    metadata = video_metadata_from_probe(
        {
            "streams": [
                {
                    "width": 1080,
                    "height": 1920,
                    "side_data_list": [{"rotation": -90}],
                    "duration": "5.1",
                }
            ]
        }
    )

    assert metadata == VideoMetadata(width=1920, height=1080, duration=5)
