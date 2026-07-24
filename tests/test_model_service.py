from __future__ import annotations

import json

import pytest

from app import config as app_config
from app.services.model_service import (
    ModelManifestError,
    list_available_models,
    load_model_configuration,
)
from tests.model_helpers import create_model


def test_list_available_models_returns_sorted_valid_manifests(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)
    create_model(tmp_path, "wrf", label="WRF")
    create_model(
        tmp_path,
        "gfs",
        label="GFS 0.25",
        operations=("iwv", "opacity", "meteo", "tsys"),
    )
    (tmp_path / "missing-manifest" / "data" / "mdata").mkdir(parents=True)
    create_model(tmp_path, "WRF")

    assert [
        configuration.to_dict()
        for configuration in list_available_models()
    ] == [
        {
            "id": "gfs",
            "label": "GFS 0.25",
            "operations": ["iwv", "opacity", "meteo", "tsys"],
        },
        {
            "id": "wrf",
            "label": "WRF",
            "operations": ["iwv", "opacity", "meteo", "rain", "tsys"],
        },
    ]


def test_list_available_models_returns_empty_for_missing_data_root(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path / "missing")

    assert list_available_models() == []


def test_manifest_model_must_match_directory(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)
    model_directory = create_model(tmp_path, "gfs")
    manifest_path = model_directory / "model.json"
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    payload["model"] = "wrf"
    manifest_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ModelManifestError, match="directory name"):
        load_model_configuration("gfs")


def test_manifest_rejects_unknown_operations(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)
    create_model(tmp_path, "gfs", operations=("iwv", "unknown"))

    with pytest.raises(ModelManifestError, match="unknown operation"):
        load_model_configuration("gfs")


def test_manifest_allows_no_user_operations(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)
    create_model(tmp_path, "empty", operations=())

    configuration = load_model_configuration("empty")

    assert configuration.operations == ()
    assert configuration.supports("data") is True
    assert configuration.supports("iwv") is False
