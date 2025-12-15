from fastapi import FastAPI, File, UploadFile, Header, HTTPException
from fastapi.responses import StreamingResponse, HTMLResponse
import requests, time, json

app = FastAPI()
START = time.time()

KEY_FILE = "/etc/indianode/api_keys.json"
ADMIN_KEY = "indianode_admin_secret"

SERVICES = {
    "gfpgan": "http://indianode-gfpgan:8000/restore",
    "codeformer": "http://indianode-codeformer:8000/restore",
    "realesrgan": "http://indianode-realesrgan:8000/restore",
}

# ---- Load API keys ----
with open(KEY_FILE) as f:
    API_KEYS = json.load(f)

# ---- Counters ----
TOTAL_REQUESTS = 0
PER_SERVICE = {k: 0 for k in SERVICES}
PER_USER = {API_KEYS[k]["user"]: 0 for k in API_KEYS}

# ---- Rate limit buckets ----
RATE_BUCKET = {}

def rate_limit(api_key: str, rpm: int) -> bool:
    now = time.time()
    window = 60
    timestamps = RATE_BUCKET.get(api_key, [])
    timestamps = [t for t in timestamps if now - t < window]
    if len(timestamps) >= rpm:
        return False
    timestamps.append(now)
    RATE_BUCKET[api_key] = timestamps
    return True

@app.get("/health")
def health():
    return {
        "status": "ok",
        "uptime": int(time.time() - START),
        "services": list(SERVICES.keys()),
        "total_requests": TOTAL_REQUESTS
    }

@app.get("/admin", response_class=HTMLResponse)
def admin(x_admin_key: str = Header(None)):
    if x_admin_key != ADMIN_KEY:
        raise HTTPException(401)

    service_rows = "".join(
        f"<tr><td>{k}</td><td>{v}</td></tr>"
        for k, v in PER_SERVICE.items()
    )

    user_rows = "".join(
        f"<tr><td>{k}</td><td>{v}</td></tr>"
        for k, v in PER_USER.items()
    )

    return f"""
    <html>
    <head>
      <title>Indianode Admin</title>
      <style>
        body {{ font-family: Arial; background:#111; color:#eee; }}
        table {{ border-collapse: collapse; margin-bottom:20px; }}
        td, th {{ padding:8px 12px; border:1px solid #333; }}
      </style>
    </head>
    <body>
      <h1>Indianode Dashboard</h1>

      <p><b>Status:</b> ONLINE</p>
      <p><b>Uptime:</b> {int(time.time()-START)}s</p>
      <p><b>Total Requests:</b> {TOTAL_REQUESTS}</p>

      <h2>Requests per Service</h2>
      <table>
        <tr><th>Service</th><th>Count</th></tr>
        {service_rows}
      </table>

      <h2>Requests per User</h2>
      <table>
        <tr><th>User</th><th>Count</th></tr>
        {user_rows}
      </table>
    </body>
    </html>
    """

@app.post("/{service}")
async def proxy(
    service: str,
    file: UploadFile = File(...),
    x_api_key: str = Header(None)
):
    global TOTAL_REQUESTS

    if x_api_key not in API_KEYS:
        raise HTTPException(401, "invalid api key")

    if service not in SERVICES:
        raise HTTPException(404, "invalid service")

    rpm = API_KEYS[x_api_key]["rpm"]
    user = API_KEYS[x_api_key]["user"]

    if not rate_limit(x_api_key, rpm):
        raise HTTPException(429, "rate limit exceeded")

    TOTAL_REQUESTS += 1
    PER_SERVICE[service] += 1
    PER_USER[user] += 1

    resp = requests.post(
        SERVICES[service],
        files={"file": (file.filename, await file.read())},
        stream=True,
        timeout=300
    )

    return StreamingResponse(
        resp.iter_content(chunk_size=8192),
        media_type=resp.headers.get("content-type", "image/jpeg")
    )
