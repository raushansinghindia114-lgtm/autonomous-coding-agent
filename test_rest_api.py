import os
import requests

import socket
import urllib3.util.connection


from dotenv import load_dotenv
from time import perf_counter

urllib3.util.connection.allowed_gai_family = lambda: socket.AF_INET
load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")
model = os.getenv("GEMINI_MODEL")

url = (
    "https://generativelanguage.googleapis.com"
    f"/v1beta/models/{model}:generateContent"
)

headers = {
    "Content-Type": "application/json",
    "x-goog-api-key": api_key
}

payload = {
    "contents": [
        {
            "parts": [
                {"text": "Say hello"}
            ]
        }
    ],
    "generationConfig": {
        "maxOutputTokens": 100
    }
}

print(f"Model: {model}")
print("Sending REST API request...", flush=True)

start = perf_counter()

try:
    response = requests.post(
        url,
        headers=headers,
        json=payload,
        timeout=(10, 30)
    )

    print("Status code:", response.status_code)
    print("Response:", response.text)

except requests.exceptions.RequestException as e:
    print("Error:", e)

finally:
    print(f"Latency: {perf_counter() - start:.2f}s")