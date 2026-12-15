import os, re, json, hmac, hashlib, time, random, urllib.parse
from datetime import datetime, timezone, timedelta
from uuid import UUID
import psycopg
from psycopg.rows import dict_row
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse

app = FastAPI()
BOT_TOKEN = os.environ["BOT_TOKEN"]
BOT_USERNAME = os.environ["BOT_USERNAME"].lstrip("@")
MINI_APP_SHORT_NAME = os.environ["MINI_APP_SHORT_NAME"]
DATABASE_URL = os.environ["DATABASE_URL"]
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "")
CRON_SECRET = os.environ.get("CRON_SECRET", "")

def db():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row, connect_timeout=8)

def api(method, **payload):
    import httpx
    r = httpx.post(f"https://api.telegram.org/bot{BOT_TOKEN}/{method}", json=payload, timeout=15)
    r.raise_for_status()
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(data.get("description", "Telegram API error"))
    return data["result"]

def admins():
    # admins.json is deployed with the application; ADMIN_IDS env is an optional override.
    ids = set()
    try:
        admin_file = os.path.join(os.path.dirname(os.path.dirname(__file__)), "admins.json")
        with open(admin_file, encoding="utf-8") as f:
            ids.update(int(x) for x in json.load(f).get("admins", []))
    except (FileNotFoundError, ValueError, TypeError):
        pass
    ids.update(int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip())
    return ids

def is_admin(user_id):
    return int(user_id) in admins()

def parse_duration(value):
    m = re.fullmatch(r"(\d+)(s|m|h)", value.lower())
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2)
    return n * {"s": 1, "m": 60, "h": 3600}[unit]

def parse_queue_args(text, multi=False):
    # shlex preserves quoted queue names; a trailing duration and flag are optional.
    import shlex
    try:
        parts = shlex.split(text)
    except ValueError:
        raise ValueError('Проверьте кавычки в названии очереди.')
    flag = 0
    delay = 300
    if multi and parts and parts[-1] in ("0", "1"):
        flag = int(parts.pop())
    if parts:
        d = parse_duration(parts[-1])
        if d is not None:
            delay = d
            parts.pop()
    if multi:
        names = parts
        if not names:
            raise ValueError('Укажите хотя бы одно название: /queues "Математика" "Физика"')
    else:
        names = [" ".join(parts).strip() or "Очередь"]
    return names, delay, flag

def fmt_duration(seconds):
    if seconds % 3600 == 0: return f"{seconds//3600} ч."
    if seconds % 60 == 0: return f"{seconds//60} мин."
    return f"{seconds} сек."

def user_label(user):
    name = " ".join(x for x in [user.get("first_name"), user.get("last_name")] if x) or "Студент"
    return name[:80]

def validate_init_data(init_data):
    try:
        data = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
        received = data.pop("hash")
        check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
        secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, received):
            return None
        auth_date = int(data.get("auth_date", "0"))
        if time.time() - auth_date > 86400 or auth_date > time.time() + 60:
            return None
        return data
    except Exception:
        return None

def batch_view(conn, batch_id):
    rows = conn.execute("""
        SELECT b.*, q.id AS queue_id, q.name, q.first_open, q.first_deadline, q.status AS queue_status
        FROM batches b JOIN queues q ON q.batch_id=b.id
        WHERE b.id=%s ORDER BY q.sort_order
    """, (batch_id,)).fetchall()
    result = []
    for q in rows:
        people = conn.execute("""
            SELECT user_id, display_name, lane, position
            FROM participants WHERE queue_id=%s
            ORDER BY CASE lane WHEN 'first' THEN 0 ELSE 1 END, position, created_at
        """, (q["queue_id"],)).fetchall()
        first = [p for p in people if p["lane"] == "first"]
        main = [p for p in people if p["lane"] == "main"]
        result.append({
            "id": str(q["queue_id"]), "name": q["name"],
            "first_open": bool(q["first_open"]), "status": q["queue_status"],
            "first": first, "main": main
        })
    return rows[0] if rows else None, result

