from __future__ import annotations

import argparse

from .run import run_command


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="MetaGen minimal runtime CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Run one workflow from a YAML config file")
    run_parser.add_argument("-c", "--config", required=True, help="Path to YAML config")
    run_parser.add_argument("--input", help="Override task.input.path")
    run_parser.add_argument("--output-dir", help="Override run.output_dir")
    run_parser.set_defaults(handler=run_command)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.handler(args)

