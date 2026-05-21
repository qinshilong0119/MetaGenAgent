from __future__ import annotations

import json
import traceback
from dataclasses import dataclass
from pathlib import Path

from .logging import sanitize_data


@dataclass
class ErrorWriter:
    base_dir: Path

    def write(self, exc: Exception, metadata: dict | None = None) -> None:
        self.base_dir.mkdir(parents=True, exist_ok=True)
        error_payload = sanitize_data(
            {
                "error_type": exc.__class__.__name__,
                "message": str(exc),
                "metadata": metadata or {},
            }
        )
        (self.base_dir / "error.json").write_text(
            json.dumps(error_payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        (self.base_dir / "stacktrace.txt").write_text(
            sanitize_data(traceback.format_exc()),
            encoding="utf-8",
        )

