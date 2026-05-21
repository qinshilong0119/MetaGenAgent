from __future__ import annotations

from metagen.config.schema import AppConfig

from .base import ResolvedProvider
from .mock_provider import resolve_mock_provider
from .openai_compatible import resolve_openai_compatible_provider


def resolve_providers(app_config: AppConfig) -> dict[str, ResolvedProvider]:
    resolved: dict[str, ResolvedProvider] = {}
    for name, provider_config in app_config.providers.items():
        if provider_config.type == "openai_compatible":
            resolved[name] = resolve_openai_compatible_provider(name, provider_config)
        elif provider_config.type == "mock":
            resolved[name] = resolve_mock_provider(name, provider_config)
        else:
            raise ValueError(f"Unsupported provider type: {provider_config.type}")
    return resolved
