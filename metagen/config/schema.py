from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class RetryPolicy:
    max_attempts: int = 2
    backoff_seconds: int = 2


@dataclass
class ArtifactPolicy:
    save_intermediate: bool = True
    save_final_only: bool = False


@dataclass
class RunConfig:
    workflow: str
    mode: str = "real"
    log_level: str = "INFO"
    output_dir: str = "./runs"
    retry: RetryPolicy = field(default_factory=RetryPolicy)
    artifacts: ArtifactPolicy = field(default_factory=ArtifactPolicy)


@dataclass
class TaskInputConfig:
    path: str


@dataclass
class TaskOutputConfig:
    name: str = "metagen-run"


@dataclass
class TaskConfig:
    input: TaskInputConfig
    output: TaskOutputConfig = field(default_factory=TaskOutputConfig)


@dataclass
class ProviderConfig:
    type: str
    model: str
    base_url_env: str = ""
    api_key_env: str = ""
    mock_responses: dict[str, str] = field(default_factory=dict)


@dataclass
class AppConfig:
    run: RunConfig
    task: TaskConfig
    provider_refs: dict[str, str]
    providers: dict[str, ProviderConfig]

    def to_dict(self) -> dict:
        return asdict(self)
