#!/usr/bin/env python3
"""
File: smoke_tests_final.py

Purpose:
    End-to-end smoke tests for the HTTP API and current operations.

Output style:
    - Clear start of each test
    - Short, useful intermediate steps
    - One final PASS or FAIL per test
    - ANSI colors for readability
    - Final summary includes failed test numbers and names

How to use:
    1. Start Redis.
    2. Start the Flask API.
    3. Start the RQ worker.
    4. Run:
           python smoke_tests_final.py

Optional environment variables:
    BASE_URL=http://127.0.0.1:5000
    TIMEOUT_SECONDS=30
    POLL_INTERVAL=1.0
    DATA_TIMESTAMP=2026011600
    MODEL=wrf
"""

import json
import os
import sys
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, Tuple
from urllib.parse import urlparse

import requests


BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:5000").rstrip("/")
TIMEOUT_SECONDS = int(os.getenv("TIMEOUT_SECONDS", "30"))
POLL_INTERVAL = float(os.getenv("POLL_INTERVAL", "1.0"))
DATA_TIMESTAMP = os.getenv("DATA_TIMESTAMP", "2026011600")
MODEL = os.getenv("MODEL", "wrf").strip().lower()


class Color:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    RED = "\033[31m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    BLUE = "\033[34m"
    CYAN = "\033[36m"


class TestFailure(Exception):
    """Raised when a smoke test fails."""


@dataclass
class TestContext:
    base_url: str = BASE_URL
    timeout_seconds: int = TIMEOUT_SECONDS
    poll_interval: float = POLL_INTERVAL
    data_timestamp: str = DATA_TIMESTAMP
    model: str = MODEL


@dataclass
class TestCase:
    number: int
    name: str
    func: Callable[["TestContext"], None]


def colorize(text: str, color: str) -> str:
    return f"{color}{text}{Color.RESET}"


def bold(text: str) -> str:
    return colorize(text, Color.BOLD)


def blue(text: str) -> str:
    return colorize(text, Color.BLUE)


def cyan(text: str) -> str:
    return colorize(text, Color.CYAN)


def green(text: str) -> str:
    return colorize(text, Color.GREEN)


def yellow(text: str) -> str:
    return colorize(text, Color.YELLOW)


def red(text: str) -> str:
    return colorize(text, Color.RED)


def section(title: str) -> None:
    print(f"\n{blue(bold(f'=== {title} ==='))}")


def step(message: str) -> None:
    print(f"{cyan('[STEP]')} {message}")


def fail(message: str) -> None:
    raise TestFailure(message)


def pretty_json(data: Any) -> str:
    return json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False)


def assert_equal(actual: Any, expected: Any, message: str) -> None:
    if actual != expected:
        fail(f"{message} (expected={expected!r}, got={actual!r})")


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        fail(message)


def assert_has_keys(data: Dict[str, Any], required_keys: Iterable[str], message: str) -> None:
    missing = [key for key in required_keys if key not in data]
    if missing:
        fail(f"{message} (missing_keys={missing})")


def post_json(ctx: TestContext, path: str, payload: Dict[str, Any]) -> requests.Response:
    return requests.post(f"{ctx.base_url}{path}", json=payload)


def get_json(ctx: TestContext, path: str) -> requests.Response:
    return requests.get(f"{ctx.base_url}{path}")


def create_job(ctx: TestContext, operation: str, parameters: Dict[str, Any]) -> str:
    payload = {"operation": operation, "parameters": parameters}
    step(f"Create job for operation '{operation}'")
    response = post_json(ctx, "/jobs", payload)
    assert_equal(response.status_code, 202, f"POST /jobs must accept operation={operation}")
    data = response.json()
    job_id = data.get("job_id")
    assert_true(bool(job_id), f"job_id must be present for operation={operation}")
    step("Job accepted")
    return job_id


