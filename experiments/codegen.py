"""Experiment code generation.

The generated driver is a thin, vetted program rendered from a fixed template
and parameterized by a registered specification. It is static-validated and
executed only inside the sandbox. No free-form model output is executed.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from research.artifacts import stable_json_hash

DRIVER_TEMPLATE = '''#!/usr/bin/env python
"""NEXUS LAB generated experiment driver.

Spec name: {spec_name}
Spec hash: {spec_hash}
Generated at: {generated_at}

This file was generated from a registered experiment specification.
It is executed inside the sandbox and writes results.json next to itself.
"""

import json
from pathlib import Path

from experiments.runner import execute_spec


def main() -> None:
    here = Path(__file__).resolve().parent
    spec = json.loads((here / "spec.json").read_text(encoding="utf-8"))
    result = execute_spec(spec, workdir=here)
    (here / "results.json").write_text(
        json.dumps(result, indent=2, sort_keys=True, default=str), encoding="utf-8"
    )
    completed = result["summary"]["completed"]
    failed = result["summary"]["failed"]
    print(f"EXPERIMENT_BATCH_COMPLETE completed={{completed}} failed={{failed}}")


if __name__ == "__main__":
    main()
'''


def spec_hash(spec: dict[str, Any]) -> str:
    payload = {k: v for k, v in spec.items() if k != "spec_hash"}
    return stable_json_hash(payload)


def generate_driver(spec: dict[str, Any]) -> tuple[str, str]:
    """Return (source_code, spec_hash)."""
    digest = spec_hash(spec)
    source = DRIVER_TEMPLATE.format(
        spec_name=spec.get("name", "unnamed"),
        spec_hash=digest,
        generated_at=datetime.now(UTC).isoformat(),
    )
    return source, digest
