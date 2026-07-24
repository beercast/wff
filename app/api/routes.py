from __future__ import annotations

import logging
from typing import Any

from flask import Flask, Response, current_app, jsonify, render_template, request
from werkzeug.exceptions import BadRequest

from app import config as app_config
from app.api.commands import get_command_catalog
from app.domain.exceptions import InvalidJsonError, InvalidRequestError
from app.services.model_service import list_available_models


logger = logging.getLogger(__name__)


_CREATE_JOB_FIELDS = {"operation", "parameters"}


def register_routes(app: Flask) -> None:

    @app.route("/ui", methods=["GET"])
    def ui():
        return render_template("ui.html")

    @app.route("/commands", methods=["GET"])
    def get_commands():
        return jsonify({"commands": get_command_catalog()}), 200

    @app.route("/models", methods=["GET"])
    def get_models():
        return jsonify(
            {
                "default_model": app_config.DEFAULT_MODEL,
                "models": [
                    configuration.to_dict()
                    for configuration in list_available_models()
                ],
            }
        ), 200

    @app.route("/jobs", methods=["POST"])
    def create_job():
        payload = _parse_create_job_payload()

        job_service = current_app.extensions["job_service"]
        metadata = job_service.create_job(
            operation=payload["operation"],
            parameters=payload["parameters"],
        )
        logger.info(
            "Job accepted: job_id=%s operation=%s",
            metadata.job_id,
            metadata.operation,
        )
        return jsonify(metadata.to_dict()), 202

    @app.route("/jobs/<job_id>", methods=["GET"])
    def get_job(job_id: str):
        job_service = current_app.extensions["job_service"]
        metadata = job_service.get_job_metadata(job_id)
        return jsonify(metadata.to_dict()), 200

    @app.route("/jobs/<job_id>/result", methods=["GET"])
    def get_job_result(job_id: str):
        job_service = current_app.extensions["job_service"]
        result_wrapper = job_service.get_job_result(job_id)
        return jsonify(result_wrapper.to_dict()), 200

    @app.route("/jobs/<job_id>/plot", methods=["GET"])
    def get_job_plot(job_id: str):
        job_service = current_app.extensions["job_service"]
        plot_bytes = job_service.get_job_plot(job_id)
        return Response(plot_bytes, mimetype="image/png", status=200)

def _parse_create_job_payload() -> dict[str, Any]:
    raw_body = request.get_data(cache=True)
    if not raw_body:
        raise InvalidJsonError("Request body is missing.")

    try:
        payload = request.get_json(force=False, silent=False)
    except BadRequest as exc:
        raise InvalidJsonError("Request body must contain valid JSON.") from exc

    if payload is None:
        raise InvalidJsonError("Request body must contain valid JSON.")

    if not isinstance(payload, dict):
        raise InvalidRequestError("Request body must be a JSON object.")

    _reject_unexpected_fields(payload, _CREATE_JOB_FIELDS)

    if "operation" not in payload:
        raise InvalidRequestError("Missing required top-level field 'operation'.")

    if "parameters" not in payload:
        raise InvalidRequestError("Missing required top-level field 'parameters'.")

    operation = payload["operation"]
    parameters = payload["parameters"]

    if not isinstance(operation, str) or not operation.strip():
        raise InvalidRequestError("Field 'operation' must be a non-empty string.")

    if not isinstance(parameters, dict):
        raise InvalidRequestError("Field 'parameters' must be a JSON object.")

    return {
        "operation": operation.strip(),
        "parameters": parameters,
    }


def _reject_unexpected_fields(payload: dict[str, Any], allowed_fields: set[str]) -> None:
    unexpected = sorted(set(payload) - allowed_fields)
    if unexpected:
        raise InvalidRequestError(
            "Unexpected top-level field(s): {fields}.".format(
                fields=", ".join(unexpected)
            )
        )
