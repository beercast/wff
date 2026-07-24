# User Guide

This guide is for API users. It explains how to submit a request, check the job
status, and retrieve the result.

The API is asynchronous. A request does not return the final result immediately.
It creates a job. The client then checks the job status and fetches the result
when the job is finished.

## Base URL

Ask the system administrator for the actual service URL.

In the examples below, the service is assumed to be reachable at:

```bash
export BASE_URL=http://192.168.140.45:5000
```

Change this value if the administrator exposes the service on another host or
port.

## The protocol in three steps

This section uses the `iwv` operation as the first example. The other
operations follow the same job protocol and are listed later in this guide.

### 1. Submit a job

```bash
curl -sS -X POST "$BASE_URL/jobs" \
  -H 'Content-Type: application/json' \
  -d '{
    "operation": "iwv",
    "parameters": {
      "date": "2026011600",
      "hour": 1,
      "model": "wrf"
    }
  }'
```

The response has HTTP status `202 Accepted` and includes the new `job_id`:

```json
{
  "job_id": "job-1234567890abcdef",
  "status": "queued",
  "operation": "iwv",
  "validated_parameters": {
    "date": "2026011600",
    "hour": 1,
    "model": "wrf"
  },
  "created_at": "2026-06-12T10:00:00Z",
  "started_at": null,
  "finished_at": null,
  "has_result": false,
  "has_plot": false,
  "error": null
}
```

Copy the returned `job_id`.

### 2. Check the job status

```bash
curl -sS "$BASE_URL/jobs/job-1234567890abcdef"
```

A job status can be:

- `queued`
- `started`
- `finished`
- `failed`

If the job is still `queued` or `started`, wait and repeat the status request.

### 3. Retrieve the result

When the job status is `finished` and `has_result` is `true`, retrieve the
result:

```bash
curl -sS "$BASE_URL/jobs/job-1234567890abcdef/result"
```

A single-epoch `iwv` result has this shape:

```json
{
  "job_id": "job-1234567890abcdef",
  "status": "finished",
  "operation": "iwv",
  "result": {
    "iwv_mm": 12.345678,
    "ilw_mm": 0.001234,
    "zdd_m": 2.123456,
    "zwd_m": 0.123456,
    "q": 0.123456
  }
}
```

## Request format

Create jobs with:

```text
POST /jobs
```

The JSON body must contain exactly these top-level fields:

```json
{
  "operation": "iwv",
  "parameters": {
    "date": "2026011600",
    "hour": 1,
    "model": "wrf"
  }
}
```

`operation` is the operation name.

`parameters` is a JSON object containing the parameters required by that
operation.

Unexpected top-level fields are rejected.

## Model, data timestamp, and hour

The optional `model` parameter selects the meteorological model. It is
normalized to lowercase and defaults to `wrf` when omitted.

Data files are read from:

```text
{DATA_DIR}/{model}/data/mdata/{date}.dat
```

Available models can be inspected without creating a job:

```bash
curl -sS "$BASE_URL/models"
```

Example response:

```json
{
  "default_model": "wrf",
  "models": [
    {
      "id": "gfs",
      "label": "GFS 0.25",
      "operations": ["iwv", "opacity", "meteo", "tsys"]
    },
    {
      "id": "wrf",
      "label": "WRF",
      "operations": ["iwv", "opacity", "meteo", "rain", "tsys"]
    }
  ]
}
```

The web UI at `/ui` loads this catalog and presents the available models in a
selector using their uppercase identifiers. The configured `default_model` is
selected initially when it is available; otherwise, the first available model
is selected. The UI shows only the commands supported by the selected model.

A model is available when its lowercase directory name is valid, it contains
`data/mdata`, and it has a valid `model.json` capability manifest. WRF supports
all current commands. GFS does not support `rain`.

Direct API requests are subject to the same capability rules. For example,
requesting `rain` with `"model": "gfs"` returns HTTP 400:

```json
{
  "error": {
    "code": "OPERATION_NOT_SUPPORTED_FOR_MODEL",
    "message": "Operation 'rain' is not supported by model 'gfs'."
  }
}
```

The model declared inside a data file may contain a version suffix. The selected
model must match the beginning of that value, ignoring case. Thus `gfs` matches
`GFS_0p25` and `wrf` matches `WRF(GFS) V4.2`.

The `date` parameter must use the numeric `YYYYMMDDHH` format without a prefix:

```text
2026011600
```

The `hour` parameter must be an integer greater than or equal to `0`.

For the atmospheric operations:

- `hour: 1`, `hour: 2`, ... request one epoch;
- `hour: 0` requests the full time series when supported by the operation.

The valid maximum epoch depends on the selected data file. If the requested
epoch does not exist in that file, the job can fail during execution.

