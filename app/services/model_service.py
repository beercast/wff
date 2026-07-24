"""Load and validate per-model capability manifests."""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
from pathlib import Path
import re
from typing import Any

from app import config as app_config
from app.operations.schemas import OPERATION_CATALOG


logger = logging.getLogger(__name__)


MODEL_MANIFEST_FILENAME = "model.json"
_MODEL_IDENTIFIER_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_MANIFEST_FIELDS = frozenset({"model", "label", "operations"})
_MODEL_OPERATIONS = frozenset(OPERATION_CATALOG) - {"data"}


class ModelManifestError(ValueError):
    """Raised when a model directory or manifest is unavailable or invalid."""


@dataclass(frozen=True)
class ModelConfiguration:
    """Validated model identity and operation capabilities."""

    model: str
    label: str
    operations: tuple[str, ...]

    def supports(self, operation: str) -> bool:
        """Return whether this model declares support for an operation."""
        return operation == "data" or operation in self.operations

    def to_dict(self) -> dict[str, Any]:
        """Return the public model catalog representation."""
        return {
            "id": self.model,
            "label": self.label,
            "operations": list(self.operations),
        }


def resolve_model_directory(model: str) -> Path:
    """Return the directory containing one model and its manifest."""
    return app_config.DATA_DIR / model


def resolve_model_manifest(model: str) -> Path:
    """Return the expected manifest path for a model."""
    return resolve_model_directory(model) / MODEL_MANIFEST_FILENAME


def load_model_configuration(model: str) -> ModelConfiguration:
    """Load and validate a model manifest from DATA_DIR."""
    if not _MODEL_IDENTIFIER_PATTERN.fullmatch(model):
        raise ModelManifestError(f"Invalid model directory name: {model!r}.")

    model_directory = resolve_model_directory(model)
    mdata_directory = model_directory / "data" / "mdata"
    if not mdata_directory.is_dir():
        raise ModelManifestError(
            f"Model {model!r} does not contain a data/mdata directory."
        )

    manifest_path = resolve_model_manifest(model)
    if not manifest_path.is_file():
        raise ModelManifestError(
            f"Model {model!r} does not contain {MODEL_MANIFEST_FILENAME}."
        )

    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ModelManifestError(
            f"Unable to read model manifest: {manifest_path}."
        ) from exc
    except json.JSONDecodeError as exc:
        raise ModelManifestError(
            f"Model manifest is not valid JSON: {manifest_path}."
        ) from exc

    return _validate_manifest(payload, directory_model=model)


def list_available_models() -> list[ModelConfiguration]:
    """Return sorted models with valid directories and manifests."""
    if not app_config.DATA_DIR.is_dir():
        return []

    configurations: list[ModelConfiguration] = []
    for entry in app_config.DATA_DIR.iterdir():
        if not entry.is_dir() or not _MODEL_IDENTIFIER_PATTERN.fullmatch(entry.name):
            continue

        try:
            configurations.append(load_model_configuration(entry.name))
        except ModelManifestError as exc:
            logger.warning("Ignoring invalid model directory %s: %s", entry, exc)

    return sorted(configurations, key=lambda item: item.model)


def _validate_manifest(
    payload: Any,
    *,
    directory_model: str,
) -> ModelConfiguration:
    if not isinstance(payload, dict):
        raise ModelManifestError("Model manifest must contain a JSON object.")

    missing_fields = sorted(_MANIFEST_FIELDS - set(payload))
    if missing_fields:
        raise ModelManifestError(
            "Model manifest is missing field(s): {fields}.".format(
                fields=", ".join(missing_fields)
            )
        )

    unexpected_fields = sorted(set(payload) - _MANIFEST_FIELDS)
    if unexpected_fields:
        raise ModelManifestError(
            "Model manifest contains unexpected field(s): {fields}.".format(
                fields=", ".join(unexpected_fields)
            )
        )

    manifest_model = payload["model"]
    if not isinstance(manifest_model, str):
        raise ModelManifestError("Model manifest field 'model' must be a string.")

    normalized_model = manifest_model.strip().lower()
    if normalized_model != directory_model:
        raise ModelManifestError(
            "Model manifest field 'model' must match its directory name."
        )

    label = payload["label"]
    if not isinstance(label, str) or not label.strip():
        raise ModelManifestError(
            "Model manifest field 'label' must be a non-empty string."
        )
    normalized_label = label.strip()
    if len(normalized_label) > 128:
        raise ModelManifestError(
            "Model manifest field 'label' must be at most 128 characters."
        )

    operations = payload["operations"]
    if not isinstance(operations, list) or any(
        not isinstance(operation, str) for operation in operations
    ):
        raise ModelManifestError(
            "Model manifest field 'operations' must be a list of strings."
        )

    normalized_operations = tuple(
        operation.strip().lower() for operation in operations
    )
    if any(not operation for operation in normalized_operations):
        raise ModelManifestError(
            "Model manifest operations must be non-empty strings."
        )
    if len(set(normalized_operations)) != len(normalized_operations):
        raise ModelManifestError("Model manifest operations must be unique.")

    unsupported_operations = sorted(set(normalized_operations) - _MODEL_OPERATIONS)
    if unsupported_operations:
        raise ModelManifestError(
            "Model manifest contains unknown operation(s): {operations}.".format(
                operations=", ".join(unsupported_operations)
            )
        )

    return ModelConfiguration(
        model=normalized_model,
        label=normalized_label,
        operations=normalized_operations,
    )
