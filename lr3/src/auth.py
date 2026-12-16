import base64
import json
import time
from workers import fetch


def _jwt_payload(token: str):
    parts = token.split(".")
    if len(parts) != 3:
        return None
    try:
        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return None


async def user_from_request(request, env):
    auth = request.headers.get("authorization") or ""
    if not auth.startswith("Bearer "):
        return None
    token = auth[7:].strip()
    if not token:
        return None

    payload = _jwt_payload(token)
    if not payload or payload.get("exp", 0) <= time.time():
        return None

    api_key = getattr(env, "FIREBASE_API_KEY", None)
    if not api_key:
        return None

    res = await fetch(
        f"https://identitytoolkit.googleapis.com/v1/accounts:lookup?key={api_key}",
        method="POST",
        headers={"content-type": "application/json"},
        body=json.dumps({"idToken": token}),
    )
    if res.status != 200:
        return None

    data = await res.json()
    if hasattr(data, "to_py"):
        data = data.to_py()
    users = data.get("users") or []
    if not users:
        return None

    u = users[0]
    return {"uid": u["localId"], "email": u.get("email")}