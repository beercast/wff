"""UI metadata for the native Python operations."""

from __future__ import annotations

from typing import Any


HOUR_PARAMETER = {
    "name": "hour",
    "label": "Hour / epoch selector",
    "type": "integer",
    "required": True,
    "min": 0,
    "placeholder": "1",
    "example": "1",
    "help": "Use a positive epoch number for one point or 0 for the full series.",
}

FREQUENCY_PARAMETER = {
    "name": "freq",
    "label": "Frequency",
    "type": "number",
    "required": True,
    "step": "any",
    "placeholder": "86.3",
    "example": "86.3",
    "help": "Observing frequency in GHz.",
}


COMMAND_CATALOG: list[dict[str, Any]] = [
    {
        "name": "iwv",
        "label": "IWV",
        "description": "Compute integrated water vapor products.",
        "parameters": [HOUR_PARAMETER],
    },
    {
        "name": "opacity",
        "label": "Opacity",
        "description": "Compute atmospheric opacity for a frequency.",
        "parameters": [HOUR_PARAMETER, FREQUENCY_PARAMETER],
    },
    {
        "name": "meteo",
        "label": "Meteo",
        "description": "Extract meteorological values.",
        "parameters": [HOUR_PARAMETER],
    },
    {
        "name": "rain",
        "label": "Rain",
        "description": "Extract rain information.",
        "parameters": [HOUR_PARAMETER],
    },
    {
        "name": "tsys",
        "label": "Tsys",
        "description": "Estimate system temperature.",
        "parameters": [
            HOUR_PARAMETER,
            FREQUENCY_PARAMETER,
            {
                "name": "theta",
                "label": "Theta",
                "type": "number",
                "required": True,
                "step": "any",
                "placeholder": "45.0",
                "example": "45.0",
                "help": "Elevation angle in degrees.",
            },
            {
                "name": "eta",
                "label": "Eta",
                "type": "number",
                "required": True,
                "step": "any",
                "placeholder": "0.95",
                "example": "0.95",
                "help": "Efficiency parameter.",
            },
            {
                "name": "trec",
                "label": "Trec",
                "type": "number",
                "required": True,
                "step": "any",
                "placeholder": "50.0",
                "example": "50.0",
                "help": "Receiver temperature in K.",
            },
        ],
    },
]


def get_command_catalog() -> list[dict[str, Any]]:
    """Return UI metadata for the available native operations."""
    return COMMAND_CATALOG
