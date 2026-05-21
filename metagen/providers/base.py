from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ResolvedProvider:
    name: str
    type: str
    model: str
    base_url: str
    api_key: str
    mock_responses: dict[str, str] = field(default_factory=dict)

    def sanitized(self) -> dict:
        return {
            "name": self.name,
            "type": self.type,
            "model": self.model,
            "base_url": self.base_url,
            "api_key": "***",
            "mock_responses": list(self.mock_responses.keys()),
        }
