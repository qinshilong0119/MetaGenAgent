from __future__ import annotations

from pathlib import Path

import yaml

from .env import load_dotenv_if_present
from .schema import (
    AppConfig,
    ArtifactPolicy,
    ProviderConfig,
    RetryPolicy,
    RunConfig,
    TaskConfig,
    TaskInputConfig,
    TaskOutputConfig,
)


def load_config(
    path: str,
    input_override: str | None = None,
    output_dir_override: str | None = None,
) -> AppConfig:
    config_path = Path(path).resolve()
    load_dotenv_if_present(config_path.parent / ".env")

    raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}

    run_raw = raw.get("run", {})
    task_raw = raw.get("task", {})
    provider_refs = raw.get("provider_refs", {})
    providers_raw = raw.get("providers", {})

    if input_override:
        task_raw.setdefault("input", {})
        task_raw["input"]["path"] = input_override
    if output_dir_override:
        run_raw["output_dir"] = output_dir_override

    run = RunConfig(
        workflow=run_raw["workflow"],
        mode=run_raw.get("mode", "real"),
        log_level=run_raw.get("log_level", "INFO").upper(),
        output_dir=run_raw.get("output_dir", "./runs"),
        retry=RetryPolicy(**run_raw.get("retry", {})),
        artifacts=ArtifactPolicy(**run_raw.get("artifacts", {})),
    )
    task = TaskConfig(
        input=TaskInputConfig(path=task_raw["input"]["path"]),
        output=TaskOutputConfig(name=task_raw.get("output", {}).get("name", "metagen-run")),
    )

    providers = {
        name: ProviderConfig(**provider_raw)
        for name, provider_raw in providers_raw.items()
    }

    return AppConfig(
        run=run,
        task=task,
        provider_refs=provider_refs,
        providers=providers,
    )