def wait_for_completion(ctx: TestContext, job_id: str, expected_final_status: str = "finished") -> Dict[str, Any]:
    deadline = time.time() + ctx.timeout_seconds

    while time.time() < deadline:
        response = get_json(ctx, f"/jobs/{job_id}")
        assert_equal(response.status_code, 200, "GET /jobs/<job_id> must return metadata")
        data = response.json()
        status = data.get("status")

        if status == expected_final_status:
            step(f"Job reached expected status '{expected_final_status}'")
            return data

        if status in {"finished", "failed"} and status != expected_final_status:
            error_data = data.get("error")
            fail(
                "Unexpected terminal job status\n"
                f"actual_status={status}\n"
                f"operation={data.get('operation')}\n"
                f"error={pretty_json(error_data)}"
            )

        time.sleep(ctx.poll_interval)

    fail(f"Timeout waiting for job completion (expected_status={expected_final_status})")


def fetch_result(ctx: TestContext, job_id: str) -> Dict[str, Any]:
    step("Fetch result")
    response = get_json(ctx, f"/jobs/{job_id}/result")
    assert_equal(response.status_code, 200, "GET /jobs/<job_id>/result must succeed")
    data = response.json()
    assert_true("result" in data, "Result response must contain 'result'")
    return data


def fetch_model_configurations(ctx: TestContext) -> List[Dict[str, Any]]:
    response = get_json(ctx, "/models")
    assert_equal(response.status_code, 200, "GET /models must succeed")
    payload = response.json()
    assert_has_keys(
        payload,
        ["default_model", "models"],
        "Model catalog must contain expected keys",
    )
    models = payload["models"]
    assert_true(isinstance(models, list), "Model catalog models must be a list")
    return models


def build_smoke_operation_parameters(
    operation: str,
    *,
    model: str,
    timestamp: str,
) -> Dict[str, Any]:
    parameters: Dict[str, Any] = {
        "date": timestamp,
        "hour": 1,
        "model": model,
    }
    if operation in {"opacity", "tsys"}:
        parameters["freq"] = 86.3
    if operation == "tsys":
        parameters.update({"theta": 45.0, "eta": 0.95, "trec": 50.0})
    return parameters


def print_expectation(lines: Iterable[str]) -> None:
    print("Expected:")
    for line in lines:
        print(f"  - {line}")


def test_core_valid_job_lifecycle(ctx: TestContext) -> None:
    print_expectation(
        [
            "POST /jobs returns 202",
            "metadata endpoint returns 200",
            "job finishes successfully",
            "result endpoint returns 200",
        ]
    )

    payload = {
        "operation": "iwv",
        "parameters": {
            "date": ctx.data_timestamp,
            "hour": 1,
            "model": ctx.model,
        },
    }

    step("Create standard native Python job")
    response = post_json(ctx, "/jobs", payload)
    assert_equal(response.status_code, 202, "POST /jobs valid request")
    job_id = response.json().get("job_id")
    assert_true(bool(job_id), "job_id must be present")

    step("Read metadata")
    meta_response = get_json(ctx, f"/jobs/{job_id}")
    assert_equal(meta_response.status_code, 200, "Initial metadata fetch")
    meta_data = meta_response.json()
    assert_true("status" in meta_data, "Job metadata must contain status")

    wait_for_completion(ctx, job_id, expected_final_status="finished")

    result = fetch_result(ctx, job_id)["result"]
    assert_has_keys(result, ["iwv_mm", "ilw_mm", "zdd_m", "zwd_m", "q"], "Native iwv result must contain expected keys")


def test_core_invalid_json(ctx: TestContext) -> None:
    print_expectation(["HTTP 400 for malformed JSON body"])

    step("Send malformed JSON")
    response = requests.post(
        f"{ctx.base_url}/jobs",
        data='{"operation": ',
        headers={"Content-Type": "application/json"},
    )
    assert_equal(response.status_code, 400, "Invalid JSON must be rejected")


