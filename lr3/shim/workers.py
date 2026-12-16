# Заміна модуля workers (Response, WorkerEntrypoint, fetch) для звичайного Python: src/ з ЛР2 без змін.
import asyncio
import json
import urllib.error
import urllib.request

FETCH_TIMEOUT_S = 30


class Headers(dict):
    # Назви заголовків без урахування регістру, як Headers у JavaScript.
    def __init__(self, items=None):
        super().__init__({k.lower(): str(v) for k, v in (items or {}).items()})

    def get(self, name, default=None):
        return super().get(name.lower(), default)

    def set(self, name, value):
        self[name.lower()] = str(value)


class Response:
    # js_object — сама відповідь: код ЛР2 змінює заголовки через response.js_object.headers.set(…).
    def __init__(self, body="", status=200, headers=None):
        self.body = body.encode() if isinstance(body, str) else body or b""
        self.status, self.headers, self.js_object = status, Headers(headers), self


class Request:
    # Вхідний запит, як у Worker: url, method, headers і await request.text().
    def __init__(self, url, method, headers, body):
        self.url, self.method, self.headers, self.body = url, method, Headers(headers), body

    async def text(self):
        return self.body.decode()


class FetchResponse(Response):
    # Відповідь на fetch: ok, status, headers.get(), await text(), await json().
    @property
    def ok(self):
        return 200 <= self.status < 300

    async def text(self):
        return self.body.decode()

    async def json(self):
        return json.loads(self.body.decode())


class WorkerEntrypoint:
    def __init__(self, ctx=None, env=None):
        self.ctx, self.env = ctx, env


def _fetch(url, method, headers, body):
    req = urllib.request.Request(url, body.encode() if isinstance(body, str) else body, headers or {}, method=method)
    try:
        r = urllib.request.urlopen(req, timeout=FETCH_TIMEOUT_S)
    except urllib.error.HTTPError as e:                  # 4xx, 5xx — відповідь з кодом, як fetch у JavaScript
        r = e
    with r:
        return FetchResponse(r.read(), r.status, dict(r.headers))


# fetch(адреса, method=…, headers=…, body=…) в окремому потоці, щоб не зупиняти цикл asyncio.
async def fetch(url, method="GET", headers=None, body=None):
    return await asyncio.to_thread(_fetch, url, method, headers, body)
