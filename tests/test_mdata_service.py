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


def test_resolve_mdata_file_uses_model_directory(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)

    assert mdata_service.resolve_mdata_file("gfs", TIMESTAMP) == (
        tmp_path / "gfs" / "data" / "mdata" / f"{TIMESTAMP}.dat"
    )


def test_load_mdata_accepts_matching_header(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)
    _create_data_file(tmp_path, "wrf")
    decoded = SimpleNamespace(model="WRF(GFS) V4.2")
    monkeypatch.setattr(
        mdata_service,
        "read_mdata_file",
        lambda path, **kwargs: decoded,
    )

    assert (
        mdata_service.load_mdata(
            "wrf",
            TIMESTAMP,
            operation_name="iwv",
        )
        is decoded
    )


def test_load_mdata_accepts_gfs_version_suffix(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)
    _create_data_file(tmp_path, "gfs")
    decoded = SimpleNamespace(model="GFS_0p25")
    monkeypatch.setattr(
        mdata_service,
        "read_mdata_file",
        lambda path, **kwargs: decoded,
    )

    assert (
        mdata_service.load_mdata(
            "gfs",
            TIMESTAMP,
            operation_name="iwv",
        )
        is decoded
    )


def test_load_mdata_rejects_different_model(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)
    _create_data_file(tmp_path, "gfs")
    decoded = SimpleNamespace(model="WRF(GFS) V4.2")
    monkeypatch.setattr(
        mdata_service,
        "read_mdata_file",
        lambda path, **kwargs: decoded,
    )

    with pytest.raises(OperationExecutionError) as exc_info:
        mdata_service.load_mdata(
            "gfs",
            TIMESTAMP,
            operation_name="iwv",
        )

    assert exc_info.value.code == "MODEL_MISMATCH"


def test_header_comparison_rejects_transposed_model_name() -> None:
    with pytest.raises(OperationExecutionError) as exc_info:
        mdata_service._validate_declared_model(
            requested_model="gsf",
            declared_model="GFS_0p25",
        )

    assert exc_info.value.code == "MODEL_MISMATCH"


def test_iwv_does_not_require_crain(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)
    _create_data_file(tmp_path, "gfs")
    decoded = SimpleNamespace(model="GFS_0p25")
    captured: dict[str, object] = {}

    def fake_reader(path, **kwargs):
        captured.update(kwargs)
        return decoded

    monkeypatch.setattr(mdata_service, "read_mdata_file", fake_reader)

    mdata_service.load_mdata(
        "gfs",
        TIMESTAMP,
        operation_name="iwv",
    )

    assert "crain" not in captured["required_fields"]


def test_rain_requires_crain(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)
    _create_data_file(tmp_path, "wrf")
    decoded = SimpleNamespace(model="WRF V4.2")
    captured: dict[str, object] = {}

    def fake_reader(path, **kwargs):
        captured.update(kwargs)
        return decoded

    monkeypatch.setattr(mdata_service, "read_mdata_file", fake_reader)

    mdata_service.load_mdata(
        "wrf",
        TIMESTAMP,
        operation_name="rain",
    )

    assert "crain" in captured["required_fields"]


def test_load_mdata_reports_missing_file(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)

    with pytest.raises(OperationExecutionError) as exc_info:
        mdata_service.load_mdata(
            "wrf",
            TIMESTAMP,
            operation_name="iwv",
        )

    assert exc_info.value.code == "DATA_FILE_NOT_FOUND"
