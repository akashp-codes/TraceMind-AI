# TraceMind AI

**AI-Powered Log Intelligence, Real-Time Monitoring & Root-Cause Analysis Platform**

---

## 1. Project Overview

TraceMind AI is a full-stack log intelligence platform that allows developers and operations teams to register applications, ingest logs via API or file upload, stream logs in real time over WebSockets, detect anomalies with machine learning, and investigate root causes using a locally running LLM (`llama3.2:3b` via Ollama).

Completed within the **15-day roadmap**:
- **Day 1-2:** Backend foundation (FastAPI, PostgreSQL, SQLAlchemy, Alembic)
- **Day 2-3:** Log ingestion engine & multi-format parser (TXT/LOG/CSV/JSON/JSONL/NDJSON)
- **Day 3-4:** Machine learning anomaly detection & TF-IDF error grouping
- **Day 4-6:** AI root-cause analysis using local Ollama (`llama3.2:3b`)
- **Day 6-8:** React 19 dashboard (Overview, Applications, Log Explorer, Anomalies, AI Analysis)
- **Day 8-9:** Real-time WebSocket log streaming & anomaly notifications
- **Day 9-12:** Testing, bug fixing, security hardening, and reliability
- **Day 12-15:** Admin/account UI, Settings page, API key lifecycle hardening, documentation, and GitHub preparation

## 2. Problem Statement

Modern applications produce high volumes of heterogeneous logs across environments. Debugging failures manually is slow and error-prone. TraceMind AI centralizes multi-format logs, isolates data per user and application, detects unusual severity and volume spikes automatically, and produces grounded root-cause hypotheses privately using a local LLM — without sending sensitive logs to third-party cloud APIs.

## 3. Main Features

- **JWT Authentication & Ownership Enforcement:** Bcrypt password hashing, signed JWT tokens, and strict per-user application isolation across REST and WebSocket endpoints.
- **Application Registration & Secure API Keys:** Cryptographically generated `tm_live_...` API keys stored only as SHA-256 hashes, shown once on creation/regeneration, with instant rotation and revocation.
- **External Log Ingestion:** Authenticated `POST /api/integrations/logs/` endpoint using `x-api-key`.
- **Multi-Format Log Upload & Preview:** Supports `.txt`, `.log`, `.csv`, `.json`, `.jsonl`, and `.ndjson` (max 2 MB, UTF-8) with auto-detection, custom field mappings, regex presets, and partial-success reporting.
- **Environment Classification:** Explicit `production`, `development`, `testing`, and `unknown` tagging enforced at both API and PostgreSQL check-constraint layers.
- **Automatic Error Grouping:** Groups `ERROR` and `CRITICAL` logs per application using TF-IDF cosine similarity.
- **ML Anomaly Detection:** Flags `CRITICAL` severity events and per-minute volume spikes using scikit-learn `IsolationForest`.
- **Grounded AI Root-Cause Analysis:** Deduplicates repeated logs, prioritizes errors with context, prompts local Ollama (`llama3.2:3b`), and strips any hallucinated `[Log #<id>]` citations.
- **Real-Time WebSocket Monitoring:** Authenticated, application-isolated live log and anomaly streaming with automatic reconnection.
- **React 19 Dashboard:** Responsive UI with Error Boundary protection, real-time status indicators, robust API key copy/regeneration UX, Log Explorer filtering, and Settings page.

## 4. Architecture

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full architecture diagram, security boundaries, data model, and AI/ML pipeline details.

## 5. Technology Stack

| Layer | Technologies |
| --- | --- |
| **Backend** | Python 3.10+, FastAPI, PostgreSQL, SQLAlchemy, Alembic, Pytest, HTTPX, WebSockets, PyJWT, Passlib/bcrypt |
| **AI & ML** | Ollama (`llama3.2:3b`), scikit-learn (`IsolationForest`, `TfidfVectorizer`), NumPy |
| **Frontend** | React 19, Vite, Tailwind CSS v4, Axios, Recharts, Lucide Icons |

