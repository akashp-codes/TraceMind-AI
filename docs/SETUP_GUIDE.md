# TraceMind AI — Local Setup Guide

> Note: Docker is intentionally postponed for this project roadmap. Follow the native local setup below.

## Prerequisites

- **Python** 3.10+
- **Node.js** 18+ and **npm**
- **PostgreSQL** 14+
- **Ollama** (for local AI root-cause analysis with `llama3.2:3b`)

## 1. Database Setup (PostgreSQL)

Create a database named `tracemind_ai` (or match `DB_NAME` in `backend/.env`):

```sql
CREATE DATABASE tracemind_ai;
```

## 2. Backend Setup

```powershell
cd F:\TraceMind-AI\backend

# Create and activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Install dependencies
pip install -r requirements.txt

# Copy environment template and edit with your real local credentials
Copy-Item ..\.env.example .env
```

Edit `backend/.env` and set:
- `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DB_NAME`
- `JWT_SECRET_KEY` (generate with `python -c "import secrets; print(secrets.token_urlsafe(48))"`)

Run Alembic migrations (preserves existing data):

```powershell
alembic upgrade head
```

(Optional) Create a local test user if the database has no users yet:

```powershell
python create_test_user.py
```

Start the backend server:

```powershell
uvicorn app.main:app --reload
```

Verify:
- Health: `http://127.0.0.1:8000/health`
- Swagger UI: `http://127.0.0.1:8000/docs`

## 3. Ollama Setup (Local LLM)

Install Ollama from https://ollama.com, then pull the model used by TraceMind AI:

```powershell
ollama pull llama3.2:3b
ollama list
```

Verify Ollama is responding:

```powershell
Invoke-RestMethod http://localhost:11434/api/tags
```

## 4. Frontend Setup

```powershell
cd F:\TraceMind-AI\frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser and sign in with your user account.

Optional: to point the frontend at a non-default backend URL, set `VITE_API_BASE_URL` in `frontend/.env.local` (never put backend secrets in frontend env vars).

## 5. Running Automated Tests

### Backend (Pytest)

```powershell
cd F:\TraceMind-AI\backend
.\.venv\Scripts\python.exe -m pytest -v
```

Tests run against real PostgreSQL inside rolled-back outer transactions so existing user, application, and log records are never modified or deleted.

### Frontend (ESLint & Production Build)

```powershell
cd F:\TraceMind-AI\frontend
npm run lint
npm run build
```

## 6. Common Troubleshooting

- **Backend fails with `Database credentials are missing`**: ensure `backend/.env` exists and defines `DB_USER` and `DB_PASSWORD`.
- **401 Unauthorized on login**: confirm the user exists in PostgreSQL `users` table and `JWT_SECRET_KEY` is configured in `backend/.env`.
- **AI Analysis returns 503**: verify Ollama is running (`ollama serve`) and `llama3.2:3b` is downloaded (`ollama list`).
- **WebSocket stays Disconnected**: verify you are logged in (valid JWT in `sessionStorage`), you own the selected application, and the backend is running on port `8000`.
- **Clipboard copy fails in browser**: browsers restrict `navigator.clipboard` outside HTTPS/localhost. TraceMind AI includes a `textarea` fallback and selects the key so you can press `Ctrl+C` / `Cmd+C`.
