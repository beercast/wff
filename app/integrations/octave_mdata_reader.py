"""Reader for the Octave binary mdata files used by the application.

This module intentionally supports only the subset of the Octave binary format
used by the atmospheric ``mdata`` files generated for this application. It is
not a general-purpose Octave binary reader.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import struct
from typing import Any, Collection

from app.domain.exceptions import OperationExecutionError


_HEADER = b"Octave-1-L\0"
_DOUBLE_TYPE_CODE = 7
_MATRIX_DIMS_MARKER = -2


class OctaveMdataReadError(ValueError):
    """Raised when an Octave mdata file cannot be decoded."""


class MissingMdataFieldsError(OctaveMdataReadError):
    """Raised when an operation requires fields not present in a data file."""

    def __init__(self, fields: Collection[str], operation_name: str) -> None:
        self.fields = tuple(sorted(fields))
        self.operation_name = operation_name
        super().__init__(
            "Data file is missing field(s) required by operation "
            "{operation!r}: {fields}.".format(
                operation=operation_name,
                fields=", ".join(self.fields),
            )
        )


@dataclass(frozen=True)
class MData:
    """Decoded subset of the Octave ``mdata`` struct."""

    isok: float
    nl: int
    nh: int
    step: float
    model: str
    version: float
    site: str
    prs: list[list[float]]
    tmp: list[list[float]]
    hgt: list[list[float]]
    rh: list[list[float]]
    dpt: list[list[float]]
    uwind: list[list[float]]
    vwind: list[list[float]]
    clwmr: list[list[float]]
    crain: list[list[float]]
    date: str


def read_mdata_file(
    path: Path | str,
    *,
    required_fields: Collection[str],
    operation_name: str,
) -> MData:
    """Read an Octave binary mdata file.

    Args:
        path: File path to a ``YYYYMMDDHH.dat`` Octave binary file.

    Returns:
        The decoded mdata struct.

    Raises:
        OperationExecutionError: If the file cannot be read or decoded.
    """

    data_path = Path(path)
    try:
        raw = data_path.read_bytes()
        decoded = _OctaveBinaryReader(raw).read_file()
        return _build_mdata(
            decoded,
            required_fields=frozenset(required_fields),
            operation_name=operation_name,
        )
    except MissingMdataFieldsError as exc:
        raise OperationExecutionError(
            str(exc),
            code="DATA_FIELDS_MISSING",
        ) from exc
    except OSError as exc:
        raise OperationExecutionError(
            "Unable to read data file.",
            code="DATA_FILE_READ_FAILED",
        ) from exc
    except (OctaveMdataReadError, struct.error, UnicodeDecodeError) as exc:
        raise OperationExecutionError(
            "Unable to read data file as the expected Octave binary mdata file: "
            f"{exc}",
            code="DATA_FILE_READ_FAILED",
        ) from exc


class _OctaveBinaryReader:
    def __init__(self, raw: bytes) -> None:
        self._raw = raw
        self._offset = 0

    def read_file(self) -> dict[str, Any]:
        header = self._read(len(_HEADER))
        if header != _HEADER:
            raise OctaveMdataReadError("Invalid Octave binary header.")

        name = self._read_name()
        type_name = self._read_type_name()
        if name != "mdata" or type_name != "scalar struct":
            raise OctaveMdataReadError("Expected a scalar struct named mdata.")

        value = self._read_value(type_name)
        if self._offset != len(self._raw):
            raise OctaveMdataReadError("Trailing unread bytes in mdata file.")
        if not isinstance(value, dict):
            raise OctaveMdataReadError("Decoded mdata value is not a struct.")
        return value

    def _read(self, size: int) -> bytes:
        if self._offset + size > len(self._raw):
            raise OctaveMdataReadError("Unexpected end of file.")
        chunk = self._raw[self._offset : self._offset + size]
        self._offset += size
        return chunk

    def _read_u32(self) -> int:
        return struct.unpack("<I", self._read(4))[0]

    def _read_i32(self) -> int:
        return struct.unpack("<i", self._read(4))[0]

    def _read_f64(self) -> float:
        return struct.unpack("<d", self._read(8))[0]

    def _read_name(self) -> str:
        length = self._read_u32()
        return self._read(length).decode("latin1")

    def _read_type_name(self) -> str:
        # Octave binary variables contain a zero documentation string length,
        # a global flag byte, then a 0xff marker followed by the type name.
        doc_length = self._read_u32()
        if doc_length != 0:
            self._read(doc_length)
        self._read(1)  # global flag
        marker = self._read(1)[0]
        if marker != 0xFF:
            raise OctaveMdataReadError("Invalid Octave type marker.")
        length = self._read_u32()
        return self._read(length).decode("latin1")

    def _read_value(self, type_name: str) -> Any:
        if type_name == "scalar struct":
            return self._read_scalar_struct()
        if type_name == "scalar":
            return self._read_scalar()
        if type_name == "matrix":
            return self._read_matrix()
        if type_name == "sq_string":
            return self._read_sq_string()
        raise OctaveMdataReadError(f"Unsupported Octave type: {type_name!r}.")

    def _read_scalar_struct(self) -> dict[str, Any]:
        field_count = self._read_u32()
        result: dict[str, Any] = {}
        for _ in range(field_count):
            name = self._read_name()
            type_name = self._read_type_name()
            result[name] = self._read_value(type_name)
        return result

    def _read_scalar(self) -> float:
        type_code = self._read(1)[0]
        if type_code != _DOUBLE_TYPE_CODE:
            raise OctaveMdataReadError("Unsupported scalar numeric type.")
        return self._read_f64()

    def _read_matrix(self) -> list[list[float]]:
        dims_marker = self._read_i32()
        if dims_marker != _MATRIX_DIMS_MARKER:
            raise OctaveMdataReadError("Unsupported matrix dimension marker.")
        rows = self._read_u32()
        cols = self._read_u32()
        type_code = self._read(1)[0]
        if type_code != _DOUBLE_TYPE_CODE:
            raise OctaveMdataReadError("Unsupported matrix numeric type.")

        values = [self._read_f64() for _ in range(rows * cols)]
        matrix = [[0.0 for _ in range(cols)] for _ in range(rows)]
        index = 0
        for col in range(cols):
            for row in range(rows):
                matrix[row][col] = values[index]
                index += 1
        return matrix

    def _read_sq_string(self) -> str:
        dims_marker = self._read_i32()
        if dims_marker != _MATRIX_DIMS_MARKER:
            raise OctaveMdataReadError("Unsupported string dimension marker.")
        rows = self._read_u32()
        cols = self._read_u32()
        return self._read(rows * cols).decode("latin1")


def _build_mdata(
    decoded: dict[str, Any],
    *,
    required_fields: frozenset[str],
    operation_name: str,
) -> MData:
    missing = sorted(required_fields - set(decoded))
    if missing:
        raise MissingMdataFieldsError(missing, operation_name)

    nl = _integer_value(decoded, "nl")
    nh = _integer_value(decoded, "nh")

    profile_fields = {
        "prs",
        "tmp",
        "hgt",
        "rh",
        "dpt",
        "uwind",
        "vwind",
        "clwmr",
    }
    for field in sorted(required_fields & profile_fields):
        _ensure_matrix_shape(field, decoded[field], nl, nh)
    if "crain" in required_fields:
        _ensure_matrix_shape("crain", decoded["crain"], 1, nh)

    return MData(
        isok=_float_value(decoded, "isok"),
        nl=nl,
        nh=nh,
        step=_float_value(decoded, "step"),
        model=str(decoded.get("model", "")),
        version=_float_value(decoded, "version"),
        site=str(decoded.get("site", "")),
        prs=_matrix_value(decoded, "prs"),
        tmp=_matrix_value(decoded, "tmp"),
        hgt=_matrix_value(decoded, "hgt"),
        rh=_matrix_value(decoded, "rh"),
        dpt=_matrix_value(decoded, "dpt"),
        uwind=_matrix_value(decoded, "uwind"),
        vwind=_matrix_value(decoded, "vwind"),
        clwmr=_matrix_value(decoded, "clwmr"),
        crain=_matrix_value(decoded, "crain"),
        date=str(decoded.get("date", "")),
    )


def _integer_value(decoded: dict[str, Any], field_name: str) -> int:
    value = decoded.get(field_name, 0)
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise OctaveMdataReadError(
            f"Field {field_name!r} is not an integer-compatible scalar."
        ) from exc


def _float_value(decoded: dict[str, Any], field_name: str) -> float:
    value = decoded.get(field_name, 0.0)
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise OctaveMdataReadError(
            f"Field {field_name!r} is not a numeric scalar."
        ) from exc


def _matrix_value(
    decoded: dict[str, Any],
    field_name: str,
) -> list[list[float]]:
    value = decoded.get(field_name)
    return value if isinstance(value, list) else []


def _ensure_matrix_shape(
    field_name: str,
    value: Any,
    expected_rows: int,
    expected_cols: int,
) -> None:
    if not isinstance(value, list) or len(value) != expected_rows:
        raise OctaveMdataReadError(f"Field {field_name!r} has invalid row count.")
    for row in value:
        if not isinstance(row, list) or len(row) != expected_cols:
            raise OctaveMdataReadError(f"Field {field_name!r} has invalid column count.")