## 6. Project Folder Structure

```text
TraceMind-AI/
├── .env.example
├── .gitignore
├── README.md
├── docs/
│   ├── API_DOCUMENTATION.md
│   ├── ARCHITECTURE.md
│   └── SETUP_GUIDE.md
├── backend/
│   ├── alembic/                  # Database migrations
│   ├── alembic.ini
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py               # FastAPI app, CORS, router registration
│   │   ├── ai/                   # Ollama root-cause analyzer
│   │   ├── api/                  # REST & WebSocket routers
│   │   ├── db/                   # SQLAlchemy engine, session, dependencies
│   │   ├── ml/                   # IsolationForest & severity anomaly detection
│   │   ├── models/               # SQLAlchemy ORM models
│   │   ├── schemas/              # Pydantic request/response schemas
│   │   ├── services/             # Business logic, parsers, auth, API keys
│   │   └── websocket/            # Per-application WebSocket ConnectionManager
│   └── tests/                    # Automated Pytest suite
├── frontend/
│   ├── index.html
│   ├── package.json
│   ├── vite.config.js
│   └── src/
│       ├── main.jsx              # Entry point wrapped in ErrorBoundary
│       ├── AuthGate.jsx          # Session verification & logout listener
│       ├── App.jsx               # Dashboard pages & modals
│       ├── api/                  # Axios API clients
│       └── components/           # Login & ErrorBoundary components
├── integrations/python/          # External Python integration example
└── integration-test-payment-service/
```

## 7. Prerequisites

- Python 3.10+
- Node.js 18+ and npm
- PostgreSQL 14+
- Ollama with `llama3.2:3b` model

> Docker is intentionally postponed and not included in the 8-day roadmap.

## 8. Quick Start

Full step-by-step instructions are in [docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md).

### PostgreSQL Configuration

Create the database:

```sql
CREATE DATABASE tracemind_ai;
```

### Environment Variable Setup

Copy `.env.example` to `backend/.env` and fill in your local values:

```powershell
Copy-Item F:\TraceMind-AI\.env.example F:\TraceMind-AI\backend\.env
```

Never commit `.env` files or real secrets to GitHub.

### Backend Installation, Migrations & Startup

```powershell
cd F:\TraceMind-AI\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

### Ollama Installation & Model Setup

```powershell
ollama pull llama3.2:3b
```

### Frontend Installation & Startup

```powershell
cd F:\TraceMind-AI\frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

## 9. Swagger Documentation

Interactive API documentation is available at:

`http://127.0.0.1:8000/docs`

## 10. API Endpoint Overview

See [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md) for the complete reference. Key endpoints:

- `GET /health` — Backend health check
- `POST /api/auth/login` — Obtain JWT access token
- `GET /api/auth/me` — Get logged-in user
- `POST /api/applications/` & `GET /api/applications/` — Create/list owned apps
- `POST /api/applications/{id}/api-key/regenerate` — Rotate API key (invalidates old key)
- `POST /api/applications/{id}/api-key/revoke` — Revoke API key
- `POST /api/integrations/logs/` — External log ingestion (`x-api-key`)
- `POST /api/logs/` & `GET /api/logs/{id}` — Direct log ingestion & retrieval
- `POST /api/logs/upload/{id}` — Bulk log file upload
- `GET /api/anomalies/{id}` & `POST /api/anomalies/{id}/detect` — Anomaly detection
- `GET /api/ai-analysis/{id}` & `POST /api/ai-analysis/{id}/analyze` — AI root-cause analysis
- `WS /ws/logs/{id}?token=<jwt>` — Real-time application-isolated updates

## 11. Authentication & Application Registration Workflow

