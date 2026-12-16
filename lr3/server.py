# Адаптер: клас Default з src/entry.py (ЛР2) як процес Python: python server.py --env-file config.env --env-file .dev.vars
import asyncio
import json
import os
import signal
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "shim"), os.path.join(HERE, "src")]   # спершу заміни модулів Workers, потім код ЛР2
DEFAULT_PORT = 8080   # без змінної PORT

# Кожен --env-file: рядки ЗМІННА=значення; змінна середовища (PORT від Render, docker run -e) важливіша за файл.
for i, arg in enumerate(sys.argv):
    if arg == "--env-file":
        with open(sys.argv[i + 1], encoding="utf-8") as f:
            for name, _, value in (line.strip().partition("=") for line in f if "=" in line and not line.startswith("#")):
                os.environ.setdefault(name, value)
# Значення в лапках ('{…}' з .dev.vars) docker run --env-file передає разом з лапками: зняти їх.
env = SimpleNamespace(**{k: v[1:-1] if len(v) > 1 and v[0] == v[-1] == "'" else v for k, v in os.environ.items()})
PORT = int(getattr(env, "PORT", DEFAULT_PORT))           # з config.env; на Render — PORT=10000 платформи
HEALTH = getattr(env, "HEALTH_PATH", "/healthz")         # Health Check Path сервісу Render

from workers import Request, Response                     # noqa: E402 — лише після sys.path з текою shim
from entry import Default                                 # noqa: E402
from remote_config import list_with_config                # noqa: E402
# [region db]
from d1_sqlite import open_db                             # noqa: E402
env.DB = open_db(os.path.join(HERE, getattr(env, "DB_PATH", "data/lr3.sqlite")),
                 [os.path.join(HERE, f) for f in ("schema.sql", "schema-lr2.sql")],   # схема ЛР1 і зміна ЛР2
                 [s for s in getattr(env, "MODERATOR_UIDS", "").split(",") if s])   # uid модераторів через кому
# [/region]
with open(os.path.join(HERE, "public", "login.html"), "rb") as f:
    LOGIN = f.read()


async def handle(request):
    path = urllib.parse.urlsplit(request.url).path
    api = Default(None, env).fetch                        # як Cloudflare: новий екземпляр Worker з env на запит
    if path == HEALTH:
        return Response('{"ok":true}', 200, {"content-type": "application/json"})
    if request.method == "GET" and path == "/login":
        return Response(LOGIN, 200, {"content-type": "text/html; charset=utf-8"})
    if request.method == "GET" and path == getattr(env, "LIST_PATH", None):
        return await list_with_config(request, env, api)
    return await api(request)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def handle_any(self):
        body = self.rfile.read(int(self.headers.get("content-length") or 0))
        request = Request(f"http://{self.headers.get('host')}{self.path}", self.command, dict(self.headers.items()), body)
        response = asyncio.run(handle(request))
        self.send_response(response.status)
        for name, value in response.headers.items():
            if name != "content-length":
                self.send_header(name, value)
        self.send_header("content-length", str(len(response.body)))
        self.end_headers()
        self.wfile.write(response.body)

    do_GET = do_POST = do_PATCH = do_DELETE = do_PUT = handle_any


signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))     # docker stop і Render: завершитися одразу, не за 10 с
print(f"lr3-api: порт {PORT}, перевірка стану {HEALTH}", flush=True)
ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
