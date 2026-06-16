from arq.worker import run_worker

from app.config import get_settings
from app.logging_config import setup_logging
from app.redis import redis_settings_from_url
from app.worker.jobs import process_download_job

settings = get_settings()
setup_logging(settings.log_level)


class WorkerSettings:
    functions = [process_download_job]
    redis_settings = redis_settings_from_url(settings.redis_url)
    max_jobs = 2
    job_timeout = 900


if __name__ == "__main__":
    run_worker(WorkerSettings)
