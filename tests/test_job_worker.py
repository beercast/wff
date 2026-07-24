from __future__ import annotations

import pytest

from app import config as app_config
from app.domain.exceptions import OperationExecutionError
from app.workers.job_worker import JobWorker
from tests.model_helpers import create_model


def test_worker_rechecks_model_capability(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)
    create_model(
        tmp_path,
        "gfs",
        operations=("iwv", "opacity", "meteo", "tsys"),
    )

    with pytest.raises(OperationExecutionError) as exc_info:
        JobWorker._validate_model_capability(
            operation="rain",
            validated_parameters={"model": "gfs"},
        )

    assert exc_info.value.code == "OPERATION_NOT_SUPPORTED_FOR_MODEL"
