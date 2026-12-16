# База SQLite (sqlite3) з методами прив’язки D1 (prepare, bind, all): src/entry.py з ЛР2 без змін.
import os
import sqlite3
import threading
from types import SimpleNamespace


class Rows(list):
    def to_py(self):                                      # у Workers results — масив JavaScript, тут уже список
        return list(self)


def open_db(path, schemas, moderators):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # Одне з’єднання на процес, кожен запит — окрема транзакція; сервер обробляє запити в потоках, тож під замком.
    conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    lock = threading.Lock()

    def run(sql, args=()):
        with lock:
            return Rows(dict(row) for row in conn.execute(sql, args).fetchall())

    # Порожня база отримує схему ЛР1 (schema.sql) і зміну ЛР2 (schema-lr2.sql: owner_uid, roles), як база D1 у ЛР2.
    # Лише для порожньої: schema.sql починається з DROP TABLE і стерла б дані.
    if not run("SELECT 1 FROM sqlite_master WHERE type = 'table'"):
        for schema in schemas:
            with open(schema, encoding="utf-8") as f:
                conn.executescript(f.read())
    for uid in moderators:                                # MODERATOR_UIDS: на Render немає консолі для INSERT
        run("INSERT OR REPLACE INTO roles (uid, role) VALUES (?, 'moderator')", (uid,))

    def statement(sql, args=()):
        async def all_():
            rows = run(sql, args)
            # SQLite не рахує прочитаних рядків, як D1: rows_read — кількість повернених.
            return SimpleNamespace(results=rows, meta=SimpleNamespace(rows_read=len(rows)))
        return SimpleNamespace(bind=lambda *a: statement(sql, a), all=all_)

    return SimpleNamespace(prepare=statement)
