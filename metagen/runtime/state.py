from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from metagen.observability.logging import sanitize_data


@dataclass
class RuntimeState:
    base_dir: Path
    counter: int = 0
    snapshots: list[Path] = field(default_factory=list)

    def save_snapshot(self, name: str, payload: dict) -> Path:
        self.counter += 1
        path = self.base_dir / f"snapshot_{self.counter:03d}_{name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(sanitize_data(payload), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        self.snapshots.append(path)
        return path

