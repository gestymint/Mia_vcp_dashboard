import requests
import json

base_url = "http://localhost:5000/api"

endpoints = ["/positions", "/market_overview", "/sectors", "/p2"]

for ep in endpoints:
    try:
        r = requests.get(base_url + ep, timeout=5)
        print(f"Endpoint: {ep}")
        print(f"Status: {r.status_code}")
        print(f"Data: {json.dumps(r.json(), indent=2, ensure_ascii=False)[:500]}")
    except Exception as e:
        print(f"Endpoint: {ep} - Error: {e}")
