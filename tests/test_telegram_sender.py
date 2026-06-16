from app.services.telegram_sender import VideoMetadata, video_metadata_from_probe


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
