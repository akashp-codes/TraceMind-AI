
import os
import requests
from datetime import datetime, timezone
import time

TRACEMIND_URL = os.getenv(
    "TRACEMIND_LOG_URL",
    "http://127.0.0.1:8000/api/integrations/logs/",
)
API_KEY = os.getenv("TRACEMIND_API_KEY")


def send_log(level, source, message, environment="production"):
    if not API_KEY:
        print("[FAILED] Set TRACEMIND_API_KEY environment variable first.")
        return

    log_data = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": level,
        "source": source,
        "message": message,
        "environment": environment,
    }

    try:
        response = requests.post(
            TRACEMIND_URL,
            headers={"x-api-key": API_KEY},
            json=log_data,
            timeout=5
        )

        response.raise_for_status()

        print(f"[SENT] {level}: {message}")

    except requests.RequestException as error:
        print(f"[FAILED] Could not send log: {error}")


def run_payment_service():
    print("Payment Service Started")

    send_log("INFO", "payment_service.py", "Payment service started")

    time.sleep(2)
    send_log("INFO", "payment_service.py", "Payment processed successfully")

    time.sleep(2)
    send_log("WARNING", "payment_service.py", "Payment processing is taking longer than expected")

    time.sleep(2)
    send_log("ERROR", "payment_service.py", "Payment transaction failed")

    print("Payment Service Finished")


if __name__ == "__main__":
    run_payment_service()
