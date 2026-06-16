import logging
import shutil
from pathlib import Path

logger = logging.getLogger(__name__)


def cleanup_path(path: str | Path | None) -> None:
    if not path:
        return
    target = Path(path)
    try:
        if target.is_file():
            target.unlink(missing_ok=True)
            parent = target.parent
            if parent.exists() and not any(parent.iterdir()):
                parent.rmdir()
        elif target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
    except OSError:
        logger.exception("cleanup_failed", extra={"path": str(target)})
