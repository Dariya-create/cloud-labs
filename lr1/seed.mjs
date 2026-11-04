const base = process.argv[2];
const count = Number(process.argv[3] ?? 20);
const GENRES = ["художня", "наукова", "довідкова", "дитяча"];
const two = (n) => String(n).padStart(2, "0");

async function post(path, body) {
    const r = await fetch(base + path, {
        method: "POST",
        headers: { authorization: `Bearer ${process.env.ADMIN_TOKEN}`, "content-type": "application/json" },
        body: JSON.stringify(body),
    });
    if (r.status !== 201) throw new Error(`${path}: ${r.status} ${await r.text()}`);
    return r.json();
}

for (let i = 1; i <= count; i++) {
    const book = await post("/api/books", {
        title: `Книжка ${i}`,
        author: `Автор ${i}`,
        year: 1950 + (i * 3) % 76,
        genre: GENRES[i % 4],
        copies: 5 + (i * 7) % 40,
        available: i % 3 !== 0,
        added_on: `2026-${two(1 + (i % 12))}-15`
    });

    for (let k = 0; k < 2; k++) {
        await post(`/api/books/${book.id}/loans`, {
            reader: `Читач ${i}-${k}`,
            issued_on: `2026-09-${two(1 + k)}`,
            due_on: `2026-09-${two(10 + k)}`,
            returned: (i + k) % 2 === 0
        });
    }
}
console.log(`Створено ${count} книжок та видач.`);