from __future__ import annotations

import pytest

from app import config as app_config
from app.domain.exceptions import (
    InvalidParametersError,
    ModelNotAvailableError,
    OperationNotSupportedForModelError,
    UnknownOperationError,
)
from app.services.operation_service import (
    check_operation_exists,
    validate_and_normalize_parameters,
)
from tests.model_helpers import create_model


def _configure_models(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)
    create_model(tmp_path, "wrf")
    create_model(
        tmp_path,
        "gfs",
        operations=("iwv", "opacity", "meteo", "tsys"),
    )


def test_default_model_is_added_to_atmospheric_operation(
    monkeypatch, tmp_path
) -> None:
    _configure_models(monkeypatch, tmp_path)
    parameters = validate_and_normalize_parameters(
        "iwv",
        {"date": "2026011500", "hour": 1},
    )

    assert parameters["model"] == "wrf"


def test_default_model_is_added_to_data_operation(monkeypatch, tmp_path) -> None:
    _configure_models(monkeypatch, tmp_path)
    parameters = validate_and_normalize_parameters("data", {})

    assert parameters["model"] == "wrf"


def test_model_is_normalized_to_lowercase(monkeypatch, tmp_path) -> None:
    _configure_models(monkeypatch, tmp_path)
    parameters = validate_and_normalize_parameters(
        "meteo",
        {"date": "2026011500", "hour": 1, "model": " GFS "},
    )

    assert parameters["model"] == "gfs"


@pytest.mark.parametrize("model", ["../gfs", "/gfs", "gfs/data", "gfs model"])
def test_unsafe_model_is_rejected(model: str) -> None:
    with pytest.raises(InvalidParametersError):
        validate_and_normalize_parameters(
            "rain",
            {"date": "2026011500", "hour": 1, "model": model},
        )


def test_prefixed_date_is_rejected(monkeypatch, tmp_path) -> None:
    _configure_models(monkeypatch, tmp_path)
    with pytest.raises(InvalidParametersError):
        validate_and_normalize_parameters(
            "iwv",
            {"date": "A2026011500", "hour": 1},
        )


def test_legacy_operation_is_not_available() -> None:
    with pytest.raises(UnknownOperationError):
        check_operation_exists("legacy_iwv")


def test_unsupported_operation_is_rejected_for_model(
    monkeypatch, tmp_path
) -> None:
    _configure_models(monkeypatch, tmp_path)

    with pytest.raises(OperationNotSupportedForModelError) as exc_info:
        validate_and_normalize_parameters(
            "rain",
            {"date": "2026072200", "hour": 1, "model": "gfs"},
        )

    assert str(exc_info.value) == (
        "Operation 'rain' is not supported by model 'gfs'."
    )


def test_model_without_manifest_is_rejected(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)
    (tmp_path / "gfs" / "data" / "mdata").mkdir(parents=True)

    with pytest.raises(ModelNotAvailableError):
        validate_and_normalize_parameters(
            "iwv",
            {"date": "2026072200", "hour": 1, "model": "gfs"},
        )
