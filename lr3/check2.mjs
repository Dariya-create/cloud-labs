
import { spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { existsSync, readFileSync, writeFileSync } from "node:fs";

const CONFIG = {
  access: "owner_public",
  platform: "D1",
  database: "lr1-db",
  resource: "/api/books",
  child: "loans",
  list: "genre=художня&limit=100", 
  stats: (id) => "genre=художня",
  newItem: {
    title: "Перевірка ЛР2",
    author: "Тестовий Автор",
    year: 2025,
    genre: "художня",
    copies: 5,
    available: true,
    added_on: "2026-11-01"
  },
  newChild: {
    reader: "Тестовий Читач",
    issued_on: "2026-10-01",
    due_on: "2026-10-15",
    returned: false
  },
  mutations: [],
  patch: { copies: 10 },
};

const [url, API_KEY, flag, flagUser] = process.argv.slice(2);
const BASE = (url ?? "http://localhost:8787").replace(/\/$/, "");
const AUTH_URL = process.env.CHECK2_AUTH_URL ?? "https://identitytoolkit.googleapis.com/v1";
const USERS_FILE = ".test-users.json";
const PASSWORD_BYTES = 18;
const MISSING_ID = "999999";
const R = CONFIG.resource;
const PUBLIC = CONFIG.access === "owner_public";
const MODERATOR = CONFIG.access === "moderator";

if (!API_KEY) { console.log("Використання: node check2.mjs <адреса API> <apiKey> [--token <ім’я> | --delete <ім’я>]"); process.exit(1); }



if (spawnSync("git", ["check-ignore", "-q", USERS_FILE]).status === 1) { console.log(`${USERS_FILE} немає в .gitignore`); process.exit(1); }
const passwords = existsSync(USERS_FILE) ? JSON.parse(readFileSync(USERS_FILE, "utf8")) : {};

const identity = (method, body) => fetch(`${AUTH_URL}/accounts:${method}?key=${API_KEY}`, {
  method: "POST", headers: { "content-type": "application/json", connection: "close" }, body: JSON.stringify({ ...body, returnSecureToken: true }),
}).then((r) => r.json());

async function signIn(name) {
  const email = `${name}@example.com`;
  const data = await identity("signInWithPassword", { email, password: passwords[email] ?? "" });
  if (!data.idToken) { console.error(`${email}: ${data.error?.message}`); process.exit(1); }
  return data.idToken;
}
if (flag === "--token") { console.log(await signIn(flagUser)); process.exit(0); }
if (flag === "--delete") {
  const idToken = await signIn(flagUser);
  writeFileSync(`${flagUser}-token.txt`, idToken); 
  const data = await identity("delete", { idToken });
  console.log(data.error ? `${flagUser}@example.com: ${data.error.message}`
    : `${flagUser}@example.com видалено; його останній токен ідентичності у файлі ${flagUser}-token.txt`);
  process.exit(data.error ? 1 : 0);
}

async function user(name) {
  const email = `${name}@example.com`;
  let data = passwords[email] ? await identity("signInWithPassword", { email, password: passwords[email] }) : {};
  if (!data.idToken) {
    passwords[email] ??= randomBytes(PASSWORD_BYTES).toString("base64url");
    data = await identity("signUp", { email, password: passwords[email] });
    writeFileSync(USERS_FILE, JSON.stringify(passwords, null, 2));
  }
  if (!data.idToken) { console.log(`${email}: ${data.error?.message}`); process.exit(1); }
  return { uid: data.localId, auth: `Bearer ${data.idToken}` };
}
const alice = await user("alice"), bob = await user("bob"), mod = await user("mod");

console.log(`uid модератора mod@example.com: ${mod.uid}`);
const where = /localhost|127\.0\.0\.1/.test(BASE) ? "--local" : "--remote";
console.log(CONFIG.platform === "D1"
  ? `Додати в roles: npx wrangler d1 execute ${CONFIG.database} ${where} --command "INSERT OR REPLACE INTO roles (uid, role) VALUES ('${mod.uid}', 'moderator')"`
  : `Додати в roles: консоль Firebase → Firestore Database → колекція roles → документ ${mod.uid} → поле role (string) = moderator`);
console.log();


const [head, body, sig] = alice.auth.slice("Bearer ".length).split(".");
const claims = JSON.parse(Buffer.from(body, "base64url"));
const forged = `Bearer ${head}.${Buffer.from(JSON.stringify({ ...claims, sub: bob.uid, user_id: bob.uid })).toString("base64url")}.${sig}`;

let passed = 0, total = 0;

async function call(title, [method, path, shown = path, payload], auth, expect, check) {
  const headers = { connection: "close", ...(auth ? { authorization: auth } : {}) };
  if (payload) headers["content-type"] = "application/json";
  const res = await fetch(BASE + encodeURI(path), { method, headers, body: payload && JSON.stringify(payload) });
  const text = await res.text();
  const data = res.headers.get("content-type")?.includes("application/json") && text ? JSON.parse(text) : null;
  const problems = [];
  if (res.status !== expect) problems.push(`очікувався код ${expect}`);
  const cache = res.headers.get("cache-control") ?? "";
  if (cache !== "no-store") problems.push(`cache-control: ${cache || "немає"}`);
  if (!problems.length && check) problems.push(...check(data));
  total++;
  if (!problems.length) passed++;
  console.log(`${problems.length ? "✘" : "✔"} ${title}: ${method} ${shown} → ${res.status}` +
    (problems.length ? `  (${problems.join("; ")}) ${text.slice(0, 200)}` : ""));
  return data;
}
const listed = (d, item) => d?.items?.some((it) => String(it.id) === String(item.id));


const LIST = ["GET", `${R}?${CONFIG.list}`, `${R}?…`];
const CREATE = ["POST", R, R, CONFIG.newItem];
await call("без токена", LIST, "", PUBLIC ? 200 : 401);
await call("без токена", CREATE, "", 401);
await call("не JWT", CREATE, "Bearer not-a-jwt", 401);
await call("підроблений токен", CREATE, forged, 401);


const a = await call("alice створює", CREATE, alice.auth, 201,
  (d) => (d?.owner_uid === alice.uid ? [] : [`owner_uid ${d?.owner_uid} ≠ uid alice`]));
await call("alice з owner_uid bob", ["POST", R, R, { ...CONFIG.newItem, owner_uid: bob.uid }], alice.auth, 403);
const b = await call("bob створює", CREATE, bob.auth, 201,
  (d) => (d?.owner_uid === bob.uid ? [] : [`owner_uid ${d?.owner_uid} ≠ uid bob`]));
if (!a?.id || !b?.id) { console.log("\nЗаписи не створено: подальші перевірки не мають сенсу"); process.exit(1); }

const ONE = (it, who) => ["GET", `${R}/${it.id}`, `${R}/:${who}`];
const STATS = ["GET", `${R}/stats?${CONFIG.stats(a.id)}`, `${R}/stats?:alice`];
const CHILDREN = (it, who) => ["GET", `${R}/${it.id}/${CONFIG.child}`, `${R}/:${who}/${CONFIG.child}`];
const ADD_CHILD = (it, who) => ["POST", `${R}/${it.id}/${CONFIG.child}`, `${R}/:${who}/${CONFIG.child}`, CONFIG.newChild];
const MUTATE = (m, it, who) => [m, `${R}/${it.id}`, `${R}/:${who}`, m === "PATCH" ? CONFIG.patch : undefined];
await call("alice читає свій", ONE(a, "alice"), alice.auth, 200);
await call("bob читає чужий", ONE(a, "alice"), bob.auth, PUBLIC ? 200 : 403);
await call("alice: список", LIST, alice.auth, 200,
  (d) => (listed(d, a) && listed(d, b) === PUBLIC ? [] : ["у списку не ті записи"]));
await call("alice: статистика свого", STATS, alice.auth, 200);
await call("bob: статистика чужого", STATS, bob.auth, PUBLIC ? 200 : 403);
await call("alice додає дочірній", ADD_CHILD(a, "alice"), alice.auth, 201);
await call("bob додає чужому", ADD_CHILD(a, "alice"), bob.auth, 403);
await call("alice: дочірні свого", CHILDREN(a, "alice"), alice.auth, 200,
  (d) => (d?.items?.length === 1 ? [] : [`дочірніх ${d?.items?.length} ≠ 1`]));
await call("bob: дочірні чужого", CHILDREN(a, "alice"), bob.auth, PUBLIC ? 200 : 403);
await call("alice: неіснуючий", ["GET", `${R}/${MISSING_ID}`], alice.auth, 404);

await call("alice додає себе в roles", ["POST", "/api/roles", "/api/roles", { uid: alice.uid, role: "moderator" }], alice.auth, 404);
for (const m of CONFIG.mutations) await call(`bob: ${m} чужого`, MUTATE(m, a, "alice"), bob.auth, 403);


const SEES_ALL = MODERATOR || PUBLIC;
await call("mod читає чужий", ONE(b, "bob"), mod.auth, SEES_ALL ? 200 : 403);
await call("mod: список", LIST, mod.auth, 200,
  (d) => (listed(d, a) === SEES_ALL && listed(d, b) === SEES_ALL ? [] : ["у списку не ті записи"]));
await call("mod додає дочірній чужому", ADD_CHILD(b, "bob"), mod.auth, MODERATOR ? 201 : 403);
for (const m of CONFIG.mutations) {
  const ok = m === "DELETE" ? 204 : 200;
  await call(`mod: ${m} чужого`, MUTATE(m, b, "bob"), mod.auth, MODERATOR ? ok : 403);
  await call(`alice: ${m} свого`, MUTATE(m, a, "alice"), alice.auth, ok);
}

console.log(`\nПройшло ${passed} з ${total}`);
process.exit(passed === total ? 0 : 1);