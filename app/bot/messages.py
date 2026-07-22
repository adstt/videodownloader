START = """🎥 Media downloader for TikTok, YouTube, Instagram, Kick, and X.

Send me a video, photo, post, or story link from any of these platforms, and I’ll download it for you in a Telegram-friendly format.

Use this bot for your own content, public clips, or videos you are authorised to download.

Paste your link and I’ll do the rest 👇"""

HELP = """Send one public TikTok, YouTube, Instagram, Kick, or X video, photo, post, or story link.

Only use this bot for content you own, public-domain content, Creative Commons content, or content you are otherwise authorised to download.

If something is not working, tap Feedback and describe the problem."""

BOT_DESCRIPTION = "Downloads videos, photos, posts, and stories from TikTok, YouTube, Instagram, Kick, and X when publicly available."
BOT_SHORT_DESCRIPTION = "Download videos, photos, and stories."

def _format_duration(seconds: int) -> str:
    if seconds % 60 == 0:
        minutes = seconds // 60
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    minutes, remaining_seconds = divmod(seconds, 60)
    if minutes:
        return f"{minutes}m {remaining_seconds}s"
    return f"{seconds} second{'s' if seconds != 1 else ''}"


def format_limits(settings) -> str:
    return "\n".join(
        [
            "Limits & capabilities:",
            "- Platforms: TikTok, YouTube, Instagram, Kick, and X/Twitter",
            "- Media: videos, reels, clips, posts, photos, and supported public stories",
            "- Stories: Instagram and TikTok stories when publicly accessible",
            f"- Max video length: {_format_duration(settings.max_duration_seconds)}",
            f"- Max file size: {settings.max_file_mb} MB per media file",
            f"- Max media items: {settings.max_media_items} photos/videos per post or story batch",
            f"- Free downloads: {settings.daily_free_download_limit} per day",
            f"- Active jobs: {settings.max_active_jobs_per_user} waiting or processing at once",
            (
                "- Failure cooldown: "
                f"{settings.failure_cooldown_threshold} failed attempts within "
                f"{settings.failure_cooldown_window_minutes} minutes pauses downloads for "
                f"{settings.failure_cooldown_minutes} minutes"
            ),
            "- Access: public/authorized content only; private, login-only, paid, DRM, or blocked content may fail",
        ]
    )

UNSUPPORTED_URL = "This link is not supported yet. Please send a TikTok, YouTube, Instagram, Kick, or X video, photo, post, or story link."
QUOTA_EXCEEDED = "You have reached your daily free download limit. Please try again tomorrow."
DOWNLOADING = "Downloading your video..."
UPLOADING = "Uploading to Telegram..."
TOO_LARGE = "The video is too large for this bot version. Please try a shorter video or lower quality version."
FAILURE = "I could not download this video. It may be private, restricted, too large, or temporarily unsupported."
BLOCKED = "This bot is not available for your account."
QUEUE_LIMIT_REACHED = "You already have videos waiting or processing. Please wait for them to finish before sending another link."
FAILURE_COOLDOWN = "Too many recent downloads failed for your account. Please wait a bit before trying again."
FEEDBACK_PROMPT = "Please type your feedback or describe the problem."
FEEDBACK_SENT = "Thanks — someone will get back to you shortly."
FEEDBACK_CANCELLED = "Feedback cancelled. You can send a video link whenever you are ready."
FEEDBACK_UNAVAILABLE = "Feedback is temporarily unavailable because the bot owner has not configured an admin chat."