## Python example

The following Python example implements the same three steps: submit, poll,
retrieve.

```python
import time
import requests


BASE_URL = "http://192.168.140.45:5000"


def submit_job(operation, parameters):
    response = requests.post(
        f"{BASE_URL}/jobs",
        json={"operation": operation, "parameters": parameters},
        timeout=10,
    )
    response.raise_for_status()
    return response.json()["job_id"]


def wait_for_job(job_id, poll_interval=1.0, timeout=60.0):
    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        response = requests.get(f"{BASE_URL}/jobs/{job_id}", timeout=10)
        response.raise_for_status()
        metadata = response.json()

        if metadata["status"] in {"finished", "failed"}:
            return metadata

        time.sleep(poll_interval)

    raise TimeoutError(f"Job {job_id} did not finish within {timeout} seconds")


def fetch_result(job_id):
    response = requests.get(f"{BASE_URL}/jobs/{job_id}/result", timeout=10)
    response.raise_for_status()
    return response.json()["result"]


job_id = submit_job(
    "iwv",
    {
        "date": "2026011600",
        "hour": 1,
        "model": "wrf",
    },
)

metadata = wait_for_job(job_id)

if metadata["status"] == "failed":
    raise RuntimeError(metadata["error"])

result = fetch_result(job_id)
print(result)
```

## Available operations

| Operation | Description | Required parameters | Optional parameters |
| --- | --- | --- | --- |
| `data` | List available data files. | none | `model`, `year`, `month`, `day`, `from`, `to`, `limit` |
| `iwv` | Compute integrated water vapor values. | `date`, `hour` | `model` |
| `opacity` | Compute atmospheric opacity for a frequency. | `date`, `hour`, `freq` | `model` |
| `meteo` | Extract meteorological values. | `date`, `hour` | `model` |
| `rain` | Extract rain information when supported by the selected model. | `date`, `hour` | `model` |
| `tsys` | Estimate system temperature. | `date`, `hour`, `freq`, `theta`, `eta`, `trec` | `model` |

## Operation examples

### `data`

```bash
curl -sS -X POST "$BASE_URL/jobs" \
  -H 'Content-Type: application/json' \
  -d '{
    "operation": "data",
    "parameters": {
      "model": "wrf",
      "year": 2026,
      "month": 1,
      "day": 16
    }
  }'
```

All `data` parameters are optional. If `model` is omitted, it defaults to
`wrf`. If no date filter is provided, the operation
returns files from the latest available month, limited by the configured default
limit.

### `opacity`

```bash
curl -sS -X POST "$BASE_URL/jobs" \
  -H 'Content-Type: application/json' \
  -d '{
    "operation": "opacity",
    "parameters": {
      "date": "2026011600",
      "hour": 1,
      "freq": 86.3
    }
  }'
```

### `meteo`

```bash
curl -sS -X POST "$BASE_URL/jobs" \
  -H 'Content-Type: application/json' \
  -d '{
    "operation": "meteo",
    "parameters": {
      "date": "2026011600",
      "hour": 1
    }
  }'
```

### `rain`

```bash
curl -sS -X POST "$BASE_URL/jobs" \
  -H 'Content-Type: application/json' \
  -d '{
    "operation": "rain",
    "parameters": {
      "date": "2026011600",
      "hour": 1
    }
  }'
```

### `tsys`

```bash
curl -sS -X POST "$BASE_URL/jobs" \
  -H 'Content-Type: application/json' \
  -d '{
    "operation": "tsys",
    "parameters": {
      "date": "2026011600",
      "hour": 1,
      "freq": 86.3,
      "theta": 45.0,
      "eta": 0.95,
      "trec": 50.0
    }
  }'
```

## Plot endpoint

A plot can be requested with:

```text
GET /jobs/<job_id>/plot
```

The current operation catalog marks all available operations as not producing a
plot. For these operations, the plot endpoint returns an error.

## Web UI

A simple web UI is available at:

```text
BASE_URL/ui
```

It is useful for manual checks. It uses the same asynchronous job protocol
internally.

## Error responses

Errors are returned as JSON:

```json
{
  "error": {
    "code": "INVALID_PARAMETERS",
    "message": "Missing required parameter(s): hour."
  }
}
```

Common error codes include:

- `INVALID_JSON`
- `INVALID_REQUEST`
- `UNKNOWN_OPERATION`
- `INVALID_PARAMETERS`
- `JOB_NOT_FOUND`
- `RESULT_NOT_READY`
- `RESULT_NOT_AVAILABLE`
- `PLOT_NOT_AVAILABLE`
- `JOB_FAILED`
- `QUEUE_SUBMISSION_FAILED`
- `REQUEST_TOO_LARGE`
- `INTERNAL_ERROR`
