from __future__ import annotations

from types import SimpleNamespace

import pytest

from app import config as app_config
from app.domain.exceptions import OperationExecutionError
from app.services import mdata_service


TIMESTAMP = "2026011500"


def _create_data_file(tmp_path, model: str):
    data_file = tmp_path / model / "data" / "mdata" / f"{TIMESTAMP}.dat"
    data_file.parent.mkdir(parents=True)
    data_file.touch()
    return data_file


def _create_model_directory(tmp_path, model: str):
    model_directory = tmp_path / model / "data" / "mdata"
    model_directory.mkdir(parents=True)
    return model_directory


def test_list_available_models_returns_sorted_valid_directories(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)
    _create_model_directory(tmp_path, "wrf")
    _create_model_directory(tmp_path, "gfs")
    _create_model_directory(tmp_path, "model-v2")
    _create_model_directory(tmp_path, "WRF")
    (tmp_path / "incomplete").mkdir()
    (tmp_path / "not-a-directory").touch()

    assert mdata_service.list_available_models() == ["gfs", "model-v2", "wrf"]


def test_list_available_models_returns_empty_for_missing_data_root(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path / "missing")

    assert mdata_service.list_available_models() == []


def test_resolve_mdata_file_uses_model_directory(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)

    assert mdata_service.resolve_mdata_file("gfs", TIMESTAMP) == (
        tmp_path / "gfs" / "data" / "mdata" / f"{TIMESTAMP}.dat"
    )


def test_load_mdata_accepts_matching_header(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)
    _create_data_file(tmp_path, "wrf")
    decoded = SimpleNamespace(model="WRF(GFS) V4.2")
    monkeypatch.setattr(mdata_service, "read_mdata_file", lambda path: decoded)

    assert mdata_service.load_mdata("wrf", TIMESTAMP) is decoded


def test_load_mdata_rejects_different_model(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)
    _create_data_file(tmp_path, "gfs")
    decoded = SimpleNamespace(model="WRF(GFS) V4.2")
    monkeypatch.setattr(mdata_service, "read_mdata_file", lambda path: decoded)

    with pytest.raises(OperationExecutionError) as exc_info:
        mdata_service.load_mdata("gfs", TIMESTAMP)

    assert exc_info.value.code == "MODEL_MISMATCH"


def test_header_comparison_does_not_accept_partial_identifier() -> None:
    with pytest.raises(OperationExecutionError) as exc_info:
        mdata_service._validate_declared_model(
            requested_model="wr",
            declared_model="WRF(GFS) V4.2",
        )

    assert exc_info.value.code == "MODEL_MISMATCH"


def test_load_mdata_reports_missing_file(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)

    with pytest.raises(OperationExecutionError) as exc_info:
        mdata_service.load_mdata("wrf", TIMESTAMP)

    assert exc_info.value.code == "DATA_FILE_NOT_FOUND"
