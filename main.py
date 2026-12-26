
import requests
import time

API_URL = "http://uersxinfo.in/api"

params = {
    "key": "freeapidemo",
    "type": "mobile",
    "term": "1234567890"
}

print("Testing API from Railway...")

try:
    start = time.time()

    response = requests.get(
        API_URL,
        params=params,
        timeout=20
    )

    elapsed = round(time.time() - start, 2)

    print("HTTP Status:", response.status_code)
    print("Response Time:", elapsed, "seconds")
    print("API Accessible:", response.ok)
    print("API Response:", response.text[:2000])

except requests.exceptions.Timeout:
    print("FAILED: API request timed out")

except requests.exceptions.ConnectionError as e:
    print("FAILED: Connection error:", e)

except Exception as e:
    print("FAILED:", str(e))