def test_core_unknown_operation(ctx: TestContext) -> None:
    print_expectation(["HTTP 400 for unknown operation"])

    step("Send unknown operation")
    payload = {"operation": "unknown_operation", "parameters": {}}
    response = post_json(ctx, "/jobs", payload)
    assert_equal(response.status_code, 400, "Unknown operation must be rejected")


def test_core_job_not_found(ctx: TestContext) -> None:
    print_expectation(["HTTP 404 for non-existing job"])

    step("Read non-existing job")
    response = get_json(ctx, "/jobs/fake-id")
    assert_equal(response.status_code, 404, "Unknown job_id must return 404")



def test_native_opacity_single_point_success(ctx: TestContext) -> None:
    print_expectation(
        [
            "job finishes successfully",
            "result has tau_np and tmean_k",
        ]
    )

    job_id = create_job(ctx, "opacity", {"date": ctx.data_timestamp, "hour": 1, "freq": 86.3, "model": ctx.model})
    wait_for_completion(ctx, job_id, expected_final_status="finished")
    result = fetch_result(ctx, job_id)["result"]
    assert_has_keys(result, ["tau_np", "tmean_k"], "opacity result must contain expected keys")


def test_native_meteo_single_point_success(ctx: TestContext) -> None:
    print_expectation(
        [
            "job finishes successfully",
            "result has all expected meteo keys",
        ]
    )

    job_id = create_job(ctx, "meteo", {"date": ctx.data_timestamp, "hour": 1, "model": ctx.model})
    wait_for_completion(ctx, job_id, expected_final_status="finished")
    result = fetch_result(ctx, job_id)["result"]
    assert_has_keys(
        result,
        ["temperature_k", "dew_point_k", "relative_humidity_pct", "pressure_hpa", "u_wind_mps", "v_wind_mps"],
        "meteo result must contain expected keys",
    )


def test_native_rain_single_point_success(ctx: TestContext) -> None:
    print_expectation(
        [
            "job finishes successfully",
            "result has rain_mm",
        ]
    )

    configurations = fetch_model_configurations(ctx)
    selected_model = next(
        (
            item
            for item in configurations
            if isinstance(item, dict) and item.get("id") == ctx.model
        ),
        None,
    )
    assert_true(selected_model is not None, f"Configured model {ctx.model!r} must be available")
    if "rain" not in selected_model.get("operations", []):
        step(f"Skip rain execution because model {ctx.model!r} does not support it")
        return

    job_id = create_job(ctx, "rain", {"date": ctx.data_timestamp, "hour": 1, "model": ctx.model})
    wait_for_completion(ctx, job_id, expected_final_status="finished")
    result = fetch_result(ctx, job_id)["result"]
    assert_has_keys(result, ["rain_mm"], "rain result must contain rain_mm")


def test_native_tsys_single_point_success(ctx: TestContext) -> None:
    print_expectation(
        [
            "job finishes successfully",
            "result has tsys_k and tsys2_k",
        ]
    )

    job_id = create_job(
        ctx,
        "tsys",
        {"date": ctx.data_timestamp, "hour": 1, "freq": 86.3, "theta": 45.0, "eta": 0.95, "trec": 50.0, "model": ctx.model},
    )
    wait_for_completion(ctx, job_id, expected_final_status="finished")
    result = fetch_result(ctx, job_id)["result"]
    assert_has_keys(result, ["tsys_k", "tsys2_k"], "tsys result must contain expected keys")



def test_data_catalog_job_success(ctx: TestContext) -> None:
    print_expectation(
        [
            "POST /jobs accepts operation=data",
            "data job finishes successfully",
            "result contains a files list",
            "configured model data file is listed when filtered by date",
        ]
    )

    timestamp = ctx.data_timestamp
    assert_true(len(timestamp) == 10 and timestamp.isdigit(), "DATA_TIMESTAMP must use YYYYMMDDHH format")

    parameters = {
        "model": ctx.model,
        "year": int(timestamp[0:4]),
        "month": int(timestamp[4:6]),
        "day": int(timestamp[6:8]),
    }

    job_id = create_job(ctx, "data", parameters)
    wait_for_completion(ctx, job_id, expected_final_status="finished")
    payload = fetch_result(ctx, job_id)["result"]

    assert_true("files" in payload, "data operation result must contain files")
    assert_true(isinstance(payload["files"], list), "data operation files must be a list")

    timestamps = [item.get("timestamp") for item in payload["files"] if isinstance(item, dict)]
    assert_true(timestamp in timestamps, f"data operation must include {timestamp}.dat")


