"""Resolve and load model-specific atmospheric data files."""

from __future__ import annotations

from pathlib import Path

from app import config as app_config
from app.domain.exceptions import OperationExecutionError
from app.integrations.octave_mdata_reader import MData, read_mdata_file


_COMMON_REQUIRED_FIELDS = frozenset({"nh", "step", "model", "date"})
_PROFILE_REQUIRED_FIELDS = _COMMON_REQUIRED_FIELDS | {"nl"}
_OPERATION_REQUIRED_FIELDS = {
    "iwv": _PROFILE_REQUIRED_FIELDS
    | {"prs", "tmp", "hgt", "rh", "dpt", "clwmr"},
    "meteo": _PROFILE_REQUIRED_FIELDS
    | {"prs", "tmp", "rh", "dpt", "uwind", "vwind"},
    "opacity": _PROFILE_REQUIRED_FIELDS
    | {"isok", "prs", "tmp", "hgt", "rh", "clwmr"},
    "rain": _COMMON_REQUIRED_FIELDS | {"crain"},
    "tsys": _PROFILE_REQUIRED_FIELDS
    | {"isok", "prs", "tmp", "hgt", "rh", "clwmr"},
}


def resolve_mdata_directory(model: str) -> Path:
    """Return the mdata directory for a normalized model identifier."""
    return app_config.DATA_DIR / model / "data" / "mdata"


def resolve_mdata_file(model: str, timestamp: str) -> Path:
    """Return the expected data file path for a model and timestamp."""
    return resolve_mdata_directory(model) / f"{timestamp}.dat"


def load_mdata(model: str, timestamp: str, *, operation_name: str) -> MData:
    """Load a data file and verify that its declared model is consistent."""
    data_path = resolve_mdata_file(model, timestamp)
    if not data_path.is_file():
        raise OperationExecutionError(
            "Data file not found: {path}".format(path=data_path),
            code="DATA_FILE_NOT_FOUND",
        )

    try:
        required_fields = _OPERATION_REQUIRED_FIELDS[operation_name]
    except KeyError as exc:
        raise OperationExecutionError(
            "No mdata field requirements are defined for operation "
            f"{operation_name!r}.",
            code="OPERATION_CONFIGURATION_ERROR",
        ) from exc

    mdata = read_mdata_file(
        data_path,
        required_fields=required_fields,
        operation_name=operation_name,
    )
    _validate_declared_model(requested_model=model, declared_model=mdata.model)
    return mdata


def _validate_declared_model(*, requested_model: str, declared_model: str) -> None:
    normalized_requested = requested_model.strip().lower()
    normalized_declared = declared_model.strip().lower()

    if not normalized_declared.startswith(normalized_requested):
        raise OperationExecutionError(
            "Requested model {requested!r} does not match data file model {declared!r}.".format(
                requested=requested_model,
                declared=declared_model,
            ),
            code="MODEL_MISMATCH",
        )
