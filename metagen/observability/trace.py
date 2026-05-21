from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .logging import sanitize_data


@dataclass
class TraceLogger:
    path: Path
    trace: dict = field(default_factory=dict)

    def set_runtime_trace(self, payload: dict) -> None:
        self.trace["runtime"] = sanitize_data(payload)

    def capture_orchestrator(self, orchestrator) -> None:
        self.trace["workflow"] = sanitize_data(
            {
                "plan": orchestrator.current_plan,
                "reflections": orchestrator.reflections,
                "reasoning_trace": orchestrator.reasoning_trace,
                "execution_log": orchestrator.execution_log,
            }
        )

    def add_section(self, name: str, payload: dict) -> None:
        self.trace[name] = sanitize_data(payload)

    def save(self) -> None:
        self.path.write_text(
            json.dumps(self.trace, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
