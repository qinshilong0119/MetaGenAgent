from __future__ import annotations

from metagen.config.schema import ProviderConfig

from .base import ResolvedProvider


def resolve_mock_provider(name: str, config: ProviderConfig) -> ResolvedProvider:
    return ResolvedProvider(
        name=name,
        type=config.type,
        model=config.model,
        base_url="mock://local",
        api_key="",
        mock_responses=config.mock_responses,
    )
