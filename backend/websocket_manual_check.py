import asyncio
import os
import websockets


async def test_connection():
    application_id = os.getenv("TRACEMIND_APP_ID", "1")
    token = os.getenv("TRACEMIND_JWT_TOKEN")
    if not token:
        print("Set TRACEMIND_JWT_TOKEN before running this script.")
        return

    uri = f"ws://127.0.0.1:8000/ws/logs/{application_id}?token={token}"

    print("Connecting to TraceMind AI...")

    try:
        async with websockets.connect(uri) as websocket:
            print("WebSocket connected!")
            print("Waiting for a new log...")

            message = await websocket.recv()

            print("\nNEW LOG RECEIVED:")
            print(message)

    except Exception as error:
        print("Connection error:", error)


asyncio.run(test_connection())