1. Log in at `http://localhost:5173` (or `POST /api/auth/login`).
2. JWT is attached via `Authorization: Bearer <token>` on every REST request and `?token=<jwt>` on WebSocket connections.
3. Open **Applications** → **Add Application** to register a service.
4. TraceMind returns the Application ID and one-time raw API key (`tm_live_...`).
5. Use **Copy API Key** (with automatic fallback if clipboard permissions are restricted).
6. Use **Regenerate API Key** at any time to rotate a key — the old key returns HTTP `401` immediately.

## 12. External Python Integration Example

Set your generated key in an environment variable (`TRACEMIND_API_KEY`) and run [integrations/python/tracemind_example.py](integrations/python/tracemind_example.py):

```python
import os
import requests
from datetime import datetime, timezone

API_KEY = os.getenv("TRACEMIND_API_KEY")
response = requests.post(
    "http://127.0.0.1:8000/api/integrations/logs/",
    headers={"x-api-key": API_KEY},
    json={
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": "ERROR",
        "source": "payment_service.py",
        "message": "Payment gateway timeout",
        "environment": "production",
    },
    timeout=5,
)
response.raise_for_status()
```

## 13. Log Upload Instructions

1. Navigate to **Log Explorer** → **Upload Logs**.
2. Select a target application and optional environment tag.
3. Choose a `.txt`, `.log`, `.csv`, `.json`, `.jsonl`, or `.ndjson` file (max 2 MB, UTF-8).
4. Review the upload report (`Total`, `Successful`, `Partial`, `Invalid`, and line-level parsing errors).

## 14. Anomaly Detection & AI Root-Cause Analysis

- **Anomaly Detection:** Combines severity flagging (`CRITICAL` logs) with scikit-learn `IsolationForest` on per-minute log counts (`total`, `errors`, `critical`). Results are persisted per application and pushed via WebSocket.
- **AI Root-Cause Analysis:** Selects relevant logs within the requested time window and environments (default: `production,unknown`), deduplicates repeated messages, sends grounded prompts to local Ollama (`llama3.2:3b`), and removes any unverified log ID citations from the saved evidence.

## 15. WebSocket Functionality

`Log Explorer` opens an authenticated WebSocket (`ws://127.0.0.1:8000/ws/logs/{application_id}?token=<jwt>`). New logs from direct or external API ingestion and `anomaly_detected` events stream in real time only to authorized subscribers of that exact application.

## 16. Testing Instructions

```powershell
# Backend tests (uses rolled-back PostgreSQL transactions)
cd F:\TraceMind-AI\backend
.\.venv\Scripts\python.exe -m pytest -v

# Frontend lint and production build
cd F:\TraceMind-AI\frontend
npm run lint
npm run build
```

## 17. Troubleshooting

See [docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md#6-common-troubleshooting).

## 18. Security Notes

- Backend secrets (`DB_PASSWORD`, `JWT_SECRET_KEY`) live only in `backend/.env` (excluded via `.gitignore`).
- API keys are generated with `secrets.token_urlsafe(32)`, stored strictly as SHA-256 hashes, verified in constant time, and never returned in application list endpoints.
- Every application-scoped REST and WebSocket endpoint verifies JWT authentication and user ownership.
- Log messages passed to Ollama are treated as untrusted data, never as instructions.
- Unhandled server errors return generic JSON messages without leaking tracebacks or internal connection strings.

## 19. Screenshots

### 1. Login Page
![TraceMind AI Login](docs/screenshots/login.png)

### 2. Overview Dashboard
![Overview Dashboard](docs/screenshots/overview.png)

### 3. Applications & API Key Management
![Applications](docs/screenshots/applications.png)

### 4. Log Explorer — Real-Time Monitoring
![Log Explorer](docs/screenshots/log-explorer.png)

### 5. Anomaly Detection
![Anomaly Detection](docs/screenshots/anomalies.png)

### 6. AI Root-Cause Analysis
![AI Root-Cause Analysis](docs/screenshots/ai-analysis.png)

### 7. Settings
![Settings](docs/screenshots/settings.png)
