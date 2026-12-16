# Remote Config: параметр RC_PARAM серверного шаблону змінює запит 1 (GET LIST_PATH) і заголовок x-rc без розгортання.
import base64
import json
import re
import time
import urllib.parse

import firebase_admin
from firebase_admin import credentials, remote_config

from workers import Request, Response

CACHE_S = 30                                              # шаблон перечитується не частіше, ніж раз на 30 с
MAX_LIMIT = 100                                           # найбільший limit запиту 1
state = {"template": None, "loaded_at": 0}


# Сигнали запиту для умов шаблону: uid (умова Percent) і три власні сигнали (умова Custom signal).
def signals(request):
    ua = request.headers.get("user-agent") or ""
    context = {
        "language": re.split(r"[,;-]", request.headers.get("accept-language") or "")[0].strip().lower(),   # uk-UA → uk
        "browser": "Edge" if "Edg/" in ua else "Firefox" if "Firefox/" in ua else "Chrome" if "Chrome/" in ua else "other",
        "device_category": "mobile" if re.search(r"Mobi|Android", ua) else "desktop",
    }
    try:                                                  # uid з ID token лише розкодовується: токен перевіряє API
        payload = (request.headers.get("authorization") or "").split(".")[1]
        context["randomization_id"] = json.loads(base64.urlsafe_b64decode(payload + "==="))["sub"]
    except (IndexError, ValueError, KeyError):
        pass
    return context


# Запит 1 з параметром RC_PARAM; api(request) — fetch класу Default з src/entry.py.
async def list_with_config(request, env, api):
    name = getattr(env, "RC_PARAM", "")
    value, source, error = None, "static", ""
    try:
        if state["template"] is None:
            app = firebase_admin.initialize_app(credentials.Certificate(json.loads(env.GCP_SA_KEY)))
            state["template"] = remote_config.init_server_template(app=app)
        if time.time() - state["loaded_at"] > CACHE_S:
            state["loaded_at"] = time.time()
            await state["template"].load()
        config = state["template"].evaluate(signals(request))
        source = config.get_value_source(name)
        if source == "remote":
            value = config.get_string(name)
    except Exception as e:                                # немає ключа чи Google не відповів: запит 1 як у ЛР2
        error = type(e).__name__
        print(f"Remote Config: {e}", flush=True)
    url = urllib.parse.urlsplit(request.url)
    if name == "list_page_size" and "limit" not in urllib.parse.parse_qs(url.query) \
            and (value or "").isdigit() and 1 <= int(value) <= MAX_LIMIT:
        request = Request(f"{request.url}{'&' if url.query else '?'}limit={value}", request.method,
                          dict(request.headers.items()), b"")
    res = await api(request)
    body = json.loads(res.body) if res.status == 200 and value is not None else None
    if body and name == "default_sort" and all(value in it for it in body["items"]):
        body["items"].sort(key=lambda it: it[value], reverse=True)   # від більшого до меншого
    child = (re.fullmatch(r"show_(.+)_count", name) or [None, None])[1]   # show_checkouts_count → checkouts
    if body and child and value == "true":
        for it in body["items"]:                          # запит 3 для кожного запису з тим самим токеном
            r = await api(Request(f"{url.scheme}://{url.netloc}{url.path}/{it['id']}/{child}", "GET",
                                  dict(request.headers.items()), b""))
            it[f"{child}_count"] = len(json.loads(r.body)["items"]) if r.status == 200 else None
    out = Response(json.dumps(body, ensure_ascii=False) if body else res.body, res.status, dict(res.headers.items()))
    out.headers.set("x-rc", f"{name}={value or ''}; source={source}" + (f"; error={error}" if error else ""))
    return out
