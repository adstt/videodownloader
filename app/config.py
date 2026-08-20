from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    bot_token: str = Field(..., alias="BOT_TOKEN")
    admin_chat_id: int | None = Field(
        None,
        validation_alias=AliasChoices("ADMIN_CHAT_ID", "Admin_Chat_ID", "admin_chat_id"),
    )

    postgres_db: str = Field("video_bot", alias="POSTGRES_DB")
    postgres_user: str = Field("video_bot", alias="POSTGRES_USER")
    postgres_password: str = Field("video_bot_password", alias="POSTGRES_PASSWORD")
    postgres_host: str = Field("postgres", alias="POSTGRES_HOST")
    postgres_port: int = Field(5432, alias="POSTGRES_PORT")
    database_url: str = Field(..., alias="DATABASE_URL")

    redis_url: str = Field("redis://redis:6379/0", alias="REDIS_URL")

    telegram_api_base_url: str | None = Field(None, alias="TELEGRAM_API_BASE_URL")
    telegram_api_is_local: bool = Field(False, alias="TELEGRAM_API_IS_LOCAL")
    telegram_request_timeout_seconds: int = Field(120, alias="TELEGRAM_REQUEST_TIMEOUT_SECONDS")
    redis_enqueue_retries: int = Field(3, alias="REDIS_ENQUEUE_RETRIES")
    redis_enqueue_retry_delay_seconds: float = Field(1.5, alias="REDIS_ENQUEUE_RETRY_DELAY_SECONDS")
    stale_job_minutes: int = Field(60, alias="STALE_JOB_MINUTES")
    ytdlp_socket_timeout_seconds: int = Field(30, alias="YTDLP_SOCKET_TIMEOUT_SECONDS")
    ytdlp_retries: int = Field(5, alias="YTDLP_RETRIES")
    ytdlp_fragment_retries: int = Field(5, alias="YTDLP_FRAGMENT_RETRIES")
    gallery_dl_timeout_seconds: int = Field(300, alias="GALLERY_DL_TIMEOUT_SECONDS")
    max_media_items: int = Field(10, alias="MAX_MEDIA_ITEMS")
    video_prepare_mb_per_second: float = Field(0.30, alias="VIDEO_PREPARE_MB_PER_SECOND")
    telegram_upload_mb_per_second: float = Field(1.50, alias="TELEGRAM_UPLOAD_MB_PER_SECOND")
    instagram_cookies_file: Path | None = Field(None, alias="INSTAGRAM_COOKIES_FILE")

    max_file_mb: int = Field(49, alias="MAX_FILE_MB")
    max_duration_seconds: int = Field(600, alias="MAX_DURATION_SECONDS")
    daily_free_download_limit: int = Field(10, alias="DAILY_FREE_DOWNLOAD_LIMIT")
    max_active_jobs_per_user: int = Field(2, alias="MAX_ACTIVE_JOBS_PER_USER")
    failure_cooldown_threshold: int = Field(3, alias="FAILURE_COOLDOWN_THRESHOLD")
    failure_cooldown_window_minutes: int = Field(30, alias="FAILURE_COOLDOWN_WINDOW_MINUTES")
    failure_cooldown_minutes: int = Field(30, alias="FAILURE_COOLDOWN_MINUTES")
    failed_url_cooldown_hours: int = Field(24, alias="FAILED_URL_COOLDOWN_HOURS")
    supported_domains: list[str] = Field(
        default_factory=lambda: [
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
        ],
        alias="SUPPORTED_DOMAINS",
    )

    download_dir: Path = Field(Path("/tmp/video_bot_downloads"), alias="DOWNLOAD_DIR")
    log_level: str = Field("INFO", alias="LOG_LEVEL")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        enable_decoding=False,
    )

    @field_validator("admin_chat_id", mode="before")
    @classmethod
    def parse_optional_admin_chat_id(cls, value: str | int | None) -> int | None:
        if value == "":
            return None
        return value

    @field_validator("telegram_api_base_url", mode="before")
    @classmethod
    def parse_optional_telegram_api_base_url(cls, value: str | None) -> str | None:
        if value is None or value.strip() == "":
            return None
        return value.strip().rstrip("/")

    @field_validator("instagram_cookies_file", mode="before")
    @classmethod
    def parse_optional_instagram_cookies_file(cls, value: str | Path | None) -> Path | None:
        if value is None or (isinstance(value, str) and value.strip() == ""):
            return None
        return Path(value)

    @field_validator("supported_domains", mode="before")
    @classmethod
    def parse_domains(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [item.strip().lower() for item in value.split(",") if item.strip()]
        return [item.lower() for item in value]

    @property
    def max_file_bytes(self) -> int:
        return self.max_file_mb * 1024 * 1024

    @property
    def admin_ids(self) -> set[int]:
        return {self.admin_chat_id} if self.admin_chat_id else set()


@lru_cache
def get_settings() -> Settings:
    return Settings()
