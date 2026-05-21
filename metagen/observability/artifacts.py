from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .logging import sanitize_data


@dataclass
class ArtifactManager:
    base_dir: Path

    def ensure(self) -> None:
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def create_subdir(self, name: str) -> Path:
        path = self.base_dir / name
        path.mkdir(parents=True, exist_ok=True)
        return path

    def write_json(self, relative_path: str, payload: dict) -> Path:
        path = self.base_dir / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(sanitize_data(payload), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return path

