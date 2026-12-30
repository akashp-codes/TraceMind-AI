
import os
import requests
from datetime import datetime, timezone

# TraceMind API configuration
TRACEMIND_ENDPOINT = "http://127.0.0.1:8000"
API_KEY = os.getenv("TRACEMIND_API_KEY")

LOG_ENDPOINT = f"{TRACEMIND_ENDPOINT}/api/integrations/logs/"


def send_log(level, message, environment="development"):
    if not API_KEY:
        print("Error: TRACEMIND_API_KEY is not configured.")
        return

    log_data = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": level,
        "source": "external_application",
        "message": message,
        "environment": environment
    }

    try:
        response = requests.post(
            LOG_ENDPOINT,
            headers={"x-api-key": API_KEY},
            json=log_data,
            timeout=5
        )

        response.raise_for_status()
        print(f"[SENT] {level}: {message}")

    except requests.RequestException as error:
        print(f"[FAILED] Could not send log: {error}")


# Example external application
if __name__ == "__main__":
    send_log("INFO", "Application started")
    send_log("WARNING", "Application response is slow")
    send_log("ERROR", "Payment processing failed")
    send_log("CRITICAL", "Payment service unavailable")
