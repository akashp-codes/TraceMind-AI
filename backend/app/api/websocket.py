from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status

from app.db.dependencies import get_db
from app.models.application import Application
from app.models.user import User
from app.services.auth_service import decode_access_token
from app.websocket.manager import manager


router = APIRouter(
    tags=["WebSocket"]
)


def _extract_ws_token(websocket: WebSocket) -> str | None:
    query_token = websocket.query_params.get("token")
    if query_token:
        return query_token.strip()

    auth_header = websocket.headers.get("authorization")
    if auth_header and auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()

    return None


@router.websocket("/ws/logs/{application_id}")
async def websocket_logs(websocket: WebSocket, application_id: int):
    token = _extract_ws_token(websocket)
    if not token:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    try:
        user_id = decode_access_token(token)
    except RuntimeError:
        await websocket.close(code=status.WS_1011_INTERNAL_ERROR)
        return

    if user_id is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    # Use a short-lived DB session solely for auth + ownership verification
    # so pooled connections are never held open for idle WebSockets.
    db_dependency = websocket.app.dependency_overrides.get(get_db, get_db)
    db_gen = db_dependency()
    db = next(db_gen)
    try:
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        owned_app = (
            db.query(Application.id)
            .filter(
                Application.id == application_id,
                Application.user_id == user.id,
            )
            .first()
        )
        if not owned_app:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
    finally:
        db_gen.close()

    await manager.connect(websocket, application_id)

    try:
        while True:
            await websocket.receive_text()

    except WebSocketDisconnect:
        manager.disconnect(websocket, application_id)
    except Exception:
        manager.disconnect(websocket, application_id)