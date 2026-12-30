import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.api_keys import router as api_keys_router
from app.api.external_integration import router as external_integration_router
from app.api.application import router as application_router
from app.api.log import router as log_router
from app.api.log_upload import router as log_upload_router
from app.api.anomaly import router as anomaly_router
from app.api.ai_analysis import router as ai_analysis_router
from app.api.websocket import router as websocket_router
from app.api.auth import router as auth_router


app = FastAPI(
    title="TraceMind AI",
    description="Intelligent Application Log Analysis and Root Cause Detection Platform",
    version="1.0.0"
)


raw_origins = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173",
)
allowed_origins = [
    origin.strip()
    for origin in raw_origins.split(",")
    if origin.strip()
]

# Allow React frontend to communicate with FastAPI
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error."},
    )


@app.get("/")
def home():
    return {
        "message": "Welcome to TraceMind AI",
        "status": "Backend is running"
    }


@app.get("/health")
def health_check():
    return {"status": "healthy"}


# Register API routers
app.include_router(application_router)
app.include_router(log_upload_router)
app.include_router(log_router)
app.include_router(anomaly_router)
app.include_router(ai_analysis_router)
app.include_router(websocket_router)
app.include_router(external_integration_router)
app.include_router(api_keys_router)
app.include_router(auth_router)