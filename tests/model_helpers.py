from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable


DEFAULT_OPERATIONS = ("iwv", "opacity", "meteo", "rain", "tsys")


def create_model(
    data_dir: Path,
    model: str,
    *,
    label: str | None = None,
    operations: Iterable[str] = DEFAULT_OPERATIONS,
) -> Path:
    model_directory = data_dir / model
    (model_directory / "data" / "mdata").mkdir(parents=True)
    manifest = {
        "model": model,
        "label": label or model.upper(),
        "operations": list(operations),
    }
    (model_directory / "model.json").write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )
    return model_directory