def render_text(batch_id):
    with db() as conn:
        batch, queues = batch_view(conn, batch_id)
        if not batch:
            return None
        open_at = batch["opens_at"].astimezone(timezone.utc)
        now = datetime.now(timezone.utc)
        if batch["status"] != "active":
            header = "🔒 Запись закрыта — создана следующая очередь"
        elif now < open_at:
            wait = max(0, int((open_at-now).total_seconds()))
            header = f"⏳ Запись откроется через {fmt_duration(wait)}"
        else:
            header = "🟢 Запись открыта"
        lines = [f"📋 <b>{'Набор очередей' if len(queues)>1 else 'Очередь'}</b>", header, ""]
        for q in queues:
            lines.append(f"<b>{html_escape(q['name'])}</b>")
            lines.append("🥇 <b>Первая тройка</b>")
            for i in range(3):
                if i < len(q["first"]):
                    p=q["first"][i]; lines.append(f"{i+1}. {html_escape(p['display_name'])}")
                else:
                    lines.append(f"{i+1}. —")
            if q["main"]:
                lines.append("📋 <b>Основная очередь</b>")
                for i,p in enumerate(q["main"], start=4):
                    lines.append(f"{i}. {html_escape(p['display_name'])}")
            else:
                lines.append("📋 Основная очередь пока пуста")
            lines.append("")
        return "\n".join(lines).strip(), batch

def html_escape(s):
    return str(s).replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")

def keyboard(batch_id, queues):
    # Direct Mini App links work from group chats; app short name is configured in @BotFather.
    link = f"https://t.me/{BOT_USERNAME}/{MINI_APP_SHORT_NAME}?startapp={batch_id}"
    buttons = [[{"text": "Открыть Mini App и записаться", "url": link}]]
    return {"inline_keyboard": buttons}

def refresh_message(batch_id):
    rendered = render_text(batch_id)
    if not rendered: return
    text, batch = rendered
    with db() as conn:
        _, queues = batch_view(conn, batch_id)
    try:
        api("editMessageText", chat_id=batch["chat_id"], message_id=batch["message_id"],
            text=text, parse_mode="HTML", reply_markup=keyboard(batch_id, queues),
            disable_web_page_preview=True)
    except Exception as e:
        # Message may have been deleted or not modified; next update can retry.
        print("editMessageText:", str(e))

def create_schema():
    with db() as conn:
        conn.execute("""
        CREATE TABLE IF NOT EXISTS batches(
          id UUID PRIMARY KEY, chat_id BIGINT NOT NULL, message_id BIGINT,
          opens_at TIMESTAMPTZ NOT NULL, status TEXT NOT NULL DEFAULT 'active',
          exclusive BOOLEAN NOT NULL DEFAULT FALSE, mode TEXT NOT NULL DEFAULT 'single',
          created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        ALTER TABLE batches ADD COLUMN IF NOT EXISTS mode TEXT NOT NULL DEFAULT 'single';
        CREATE TABLE IF NOT EXISTS queues(
          id UUID PRIMARY KEY, batch_id UUID NOT NULL REFERENCES batches(id) ON DELETE CASCADE,
          name TEXT NOT NULL, sort_order INT NOT NULL, first_open BOOLEAN NOT NULL DEFAULT TRUE,
          first_deadline TIMESTAMPTZ NOT NULL, status TEXT NOT NULL DEFAULT 'active'
        );
        CREATE TABLE IF NOT EXISTS participants(
          id BIGSERIAL PRIMARY KEY, queue_id UUID NOT NULL REFERENCES queues(id) ON DELETE CASCADE,
          user_id BIGINT NOT NULL, display_name TEXT NOT NULL, lane TEXT NOT NULL,
          position INT NOT NULL DEFAULT 0, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
          UNIQUE(queue_id, user_id)
        );
        CREATE INDEX IF NOT EXISTS participants_queue_idx ON participants(queue_id, lane, position);
        CREATE INDEX IF NOT EXISTS queues_deadline_idx ON queues(first_deadline) WHERE first_open=TRUE;
        """)

