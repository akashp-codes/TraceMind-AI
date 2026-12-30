# TraceMind AI — API Documentation

Base URL (local development): `http://127.0.0.1:8000`

Interactive OpenAPI / Swagger UI: `http://127.0.0.1:8000/docs`

---

## Health

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/` | None | Returns basic service status message. |
| `GET` | `/health` | None | Health check (`{"status": "healthy"}`). |

---

## Authentication (`/api/auth`)

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/api/auth/login` | None | OAuth2 form login (`username` = email, `password`). Returns `access_token`, `token_type`, `expires_in`. |
| `GET` | `/api/auth/me` | JWT | Returns the authenticated user (`id`, `username`, `email`). |

---

## Applications (`/api/applications`)

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/api/applications/` | JWT | Register a new application. Returns created app + one-time raw `api_key`. |
| `GET` | `/api/applications/` | JWT | List applications owned by the authenticated user (never includes `api_key` or `key_hash`). |
| `POST` | `/api/applications/{application_id}/api-key/regenerate` | JWT (Owner) | Generates a new API key, immediately invalidating any previous key (also provisions a key for legacy apps). |
| `POST` | `/api/applications/{application_id}/api-key/revoke` | JWT (Owner) | Revokes the application's active API key (`is_active=false`, sets `revoked_at`). |

---

## External Log Integration (`/api/integrations`)

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/api/integrations/logs/` | `x-api-key` | Ingest a single log for the application tied to the API key. Returns HTTP `201` and broadcasts via WebSocket to that application's subscribers. |

Request body example:

```json
{
  "timestamp": "2026-12-23T12:00:00Z",
  "level": "ERROR",
  "source": "payment_service.py",
  "message": "Database connection timeout",
  "environment": "production"
}
```

Valid `environment` values: `production` (`prod`), `development` (`dev`), `testing` (`test`), `unknown` (default if omitted).

---

## Logs (`/api/logs`)

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/api/logs/` | JWT (Owner) | Create a log entry directly for an owned application and broadcast via WebSocket. |
| `GET` | `/api/logs/{application_id}` | JWT (Owner) | Retrieve logs for an owned application (newest first). |
| `GET` | `/api/logs/formats` | None | List supported upload extensions, TXT patterns, field aliases, and normalized levels. |
| `POST` | `/api/logs/preview` | JWT | Dry-run format detection and parsing without saving to PostgreSQL. |
| `POST` | `/api/logs/upload/{application_id}` | JWT (Owner) | Upload `.txt`, `.log`, `.csv`, `.json`, `.jsonl`, or `.ndjson` (max 2 MB, UTF-8). Supports optional `environment`, `field_mapping`, `custom_regex`, `mapping_name`, and `save_mapping_as`. |
| `POST` | `/api/logs/mappings` | JWT | Save a reusable field-mapping or custom regex preset. |
| `GET` | `/api/logs/mappings` | JWT | List saved mapping presets. |
| `GET` | `/api/logs/mappings/{mapping_name}` | JWT | Get a saved mapping preset by name. |
| `DELETE` | `/api/logs/mappings/{mapping_name}` | JWT | Delete a saved mapping preset by name. |

---

## Anomalies (`/api/anomalies`)

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/anomalies/{application_id}` | JWT (Owner) | Retrieve previously saved anomaly results for an owned application. |
| `POST` | `/api/anomalies/{application_id}/detect` | JWT (Owner) | Run severity + IsolationForest volume anomaly detection, persist results, and broadcast `anomaly_detected` via WebSocket if anomalies are found. |

---

## AI Root-Cause Analysis (`/api/ai-analysis`)

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/ai-analysis/{application_id}` | JWT (Owner) | Retrieve up to 20 saved AI analyses for an owned application (newest first). |
| `POST` | `/api/ai-analysis/{application_id}/analyze` | JWT (Owner) | Run root-cause analysis using local Ollama (`llama3.2:3b`). Query params: `window_hours` (0–8760, `0` = all time), `environments` (`production,development,testing,unknown` or `all`). Returns HTTP `503` if Ollama is unavailable. |

---

## WebSockets

| Protocol | Path | Auth | Description |
| --- | --- | --- | --- |
| `WS` | `/ws/logs/{application_id}?token=<jwt>` | JWT (Owner) | Streams new log objects and `anomaly_detected` events strictly for the specified owned application. Also accepts `Authorization: Bearer <jwt>` for non-browser clients. Rejected connections close with code `1008`. |
