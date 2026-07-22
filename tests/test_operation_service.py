from __future__ import annotations

import pytest

from app.domain.exceptions import InvalidParametersError, UnknownOperationError
from app.services.operation_service import (
    check_operation_exists,
    validate_and_normalize_parameters,
)


def test_default_model_is_added_to_atmospheric_operation() -> None:
    parameters = validate_and_normalize_parameters(
        "iwv",
        {"date": "2026011500", "hour": 1},
    )

    assert parameters["model"] == "wrf"


def test_default_model_is_added_to_data_operation() -> None:
    parameters = validate_and_normalize_parameters("data", {})

    assert parameters["model"] == "wrf"


def test_model_is_normalized_to_lowercase() -> None:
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


def test_prefixed_date_is_rejected() -> None:
    with pytest.raises(InvalidParametersError):
        validate_and_normalize_parameters(
            "iwv",
            {"date": "A2026011500", "hour": 1},
        )


def test_legacy_operation_is_not_available() -> None:
    with pytest.raises(UnknownOperationError):
        check_operation_exists("legacy_iwv")
