"""Structured logging via loguru.

JSON-by-default sink to `logs/<process>.log` with 100 MB rotation and last-10
retention. Stdout sink mirrors when in text-mode for dev TTYs.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from loguru import logger

from src.common.config import settings

LOG_DIR = Path("logs")


def _json_sink(message: Any) -> None:
    """Render a loguru record as a flat single-line JSON object on stdout."""
    record = message.record
    payload = {
        "ts": record["time"].isoformat(),
        "level": record["level"].name,
        "process": record["extra"].get("process", "unknown"),
        "module": record["name"],
        "msg": record["message"],
    }
    extra = {k: v for k, v in record["extra"].items() if k != "process"}
    if extra:
        payload["fields"] = extra
    if record["exception"]:
        payload["exception"] = str(record["exception"])
    sys.stdout.write(json.dumps(payload, default=str) + "\n")
    sys.stdout.flush()


def configure_logging(process_name: str) -> None:
    """Initialise loguru for a given process.

    Removes the default handler, installs a JSON-or-text stdout sink, and adds
    a rotating file sink at `logs/<process_name>.log`.
    """
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    logger.remove()
    logger.configure(extra={"process": process_name})

    if settings.log_format == "json":
        logger.add(_json_sink, level=settings.log_level, enqueue=False)
    else:
        logger.add(
            sys.stdout,
            level=settings.log_level,
            format=(
                "<green>{time:YYYY-MM-DDTHH:mm:ss.SSSZ}</green> "
                "| <level>{level: <8}</level> "
                "| <cyan>{extra[process]}</cyan> "
                "| <cyan>{name}</cyan> - <level>{message}</level>"
            ),
            colorize=True,
            enqueue=False,
        )

    logger.add(
        LOG_DIR / f"{process_name}.log",
        level=settings.log_level,
        rotation="100 MB",
        retention=10,
        serialize=True,
        enqueue=True,
    )

    logger.bind(process=process_name).info(
        "logging configured", level=settings.log_level, fmt=settings.log_format
    )


__all__ = ["configure_logging", "logger"]
