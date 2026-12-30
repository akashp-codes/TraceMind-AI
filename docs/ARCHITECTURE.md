# TraceMind AI — System Architecture

## Overview

TraceMind AI is a multi-tenant, AI-powered log intelligence and monitoring platform built with **FastAPI**, **PostgreSQL**, **SQLAlchemy**, **Alembic**, **scikit-learn**, **Ollama (`llama3.2:3b`)**, and **React 19 + Vite + Tailwind CSS v4**.

## High-Level Component Diagram

```text
+----------------------------------+
|   External Applications / SDKs   |
|   (Python, curl, microservices)  |
+----------------+-----------------+
                 |  POST /api/integrations/logs/
                 |  Header: x-api-key
                 v
+----------------------------------+       WS /ws/logs/{app_id}?token=<jwt>
|         FastAPI Backend          |<---------------------------------------+
|                                  |                                        |
|  - Auth (JWT + bcrypt)           |                                        |
|  - App & API Key Management      |                                        |
|  - Log Ingestion & Upload Parser |       REST (Authorization: Bearer)     |
|  - Error Grouping (TF-IDF)       |<----------------------------------+    |
|  - ML Anomaly Detection          |                                   |    |
|  - AI Root-Cause Analysis        |                                   |    |
|  - WebSocket ConnectionManager   |                                   |    |
+-------+------------------+-------+                                   |    |
        |                  |                                           |    |
        v                  v                                  +--------+----+----+
+---------------+  +---------------+                          |  React 19 + Vite |
|  PostgreSQL   |  | Local Ollama  |                          |  Dashboard UI    |
|  (SQLAlchemy  |  | (llama3.2:3b) |                          |  (Tailwind v4)   |
|  + Alembic)   |  +---------------+                          +------------------+
+---------------+
```

## Security & Tenant Isolation Boundaries

1. **Dashboard Access (JWT Bearer):**
   - Users authenticate via `POST /api/auth/login` using bcrypt-verified passwords.
   - All dashboard REST endpoints require `get_current_user` and verify application ownership via `get_owned_application(db, application_id, current_user.id)`.
   - Requests for non-existent or foreign applications return HTTP `404` to prevent resource enumeration.

2. **External Log Ingestion (`x-api-key`):**
   - Each application gets a cryptographically secure key (`tm_live_` + `secrets.token_urlsafe(32)`).
   - Only the **SHA-256 hash** is stored in `application_api_keys`.
   - Verification checks `is_active = True`, `revoked_at IS NULL`, and uses `hmac.compare_digest`.
   - Raw keys are returned **only** on application creation or key regeneration.
   - Regenerating a key immediately replaces the hash and invalidates the old key.
   - Revoking a key sets `is_active = False` and records `revoked_at`.

3. **Real-Time WebSocket Streams:**
   - Connections to `/ws/logs/{application_id}` require a valid JWT via `?token=<jwt>` (or `Authorization: Bearer <jwt>`).
   - Ownership is checked using a short-lived DB session that is immediately closed before keeping the WebSocket open.
   - Unauthorized connections are rejected with close code `1008` (Policy Violation).
   - `ConnectionManager` stores active connections keyed by `application_id`, ensuring strict per-application broadcast isolation.

## Data Model

| Table | Purpose |
| --- | --- |
| `users` | Registered platform users (`id`, `username`, `email`, `hashed_password`). |
| `applications` | Monitored applications owned by a user (`user_id` FK -> `users.id`). |
| `application_api_keys` | One-to-one hashed API keys per application (`is_active`, `revoked_at`). |
| `logs` | Ingested logs with `timestamp`, `level`, `source`, `message`, and constrained `environment` (`production`, `development`, `testing`, `unknown`). |
| `error_groups` | Deduplicated TF-IDF cosine-similarity groups for `ERROR`/`CRITICAL` logs per app. |
| `anomaly_results` | Latest ML anomaly detection results per application. |
| `ai_analyses` | Persisted Ollama root-cause analysis reports with verified evidence log IDs. |
| `incidents` / `incident_history` | Schema tables prepared for incident tracking. |

## AI & ML Pipeline

1. **Error Grouping (`app/services/error_grouping.py`):**
   - Automatically groups `ERROR` and `CRITICAL` logs per application using normalized text + TF-IDF n-gram cosine similarity (`threshold = 0.75`).
2. **Anomaly Detection (`app/ml/anomaly_detector.py`):**
   - Severity detector flags `CRITICAL` log events.
   - Volume detector aggregates logs per minute (`total`, `errors`, `critical`) and runs scikit-learn `IsolationForest` when at least 5 distinct time windows exist.
3. **Root-Cause Analysis (`app/services/ai_analysis_service.py` & `app/ai/root_cause_analyzer.py`):**
   - Filters by `application_id`, time window (`window_hours`), and explicit `environment` (default: `production,unknown`).
   - Deduplicates repeated identical logs in memory while keeping different timestamps/environments distinct.
   - Prioritizes `CRITICAL`/`ERROR` entries alongside `WARNING`/`INFO` context up to `max_logs`.
   - Prompts local Ollama (`llama3.2:3b`) with strict grounding rules (logs treated as untrusted data, cite only provided `[Log #<id>]` IDs).
   - Post-processes Ollama output to strip any fabricated or out-of-scope log ID citations.
   - Fails gracefully with HTTP `503` when Ollama is unreachable or times out.
