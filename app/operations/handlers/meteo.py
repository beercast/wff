"""Native Python implementation of the meteo operation."""

from __future__ import annotations

from math import floor
from typing import Any

from app.domain.exceptions import OperationExecutionError
from app.integrations.octave_mdata_reader import MData
from app.services.mdata_service import load_mdata

OUTPUT_DECIMALS = 6
MJD_DECIMALS = 3


def handle(params: dict[str, Any]) -> dict[str, Any]:
    mdata = load_mdata(
        params["model"],
        params["date"],
        operation_name="meteo",
    )
    hour = int(params["hour"])

    if hour == 0:
        return {
            "result": _build_series_result(data_timestamp=params["date"], mdata=mdata),
            "plot_bytes": None,
        }

    if hour < 1 or hour > mdata.nh:
        raise OperationExecutionError(
            "Requested hour is outside the available data range.",
            code="DATA_HOUR_OUT_OF_RANGE",
        )

    return {
        "result": _build_single_result(mdata=mdata, epoch_index=hour - 1),
        "plot_bytes": None,
    }


def _build_single_result(*, mdata: MData, epoch_index: int) -> dict[str, float]:
    return {
        "temperature_k": _round_float(mdata.tmp[0][epoch_index]),
        "dew_point_k": _round_float(mdata.dpt[0][epoch_index]),
        "relative_humidity_pct": _round_float(mdata.rh[0][epoch_index]),
        "pressure_hpa": _round_float(mdata.prs[0][epoch_index]),
        "u_wind_mps": _round_float(mdata.uwind[0][epoch_index]),
        "v_wind_mps": _round_float(mdata.vwind[0][epoch_index]),
    }


def _build_series_result(*, data_timestamp: str, mdata: MData) -> dict[str, Any]:
    year = int(data_timestamp[0:4])
    month = int(data_timestamp[4:6])
    day = int(data_timestamp[6:8])
    model_hour = int(mdata.date[11:13])
    mjd = _mjd(year, month, day, model_hour, 0, 0)
    step_days = mdata.step / 24.0

    series = []
    for index in range(mdata.nh):
        row = _build_single_result(mdata=mdata, epoch_index=index)
        row = {
            "index": index + 1,
            "mjd": _round_mjd(mjd),
            **row,
        }
        series.append(row)
        mjd += step_days

    return {
        "metadata": {"epoch": int(data_timestamp)},
        "series": series,
    }


def _round_float(value: float) -> float:
    return round(float(value), OUTPUT_DECIMALS)


def _round_mjd(value: float) -> float:
    return round(float(value), MJD_DECIMALS)


def _mjd(year: int, month: int, day: int, hour: int, minute: int, second: int) -> float:
    a = floor((14 - month) / 12)
    y = year + 4800 - a
    m = month + 12 * a - 3
    julian_day = (
        day
        + floor((153 * m + 2) / 5)
        + y * 365
        + floor(y / 4)
        - floor(y / 100)
        + floor(y / 400)
        - 32045
        + (second + 60 * minute + 3600 * (hour - 12)) / 86400
    )
    return julian_day - 2400000.5
