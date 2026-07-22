"""Resolve and load model-specific atmospheric data files."""

from __future__ import annotations

from pathlib import Path
import re

from app import config as app_config
from app.domain.exceptions import OperationExecutionError
from app.integrations.octave_mdata_reader import MData, read_mdata_file


_MODEL_IDENTIFIER_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]*")
_MODEL_DIRECTORY_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def list_available_models() -> list[str]:
    """Return model directories that contain an mdata catalog."""
    if not app_config.DATA_DIR.is_dir():
        return []

    return sorted(
        entry.name
        for entry in app_config.DATA_DIR.iterdir()
        if entry.is_dir()
        and _MODEL_DIRECTORY_PATTERN.fullmatch(entry.name)
        and (entry / "data" / "mdata").is_dir()
    )


def resolve_mdata_directory(model: str) -> Path:
    """Return the mdata directory for a normalized model identifier."""
    return app_config.DATA_DIR / model / "data" / "mdata"


def resolve_mdata_file(model: str, timestamp: str) -> Path:
    """Return the expected data file path for a model and timestamp."""
    return resolve_mdata_directory(model) / f"{timestamp}.dat"


def load_mdata(model: str, timestamp: str) -> MData:
    """Load a data file and verify that its declared model is consistent."""
    data_path = resolve_mdata_file(model, timestamp)
    if not data_path.is_file():
        raise OperationExecutionError(
            "Data file not found: {path}".format(path=data_path),
            code="DATA_FILE_NOT_FOUND",
        )

    mdata = read_mdata_file(data_path)
    _validate_declared_model(requested_model=model, declared_model=mdata.model)
    return mdata


def _validate_declared_model(*, requested_model: str, declared_model: str) -> None:
    normalized_declared = declared_model.strip().lower()
    match = _MODEL_IDENTIFIER_PATTERN.match(normalized_declared)
    declared_identifier = match.group(0) if match is not None else ""

    if declared_identifier != requested_model:
        raise OperationExecutionError(
            "Requested model {requested!r} does not match data file model {declared!r}.".format(
                requested=requested_model,
                declared=declared_model,
            ),
            code="MODEL_MISMATCH",
        )