def test_model_catalog_available(ctx: TestContext) -> None:
    print_expectation(
        [
            "GET /models returns 200",
            "response contains the default model and available model list",
            "configured smoke-test model is available",
        ]
    )

    step("Fetch model catalog")
    models = fetch_model_configurations(ctx)
    model_ids = [
        item.get("id")
        for item in models
        if isinstance(item, dict)
    ]
    assert_true(ctx.model in model_ids, f"Configured model {ctx.model!r} must be available")
    for model in models:
        assert_has_keys(
            model,
            ["id", "label", "operations"],
            "Each model catalog item must contain capability metadata",
        )
        assert_true(
            isinstance(model["operations"], list),
            "Model operations must be a list",
        )


def test_each_model_executes_a_supported_operation(ctx: TestContext) -> None:
    print_expectation(
        [
            "every available model has at least one supported operation",
            "every available model has at least one data file",
            "one declared operation completes for every model",
        ]
    )

    for model in fetch_model_configurations(ctx):
        model_id = model["id"]
        operations = model["operations"]
        assert_true(
            bool(operations),
            f"Model {model_id!r} must declare at least one operation for this smoke test",
        )

        data_job_id = create_job(ctx, "data", {"model": model_id, "limit": 1})
        wait_for_completion(ctx, data_job_id, expected_final_status="finished")
        data_result = fetch_result(ctx, data_job_id)["result"]
        files = data_result.get("files", [])
        assert_true(bool(files), f"Model {model_id!r} must have at least one data file")

        operation = operations[0]
        timestamp = files[0]["timestamp"]
        parameters = build_smoke_operation_parameters(
            operation,
            model=model_id,
            timestamp=timestamp,
        )
        operation_job_id = create_job(ctx, operation, parameters)
        wait_for_completion(
            ctx,
            operation_job_id,
            expected_final_status="finished",
        )
        fetch_result(ctx, operation_job_id)


def test_gfs_rain_is_rejected(ctx: TestContext) -> None:
    print_expectation(
        [
            "GFS is present in the model catalog",
            "GFS does not declare rain support",
            "POST /jobs rejects rain for GFS before creating a job",
        ]
    )

    gfs = next(
        (
            item
            for item in fetch_model_configurations(ctx)
            if item.get("id") == "gfs"
        ),
        None,
    )
    assert_true(gfs is not None, "GFS must be available")
    assert_true("rain" not in gfs["operations"], "GFS must not support rain")

    response = post_json(
        ctx,
        "/jobs",
        {
            "operation": "rain",
            "parameters": {
                "date": ctx.data_timestamp,
                "hour": 1,
                "model": "gfs",
            },
        },
    )
    assert_equal(response.status_code, 400, "Rain must be rejected for GFS")
    error = response.json().get("error", {})
    assert_equal(
        error.get("code"),
        "OPERATION_NOT_SUPPORTED_FOR_MODEL",
        "Unsupported GFS rain request must return a specific error code",
    )


def test_web_ui_available(ctx: TestContext) -> None:
    print_expectation(
        [
            "GET /ui returns 200",
            "HTML contains expected UI markers",
            "HTML uses the asynchronous data operation",
        ]
    )

    step("Fetch web UI")
    response = requests.get(f"{ctx.base_url}/ui")
    assert_equal(response.status_code, 200, "GET /ui must succeed")
    html = response.text
    assert_true("Meteo Command UI" in html, "UI page must contain title text")
    assert_true("Available data" in html, "UI page must contain the available data section")
    assert_true('operation: "data"' in html or 'operation = "data"' in html or 'operation, parameters' in html, "UI page must use the asynchronous data operation")

