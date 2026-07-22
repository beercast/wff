from __future__ import annotations

from app import config as app_config
from app.operations.handlers.data_catalog import list_data_files


def _create_data_file(tmp_path, model: str, timestamp: str) -> None:
    data_file = tmp_path / model / "data" / "mdata" / f"{timestamp}.dat"
    data_file.parent.mkdir(parents=True, exist_ok=True)
    data_file.touch()


def test_data_catalog_lists_only_selected_model(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)
    _create_data_file(tmp_path, "wrf", "2026011500")
    _create_data_file(tmp_path, "gfs", "2026011600")

    result = list_data_files(model="gfs")

    assert result["model"] == "gfs"
    assert result["mdata_dir"] == str(tmp_path / "gfs" / "data" / "mdata")
    assert [item["timestamp"] for item in result["files"]] == ["2026011600"]
