from __future__ import annotations

import pytest

from app.domain.exceptions import OperationExecutionError
from app.integrations import octave_mdata_reader
from app.services.mdata_service import _OPERATION_REQUIRED_FIELDS


def _decoded_gfs_data() -> dict[str, object]:
    matrix = [[1.0, 2.0]]
    return {
        "isok": 1.0,
        "nl": 1.0,
        "nh": 2.0,
        "step": 3.0,
        "model": "GFS_0p25",
        "version": 1.0,
        "site": "test",
        "prs": matrix,
        "tmp": matrix,
        "hgt": matrix,
        "rh": matrix,
        "dpt": matrix,
        "uwind": matrix,
        "vwind": matrix,
        "clwmr": matrix,
        "date": "2026-07-22_00:00:00",
    }


def test_iwv_reader_accepts_file_without_crain(monkeypatch, tmp_path) -> None:
    data_file = tmp_path / "2026072200.dat"
    data_file.touch()
    monkeypatch.setattr(
        octave_mdata_reader._OctaveBinaryReader,
        "read_file",
        lambda self: _decoded_gfs_data(),
    )

    mdata = octave_mdata_reader.read_mdata_file(
        data_file,
        required_fields=_OPERATION_REQUIRED_FIELDS["iwv"],
        operation_name="iwv",
    )

    assert mdata.model == "GFS_0p25"
    assert mdata.crain == []


def test_rain_reader_reports_missing_crain(monkeypatch, tmp_path) -> None:
    data_file = tmp_path / "2026072200.dat"
    data_file.touch()
    monkeypatch.setattr(
        octave_mdata_reader._OctaveBinaryReader,
        "read_file",
        lambda self: _decoded_gfs_data(),
    )

    with pytest.raises(OperationExecutionError) as exc_info:
        octave_mdata_reader.read_mdata_file(
            data_file,
            required_fields=_OPERATION_REQUIRED_FIELDS["rain"],
            operation_name="rain",
        )

    assert exc_info.value.code == "DATA_FIELDS_MISSING"
    assert str(exc_info.value) == (
        "Data file is missing field(s) required by operation 'rain': crain."
    )