@app.get("/api/health")
def health():
    return {"ok": True}

@app.post("/api/webhook")
async def webhook(request: Request):
    if WEBHOOK_SECRET and request.headers.get("X-Telegram-Bot-Api-Secret-Token") != WEBHOOK_SECRET:
        raise HTTPException(403, "forbidden")
    create_schema()
    update = await request.json()
    try:
        if "message" in update:
            await handle_message(update["message"])
    except Exception as e:
        print("webhook error:", repr(e))
    return {"ok": True}

async def handle_message(message):
    text = message.get("text", "")
    if not text.startswith("/"):
        return
    chat_id = message["chat"]["id"]
    user = message.get("from", {})
    user_id = user.get("id")
    raw_command = text.split()[0]
    command = raw_command.split("@")[0].lower()
    command_len = len(raw_command)
    if command in ("/queue", "/queues"):
        if not is_admin(user_id):
            api("sendMessage", chat_id=chat_id, text="Эта команда доступна только администраторам.")
            return
        try:
            names, delay, exclusive = parse_queue_args(text[command_len:], command == "/queues")
        except ValueError as e:
            api("sendMessage", chat_id=chat_id, text=str(e)); return
        now = datetime.now(timezone.utc)
        batch_id = UUID(os.urandom(16).hex())
        opens_at = now + timedelta(seconds=delay)
        api("sendMessage", chat_id=chat_id,
            text=f"📢 Внимание! Через {fmt_duration(delay)} будет открыта запись: " +
                 ", ".join(names))
        with db() as conn:
            previous = conn.execute("SELECT id FROM batches WHERE chat_id=%s AND status='active'", (chat_id,)).fetchall()
            previous_ids = [str(x["id"]) for x in previous]
            conn.execute("UPDATE batches SET status='closed' WHERE chat_id=%s AND status='active'", (chat_id,))
            conn.execute("UPDATE queues SET status='closed', first_open=FALSE WHERE batch_id = ANY(%s::uuid[])",
                         ([x["id"] for x in previous],) if previous else ([],))
            mode = "multi" if command == "/queues" else "single"
            conn.execute("INSERT INTO batches(id,chat_id,opens_at,exclusive,mode) VALUES(%s,%s,%s,%s,%s)",
                         (batch_id, chat_id, opens_at, bool(exclusive), mode))
            for i,name in enumerate(names):
                qid = UUID(os.urandom(16).hex())
                conn.execute("INSERT INTO queues(id,batch_id,name,sort_order,first_deadline) VALUES(%s,%s,%s,%s,%s)",
                             (qid,batch_id,name,i,opens_at+timedelta(minutes=3)))
        sent = api("sendMessage", chat_id=chat_id, text="Подготавливаю очередь…")
        with db() as conn:
            conn.execute("UPDATE batches SET message_id=%s WHERE id=%s", (sent["message_id"], batch_id))
        for old_id in previous_ids:
            refresh_message(old_id)
        refresh_message(batch_id)
    elif command == "/shuffle":
        if not is_admin(user_id):
            api("sendMessage", chat_id=chat_id, text="Эта команда доступна только администраторам.")
            return
        import shlex
        try: args = shlex.split(text[command_len:])
        except ValueError: args=[]
        with db() as conn:
            if args:
                batch = conn.execute("SELECT * FROM batches WHERE chat_id=%s AND mode='multi' ORDER BY created_at DESC LIMIT 1", (chat_id,)).fetchone()
            else:
                batch = conn.execute("SELECT * FROM batches WHERE chat_id=%s AND mode='single' ORDER BY created_at DESC LIMIT 1", (chat_id,)).fetchone()
            if not batch:
                api("sendMessage", chat_id=chat_id, text="Не найдена подходящая очередь. Сначала создайте её командой /queue или /queues.")
                return
            queues = conn.execute("SELECT * FROM queues WHERE batch_id=%s ORDER BY sort_order", (batch["id"],)).fetchall()
            target = next((q for q in queues if q["name"].casefold()==" ".join(args).casefold()), None) if args else queues[0]
            if not target:
                api("sendMessage", chat_id=chat_id, text="Очередь с таким названием не найдена.")
                return
            ids = conn.execute("SELECT id FROM participants WHERE queue_id=%s AND lane='main'", (target["id"],)).fetchall()
            shuffled = [x["id"] for x in ids]; random.SystemRandom().shuffle(shuffled)
            for pos,pid in enumerate(shuffled, start=4):
                conn.execute("UPDATE participants SET position=%s WHERE id=%s", (pos,pid))
            batch_id=str(batch["id"])
        refresh_message(batch_id)

