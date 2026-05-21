from __future__ import annotations

import os

from metagen.config.schema import ProviderConfig

from .base import ResolvedProvider


def resolve_openai_compatible_provider(name: str, config: ProviderConfig) -> ResolvedProvider:
    return ResolvedProvider(
        name=name,
        type=config.type,
        model=config.model,
        base_url=os.environ.get(config.base_url_env, ""),
        api_key=os.environ.get(config.api_key_env, ""),
        mock_responses=config.mock_responses,
    )