def run_test(case: TestCase, ctx: TestContext) -> Tuple[bool, str]:
    header = f"[{case.number:02d}] {case.name}"
    print(f"\n{bold('>>> START TEST')} {header}")
    try:
        case.func(ctx)
        print(f"{green(bold('<<< END TEST PASS'))} {header}")
        return True, ""
    except TestFailure as exc:
        print(f"{red(bold('[FAIL]'))} {exc}")
        print(f"{red(bold('<<< END TEST FAIL'))} {header}")
        return False, str(exc)
    except requests.RequestException as exc:
        message = f"Network/request error: {exc}"
        print(f"{red(bold('[FAIL]'))} {message}")
        print(f"{red(bold('<<< END TEST FAIL'))} {header}")
        return False, message
    except Exception as exc:
        message = f"Unexpected exception: {type(exc).__name__}: {exc}"
        print(f"{red(bold('[FAIL]'))} {message}")
        print(f"{red(bold('<<< END TEST FAIL'))} {header}")
        return False, message


def main() -> int:
    ctx = TestContext()
    parsed_base_url = urlparse(ctx.base_url)
    target_scheme = parsed_base_url.scheme or "http"
    target_host = parsed_base_url.hostname or "unknown"
    target_port = parsed_base_url.port
    target_port_text = str(target_port) if target_port is not None else "default"

    print(bold("Smoke test target:"))
    print(f"  BASE_URL={ctx.base_url}")
    print(f"  SCHEME={target_scheme}")
    print(f"  HOST={target_host}")
    print(f"  PORT={target_port_text}")

    print(bold("Smoke test configuration:"))
    print(f"  TIMEOUT_SECONDS={ctx.timeout_seconds}")
    print(f"  POLL_INTERVAL={ctx.poll_interval}")
    print(f"  DATA_TIMESTAMP={ctx.data_timestamp}")
    print(f"  MODEL={ctx.model}")

    tests: List[TestCase] = [
        TestCase(1, "Core API | valid native job lifecycle", test_core_valid_job_lifecycle),
        TestCase(2, "Core API | invalid JSON", test_core_invalid_json),
        TestCase(3, "Core API | unknown operation", test_core_unknown_operation),
        TestCase(4, "Core API | job not found", test_core_job_not_found),
        TestCase(5, "Operation | data catalog", test_data_catalog_job_success),
        TestCase(6, "Core API | model catalog", test_model_catalog_available),
        TestCase(7, "Models | execute one supported operation", test_each_model_executes_a_supported_operation),
        TestCase(8, "Models | reject GFS rain", test_gfs_rain_is_rejected),
        TestCase(9, "Web UI | page available", test_web_ui_available),
        TestCase(10, "Python | opacity single-point success", test_native_opacity_single_point_success),
        TestCase(11, "Python | meteo single-point success", test_native_meteo_single_point_success),
        TestCase(12, "Python | rain single-point success", test_native_rain_single_point_success),
        TestCase(13, "Python | tsys single-point success", test_native_tsys_single_point_success),
    ]

    passed = 0
    failed: List[Tuple[int, str, str]] = []

    for case in tests:
        success, reason = run_test(case, ctx)
        if success:
            passed += 1
        else:
            failed.append((case.number, case.name, reason))

    total = len(tests)

    print(f"\n{blue(bold('=== FINAL RESULT ==='))}")
    if not failed:
        print(f"{green(bold('ALL TESTS PASSED'))} {passed}/{total}")
        return 0

    print(f"{red(bold('SOME TESTS FAILED'))} {passed}/{total} passed")
    print("Failed tests:")
    for number, name, reason in failed:
        print(f"  - [{number:02d}] {name}")
        print(f"    reason: {reason}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
