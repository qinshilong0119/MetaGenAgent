from __future__ import annotations

import json
import logging
import re
import sys
from pathlib import Path


SENSITIVE_KEY_PATTERN = re.compile(r"(authorization|api[_-]?key|token|secret)", re.IGNORECASE)
SENSITIVE_VALUE_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]+"),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]+", re.IGNORECASE),
]


def sanitize_string(value: str) -> str:
    sanitized = value
    for pattern in SENSITIVE_VALUE_PATTERNS:
        sanitized = pattern.sub("***", sanitized)
    return sanitized


def sanitize_data(value):
    if isinstance(value, dict):
        sanitized = {}
        for key, item in value.items():
            if SENSITIVE_KEY_PATTERN.search(str(key)):
                sanitized[key] = "***"
            else:
                sanitized[key] = sanitize_data(item)
        return sanitized
    if isinstance(value, list):
        return [sanitize_data(item) for item in value]
    if isinstance(value, str):
        return sanitize_string(value)
    return value


class TeeStream:
    def __init__(self, *streams):
        self.streams = streams

    def write(self, data: str) -> int:
        clean = sanitize_string(data)
        for stream in self.streams:
            stream.write(clean)
            stream.flush()
        return len(data)

    def flush(self) -> None:
        for stream in self.streams:
            stream.flush()

    def close(self) -> None:
        for stream in self.streams:
            if stream in (sys.stdout, sys.stderr):
                continue
            close_fn = getattr(stream, "close", None)
            if callable(close_fn):
                close_fn()


def build_runtime_logger(log_path: Path, level: str = "INFO") -> logging.Logger:
    logger = logging.getLogger(f"metagen.runtime.{log_path}")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.handlers = []
    logger.propagate = False

    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    return logger


def dump_json_line(path: Path, payload: dict) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(sanitize_data(payload), ensure_ascii=False) + "\n")


def console_tee(console_log_path: Path) -> TeeStream:
    file_handle = console_log_path.open("a", encoding="utf-8")
    return TeeStream(sys.stdout, file_handle)
