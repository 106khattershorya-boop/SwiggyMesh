"""Export the OpenAPI spec to ``contract/openapi.yaml``.

Run from the repo root::

    python -m app.tools.dump_openapi --out ../contract/openapi.yaml

The contract is the single source of truth for both devs: Dev A edits the
Pydantic models in ``app/models/schemas.py``, re-runs this command, and
commits the regenerated ``openapi.yaml`` alongside the model change. Dev B
reads the YAML (or the live ``/openapi.json``) to generate API clients.

Run this whenever a schema field changes, and announce the change in the
team chat the same hour (build plan §8).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

from app.main import app


def dump(output: Path) -> int:
    schema = app.openapi()
    output.parent.mkdir(parents=True, exist_ok=True)
    # round-trip through json so yaml emits clean scalars (datetimes, enums)
    yaml_safe = json.loads(json.dumps(schema, default=str))
    output.write_text(
        yaml.safe_dump(yaml_safe, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    print(f"wrote {output} ({output.stat().st_size} bytes)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Dump the OpenAPI spec to YAML.")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("../contract/openapi.yaml"),
        help="Output path (default: ../contract/openapi.yaml, relative to backend/)",
    )
    args = parser.parse_args(argv)
    return dump(args.out)


if __name__ == "__main__":
    sys.exit(main())
