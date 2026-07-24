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
    model_service.py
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

After decoding a file, the service compares the normalized model directory name
with the beginning of `mdata.model`. The comparison is case-insensitive. For
example, `wrf` matches `WRF(GFS) V4.2`, and `gfs` matches `GFS_0p25`.

The `data` operation uses the same model-specific directory but does not decode
every file while listing the catalog.

`app/services/model_service.py` loads `{DATA_DIR}/{model}/model.json`. A model is
available only when its directory name is valid, `data/mdata` exists, and the
manifest is valid. The manifest model name must match the directory and its
`operations` list is an explicit allowlist.

`GET /models` returns each model identifier, display label, and supported
operations. The web UI displays only the uppercase model identifier and
initially selects `default_model` when it is available. It uses the operation
list to show only commands supported by the selected model. The API validates
the same capability before queueing a job, and the worker validates it again
before execution.

The mdata reader validates fields per operation. Field requirements live in
`app/services/mdata_service.py`, not in model manifests. A field missing from a
file therefore affects only operations that use it. For example, a file without
`crain` can be used by GFS `iwv`, but `rain` requires `crain`.

Ready-to-copy manifests are stored under `model-configs/`.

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
5. Add the operation to the appropriate model manifests.
6. Add its mdata field requirements when it reads model data.
7. Add tests and update `docs/user.md`.
8. Update `scripts/smoke_tests.py` when deployment smoke coverage is required.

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