@app.get("/api/state")
async def state(request: Request, token: str):
    init = validate_init_data(request.headers.get("X-Telegram-Init-Data", ""))
    if not init or "user" not in init or init.get("start_param") != token:
        raise HTTPException(401, "Telegram authorization failed")
    create_schema()
    try:
        batch_id = str(UUID(token))
    except Exception:
        raise HTTPException(400, "Invalid queue token")
    user = json.loads(init["user"])
    with db() as conn:
        batch, queues = batch_view(conn, batch_id)
        if not batch: raise HTTPException(404, "Queue not found")
        now = datetime.now(timezone.utc)
        can_join = now >= batch["opens_at"] and batch["status"] == "active"
        for q in queues:
            mine = any(int(p["user_id"]) == int(user["id"]) for p in q["first"]+q["main"])
            q["mine"] = mine
            q["can_join"] = can_join and q["status"] == "active"
            q["first_open"] = (q["first_open"] and q["can_join"]
                               and q["first_deadline"] > now and len(q["first"]) < 3)
        return {"batch_id": batch_id, "exclusive": batch["exclusive"], "can_join": can_join, "queues": queues,
                "user_id": user["id"]}

@app.post("/api/action")
async def action(request: Request):
    init = validate_init_data(request.headers.get("X-Telegram-Init-Data", ""))
    if not init or "user" not in init:
        raise HTTPException(401, "Telegram authorization failed")
    create_schema()
    body = await request.json()
    user = json.loads(init["user"])
    action_name = body.get("action")
    queue_id = body.get("queue_id")
    if action_name not in ("first", "main", "leave"):
        raise HTTPException(400, "Unknown action")
    batch_id = None
    with db() as conn:
        with conn.transaction():
            q = conn.execute("""SELECT q.*,b.id AS batch_id,b.chat_id,b.message_id,b.opens_at,b.status AS batch_status,b.exclusive
                                FROM queues q JOIN batches b ON b.id=q.batch_id WHERE q.id=%s FOR UPDATE OF q,b""",
                             (queue_id,)).fetchone()
            if not q: raise HTTPException(404, "Queue not found")
            batch_id=str(q["batch_id"])
            uid=int(user["id"])
            existing = conn.execute("SELECT * FROM participants WHERE queue_id=%s AND user_id=%s", (queue_id,uid)).fetchone()
            if action_name == "leave":
                if existing:
                    conn.execute("DELETE FROM participants WHERE id=%s", (existing["id"],))
                    # Compact positions in both lanes after deletion.
                    first = conn.execute("SELECT id FROM participants WHERE queue_id=%s AND lane='first' ORDER BY position,created_at", (queue_id,)).fetchall()
                    for pos,p in enumerate(first,start=1):
                        conn.execute("UPDATE participants SET position=%s WHERE id=%s", (pos,p["id"]))
                    main = conn.execute("SELECT id FROM participants WHERE queue_id=%s AND lane='main' ORDER BY position,created_at", (queue_id,)).fetchall()
                    for pos,p in enumerate(main,start=4):
                        conn.execute("UPDATE participants SET position=%s WHERE id=%s", (pos,p["id"]))
            else:
                if existing: raise HTTPException(409, "Вы уже записаны в эту очередь.")
                if q["batch_status"] != "active" or q["status"] != "active" or datetime.now(timezone.utc) < q["opens_at"]:
                    raise HTTPException(409, "Запись ещё не открыта или уже закрыта.")
                if q["exclusive"]:
                    other = conn.execute("""SELECT p.id FROM participants p JOIN queues oq ON oq.id=p.queue_id
                                             WHERE oq.batch_id=%s AND p.user_id=%s LIMIT 1""", (q["batch_id"],uid)).fetchone()
                    if other: raise HTTPException(409, "При выбранном режиме можно записаться только в одну очередь.")
                if action_name == "first":
                    count = conn.execute("SELECT count(*) AS n FROM participants WHERE queue_id=%s AND lane='first'", (queue_id,)).fetchone()["n"]
                    if not q["first_open"] or q["first_deadline"] <= datetime.now(timezone.utc) or count >= 3:
                        raise HTTPException(409, "Первая тройка уже закрыта.")
                    conn.execute("INSERT INTO participants(queue_id,user_id,display_name,lane,position) VALUES(%s,%s,%s,'first',%s)",
                                 (queue_id,uid,user_label(user),count+1))
                    if count+1 >= 3:
                        conn.execute("UPDATE queues SET first_open=FALSE WHERE id=%s", (queue_id,))
                else:
                    pos=conn.execute("SELECT COALESCE(MAX(position),3)+1 AS n FROM participants WHERE queue_id=%s AND lane='main'", (queue_id,)).fetchone()["n"]
                    conn.execute("INSERT INTO participants(queue_id,user_id,display_name,lane,position) VALUES(%s,%s,%s,'main',%s)",
                                 (queue_id,uid,user_label(user),pos))
    refresh_message(batch_id)
    return {"ok": True}

