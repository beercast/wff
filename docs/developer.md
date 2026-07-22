# Developer Guide

This guide describes the current native Python application architecture and the
main extension points.

## Project structure

Important files and directories:

```text
app/
  api/
    commands.py
    errors.py
    routes.py
  domain/
    exceptions.py
    job_models.py
  integrations/
    octave_mdata_reader.py
  operations/
    registry.py
    schemas.py
    handlers/
      data_catalog.py
      iwv.py
      meteo.py
      opacity.py
      rain.py
      tsys.py
  services/
    job_service.py
    mdata_service.py
    operation_service.py
    queue_service.py
    storage_service.py
  workers/
    job_worker.py
```

The application is implemented entirely in Python. The mdata reader understands
the existing Octave binary file format but does not execute or depend on GNU
Octave.

## Runtime flow

The public job API is asynchronous:

```text
Client
  -> POST /jobs
  -> request and operation validation
  -> job metadata storage
  -> Redis/RQ queue
  -> worker
  -> native Python handler
  -> result storage
```

Clients inspect the job through:

```text
GET /jobs/<job_id>
GET /jobs/<job_id>/result
GET /jobs/<job_id>/plot
```

The UI command catalog is exposed through `GET /commands`. The available model
catalog is exposed through `GET /models`.

## Request parameters

Atmospheric operations accept `date`, `hour`, and an optional `model` parameter.
The model defaults to `wrf` and is normalized to lowercase.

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

The `date` parameter must use `YYYYMMDDHH` without a prefix. Model identifiers
may contain lowercase letters, numbers, hyphens, and underscores after
normalization.

## Model-specific data access

`app/services/mdata_service.py` centralizes path construction, file loading, and
model consistency validation. Data files use this layout:

```text
{DATA_DIR}/{model}/data/mdata/{timestamp}.dat
```

After decoding a file, the service extracts the leading model identifier from
`mdata.model` and compares it with the requested normalized model. For example,
the header value `WRF(GFS) V4.2` declares the model `wrf`.

The `data` operation uses the same model-specific directory but does not decode
every file while listing the catalog.

`GET /models` scans the immediate children of `DATA_DIR` and returns sorted
lowercase model names. A directory is included only when its name is a valid
model identifier and it contains a `data/mdata` directory. The response also
contains `default_model`, which the web UI selects when that model is available.

## Operation catalog and registry

`app/operations/schemas.py` declares operation parameters and capabilities.
`app/operations/registry.py` maps each operation to its handler and validates
catalog consistency at import time.

Available operations:

```text
data
iwv
meteo
opacity
rain
tsys
```

## Adding an operation

1. Add a handler under `app/operations/handlers/`.
2. Add its schema to `app/operations/schemas.py`.
3. Register the handler in `app/operations/registry.py`.
4. Add operation-specific validation to `app/services/operation_service.py` only
   when symbolic type validation is insufficient.
5. Add tests and update `docs/user.md`.
6. Update `scripts/smoke_tests.py` when deployment smoke coverage is required.

A handler receives validated parameters and returns:

```python
{
    "result": {...},
    "plot_bytes": None,
}
```

At least one output field must contain a value. Results must be JSON
serializable.

## Tests

Run the native test suite with:

```bash
pytest
```

Run end-to-end tests against an active API, worker, and Redis instance with:

```bash
BASE_URL=http://127.0.0.1:5000 \
MODEL=wrf \
DATA_TIMESTAMP=2026011600 \
python scripts/smoke_tests.py
```

## Environment variables

The application reads configuration from `.env` through `app/config.py`.

```text
JOB_STORAGE_DIR
PLOT_STORAGE_DIR
DATA_DIR
REDIS_URL
RQ_QUEUE_NAME
FLASK_HOST
FLASK_PORT
FLASK_DEBUG
MAX_JSON_BODY_BYTES
DATA_OPERATION_DEFAULT_LIMIT
DATA_OPERATION_MAX_LIMIT
LOG_LEVEL
```
