#!/usr/bin/env python3
"""Fail when an App drops an option that main already released, without a migration.

Users keep released options in their Supervisor storage. An option that disappears
from config.yaml silently falls back to its default after the update, so its old
name must still appear quoted in the App's start scripts (*.py or *.sh), where
the migration reads it. Compares every */config.yaml with origin/main.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import yaml


def option_paths(schema: object, prefix: str = "") -> set[str]:
    if isinstance(schema, list):
        return option_paths(schema[0], prefix) if schema else set()
    if not isinstance(schema, dict):
        return set()
    paths = set()
    for key, value in schema.items():
        path = f"{prefix}{key}"
        paths.add(path)
        paths |= option_paths(value, f"{path}.")
    return paths


def released_schema(config: Path) -> dict | None:
    shown = subprocess.run(("git", "show", f"origin/main:{config.as_posix()}"),
                           capture_output=True, text=True, check=False)
    if shown.returncode:
        return None  # the App is not on main yet
    return (yaml.safe_load(shown.stdout) or {}).get("schema") or {}


def unmigrated(app: Path, released: dict, current: dict) -> list[str]:
    scripts = " ".join(path.read_text(encoding="utf-8", errors="ignore")
                       for path in app.rglob("*") if path.suffix in (".py", ".sh")
                       and "tests" not in path.relative_to(app).parts)
    removed = option_paths(released) - option_paths(current)
    # The old name must appear as a quoted string, as the migration reads it.
    return sorted(path for path in removed
                  if not re.search(rf"""["']{re.escape(path.rsplit(".", 1)[-1])}["']""", scripts))


def main() -> None:
    failures = []
    for config in sorted(Path(".").glob("*/config.yaml")):
        released = released_schema(config)
        if released is None:
            continue
        current = (yaml.safe_load(config.read_text(encoding="utf-8")) or {}).get("schema") or {}
        failures += [f"{config.parent}: {path}"
                     for path in unmigrated(config.parent, released, current)]
    for failure in failures:
        print(f"Released option removed without a migration: {failure}", file=sys.stderr)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
