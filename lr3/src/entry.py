import json
from datetime import datetime, timezone
from urllib.parse import urlparse, parse_qs
from workers import Response, WorkerEntrypoint
from auth import user_from_request


PAGE_SIZE = 25


BOOK = {
    "title": "string", "author": "string", "year": "number",
    "genre": "string", "copies": "number", "available": "boolean",
    "added_on": "string"
}

LOAN = {
    "reader": "string", "issued_on": "string",
    "due_on": "string", "returned": "boolean"
}

CHECKS = {
    "string": lambda value: isinstance(value, str),
    "number": lambda value: isinstance(value, (int, float)) and not isinstance(value, bool),
    "boolean": lambda value: isinstance(value, bool),
}


def reply(data, status=200, headers=None):
    return Response(
        json.dumps(data, ensure_ascii=False),
        status=status,
        headers={
            "content-type": "application/json",
            **(headers or {}),
            "cache-control": "no-store",
        },
    )


def bad_fields(body, fields):
    for name, kind in fields.items():
        if not isinstance(body, dict) or not CHECKS[kind](body.get(name)):
            return f"поле {name}: {kind}"
    return None


def rows(result):
    return result.results.to_py()


class Default(WorkerEntrypoint):
    async def query(self, sql, *args):
        return await self.env.DB.prepare(sql).bind(*args).all()

    # Запит 1: доступні книжки заданого жанру, сортування за year за спаданням
    async def list_books(self, p):
        genre = p.get("genre")
        if not genre:
            return reply({"error": "потрібен genre"}, 400)

        try:
            limit = int(p.get("limit", PAGE_SIZE))
            offset = int(p.get("offset", 0))
        except ValueError:
            return reply({"error": "limit 1..100, offset від 0"}, 400)

        if not (1 <= limit <= 100 and offset >= 0):
            return reply({"error": "limit 1..100, offset від 0"}, 400)

        r = await self.query(
            "SELECT * FROM books WHERE available = 1 AND genre = ? ORDER BY year DESC, id DESC LIMIT ? OFFSET ?",
            genre, limit, offset
        )
        items = rows(r)
        next_offset = offset + limit if len(items) == limit else None
        return reply({"items": items, "next_offset": next_offset}, 200, {"x-read-count": str(r.meta.rows_read)})

    # Запит 2: кількість примірників книжок заданого жанру (сума copies)
    async def stats(self, p):
        genre = p.get("genre")
        if not genre:
            return reply({"error": "потрібен genre"}, 400)

        r = await self.query(
            "SELECT COALESCE(SUM(copies), 0) AS total_copies FROM books WHERE genre = ?",
            genre
        )
        return reply(rows(r)[0])

    async def get_book(self, book_id):
        found = rows(await self.query("SELECT * FROM books WHERE id = ?", book_id))
        return found[0] if found else None

    # Запит 3: неповернені видачі з due_on раніше за сьогодні
    async def list_loans(self, book_id, p):
        today = datetime.now(timezone.utc).date().isoformat()
        r = await self.query(
            "SELECT * FROM loans WHERE book_id = ? AND returned = 0 AND due_on < ? ORDER BY due_on ASC",
            book_id, today
        )
        return reply({"items": rows(r)})

    async def create_book(self, b, owner_uid):
        r = await self.query(
            "INSERT INTO books (title, author, year, genre, copies, available, added_on, owner_uid) VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING *",
            b["title"], b["author"], b["year"], b["genre"], b["copies"], b["available"], b["added_on"], owner_uid
        )
        return reply(rows(r)[0], 201)

    async def create_loan(self, book_id, b):
        r = await self.query(
            "INSERT INTO loans (book_id, reader, issued_on, due_on, returned) VALUES (?, ?, ?, ?, ?) RETURNING *",
            book_id, b["reader"], b["issued_on"], b["due_on"], b["returned"]
        )
        return reply(rows(r)[0], 201)

    async def fetch(self, request):
        url = urlparse(request.url)
        segments = url.path.split("/")[1:] + [None, None, None]
        api, resource, book_id, sub = segments[:4]
        p = {name: values[0] for name, values in parse_qs(url.query).items()}

        if api != "api" or resource != "books":
            return reply({"error": "немає такого маршруту"}, 404)

        if request.method == "GET":
            if request.headers.get("authorization"):
                user = await user_from_request(request, self.env)
                if not user:
                    return reply({"error": "недійсний токен"}, 401)

            if not book_id:
                return await self.list_books(p)
            if book_id == "stats":
                return await self.stats(p)

            book = await self.get_book(book_id)
            if not book:
                return reply({"error": "книжки немає"}, 404)

            if not sub:
                return reply(book)
            if sub == "loans":
                return await self.list_loans(book_id, p)
            return reply({"error": "немає такого маршруту"}, 404)

        if request.method == "POST":
            user = await user_from_request(request, self.env)
            if not user:
                return reply({"error": "потрібен токен"}, 401)

            try:
                body = json.loads(await request.text())
            except ValueError:
                body = None

            if not book_id:
                bad = bad_fields(body, BOOK)
                if bad:
                    return reply({"error": bad}, 400)
                if "owner_uid" in body and body["owner_uid"] != user["uid"]:
                    return reply({"error": "чужий owner_uid"}, 403)
                return await self.create_book(body, user["uid"])

            if sub == "loans":
                book = await self.get_book(book_id)
                if not book:
                    return reply({"error": "книжки немає"}, 404)
                if book.get("owner_uid") != user["uid"]:
                    return reply({"error": "тільки власник може додавати видачі"}, 403)
                bad = bad_fields(body, LOAN)
                if bad:
                    return reply({"error": bad}, 400)
                return await self.create_loan(book_id, body)

            return reply({"error": "метод не підтримується"}, 405)

        return reply({"error": "метод не підтримується"}, 405)