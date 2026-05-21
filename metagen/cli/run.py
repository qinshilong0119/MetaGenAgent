from __future__ import annotations

from metagen.config.loader import load_config
from metagen.observability.logging import sanitize_string
from metagen.runtime.registry import RuntimeRegistry
from metagen.runtime.runner import RuntimeRunner


def build_default_registry() -> RuntimeRegistry:
    from examples.mock_demo.registry import register_workflows as register_mock_workflows
    from examples.metasurface_cst.registry import register_workflows

    registry = RuntimeRegistry()
    register_mock_workflows(registry)
    register_workflows(registry)
    return registry


def run_command(args) -> int:
    app_config = load_config(
        args.config,
        input_override=args.input,
        output_dir_override=args.output_dir,
    )
    runner = RuntimeRunner(registry=build_default_registry())
    result = runner.run(app_config)
    print(f"run_id={result.run_id}")
    print(f"run_dir={result.run_dir}")
    if result.error:
        print(f"error={sanitize_string(result.error)}")
    return 0 if result.success else 1
