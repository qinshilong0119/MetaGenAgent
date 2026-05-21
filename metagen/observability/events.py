from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .logging import dump_json_line


@dataclass
class EventWriter:
    path: Path
    run_id: str
    _step_counter: int = 0

    def next_step_id(self, prefix: str = "step") -> str:
        self._step_counter += 1
        return f"{prefix}_{self._step_counter:04d}"

    def emit(
        self,
        event_type: str,
        *,
        step_id: str | None = None,
        parent_step_id: str | None = None,
        status: str | None = None,
        duration_ms: int | None = None,
        metadata: dict[str, Any] | None = None,
        **payload,
    ) -> None:
        dump_json_line(
            self.path,
            {
                "timestamp": datetime.now().isoformat(),
                "run_id": self.run_id,
                "step_id": step_id,
                "parent_step_id": parent_step_id,
                "event_type": event_type,
                "status": status,
                "duration_ms": duration_ms,
                "metadata": metadata or {},
                **payload,
            },
        )
