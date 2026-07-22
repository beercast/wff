from __future__ import annotations

from app import config as app_config
from app import create_app


def _create_test_app(monkeypatch, tmp_path):
    monkeypatch.setattr(app_config, "JOB_STORAGE_DIR", tmp_path / "jobs")
    monkeypatch.setattr(app_config, "PLOT_STORAGE_DIR", tmp_path / "plots")
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path / "data")
    return create_app()


def test_native_command_catalog_is_available(monkeypatch, tmp_path) -> None:
    app = _create_test_app(monkeypatch, tmp_path)
    client = app.test_client()

    response = client.get("/commands")

    assert response.status_code == 200
    assert [item["name"] for item in response.get_json()["commands"]] == [
        "iwv",
        "opacity",
        "meteo",
        "rain",
        "tsys",
    ]


def test_model_catalog_lists_valid_model_directories(monkeypatch, tmp_path) -> None:
    data_dir = tmp_path / "data"
    (data_dir / "wrf" / "data" / "mdata").mkdir(parents=True)
    (data_dir / "gfs" / "data" / "mdata").mkdir(parents=True)
    (data_dir / "incomplete").mkdir()
    app = _create_test_app(monkeypatch, tmp_path)
    client = app.test_client()

    response = client.get("/models")

    assert response.status_code == 200
    assert response.get_json() == {
        "default_model": "wrf",
        "models": ["gfs", "wrf"],
    }


def test_legacy_endpoints_are_removed(monkeypatch, tmp_path) -> None:
    app = _create_test_app(monkeypatch, tmp_path)
    client = app.test_client()

    assert client.get("/legacy/commands").status_code == 404
    assert client.post("/legacy/command", data="iwv,2026011500,1").status_code == 404


def test_ui_contains_model_selector_and_no_legacy_controls(monkeypatch, tmp_path) -> None:
    app = _create_test_app(monkeypatch, tmp_path)
    client = app.test_client()

    response = client.get("/ui")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert '<select id="data-model"' in html
    assert '<input id="data-model"' not in html
    assert 'fetch("/models")' in html
    assert "Legacy Octave" not in html