@app.get("/api/cron")
async def cron(request: Request):
    if not CRON_SECRET or request.headers.get("Authorization") != f"Bearer {CRON_SECRET}":
        raise HTTPException(401, "unauthorized")
    create_schema()
    changed=set()
    now=datetime.now(timezone.utc)
    with db() as conn:
        # Due first-three deadlines: lock rows to avoid concurrent cron races.
        due=conn.execute("""SELECT q.id,q.batch_id FROM queues q JOIN batches b ON b.id=q.batch_id
                            WHERE q.first_open=TRUE AND q.first_deadline<=%s AND q.status='active'
                              AND b.status='active' FOR UPDATE OF q,b""",(now,)).fetchall()
        for q in due:
            first_count=conn.execute("SELECT count(*) AS n FROM participants WHERE queue_id=%s AND lane='first'",(q["id"],)).fetchone()["n"]
            vacancies=max(0,3-first_count)
            if vacancies:
                main=conn.execute("SELECT id,user_id,display_name FROM participants WHERE queue_id=%s AND lane='main' ORDER BY position,created_at LIMIT %s",
                                  (q["id"],vacancies)).fetchall()
                for i,p in enumerate(main, start=first_count+1):
                    conn.execute("UPDATE participants SET lane='first',position=%s WHERE id=%s",(i,p["id"]))
                remaining=conn.execute("SELECT id FROM participants WHERE queue_id=%s AND lane='main' ORDER BY position,created_at",(q["id"],)).fetchall()
                for pos,p in enumerate(remaining,start=4):
                    conn.execute("UPDATE participants SET position=%s WHERE id=%s",(pos,p["id"]))
            conn.execute("UPDATE queues SET first_open=FALSE WHERE id=%s",(q["id"],))
            changed.add(str(q["batch_id"]))
        # Re-render scheduled announcements when their opening time arrives.
        active_batches=conn.execute("SELECT id FROM batches WHERE status='active'",()).fetchall()
        changed.update(str(x["id"]) for x in active_batches)
    for bid in changed: refresh_message(bid)
    return {"ok":True,"updated":len(changed)}
