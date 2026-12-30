import os
import json
import datetime
import urllib.request
import urllib.parse

BOT_TOKEN = os.environ.get("BOT_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN") or "9117058855:AAH-vvMtPcwfYEiGYS8eARjyLMyW-X18dLQ"
OWNER_ID = int(os.environ.get("OWNER_ID", "5323214584"))
DATABASE_URL = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL") or ""
KPAY_NAME = "Zon Yadanar Moe"
KPAY_PHONE = "09960189867"

def tg(method, data):
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{BOT_TOKEN}/{method}",
        data=json.dumps(data).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as e:
        return {"ok": False, "error": str(e)}

def db(sql, params=None):
    if not DATABASE_URL:
        return []
    host = urllib.parse.urlparse(DATABASE_URL).hostname
    req = urllib.request.Request(
        f"https://{host}/sql",
        data=json.dumps({"query": sql, "params": params or []}).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Neon-Connection-String": DATABASE_URL
        },
        method="POST"
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode("utf-8")).get("rows", [])

def init_db():
    if not DATABASE_URL:
        return
    db("CREATE TABLE IF NOT EXISTS users (user_id BIGINT PRIMARY KEY, username TEXT, balance INTEGER DEFAULT 0)")
    db("CREATE TABLE IF NOT EXISTS products (id SERIAL PRIMARY KEY, name TEXT UNIQUE NOT NULL, price INTEGER NOT NULL)")
    db("CREATE TABLE IF NOT EXISTS stocks (id SERIAL PRIMARY KEY, product_id INTEGER REFERENCES products(id) ON DELETE CASCADE, content TEXT NOT NULL)")
    db("CREATE TABLE IF NOT EXISTS sales (id SERIAL PRIMARY KEY, user_id BIGINT, product_name TEXT, price INTEGER, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")

def get_bal(uid):
    r = db("SELECT balance FROM users WHERE user_id=$1", [uid])
    return int(r[0]["balance"]) if r else 0

def report_text():
    r = db("SELECT COUNT(*) AS cnt, COALESCE(SUM(price), 0) AS total FROM sales WHERE created_at >= CURRENT_DATE")
    cnt = int(r[0]["cnt"]) if r else 0
    total = int(r[0]["total"]) if r else 0
    return f"📊 **နေ့စဉ်အရောင်းစာရင်း ({datetime.date.today()})**\n\n🛒 ရောင်းရ: {cnt} ခု\n💰 စုစုပေါင်း: **{total:,} Ks**"

def send_start(cid, u):
    db(
        "INSERT INTO users (user_id, username) VALUES ($1, $2) ON CONFLICT (user_id) DO NOTHING",
        [u["id"], u.get("username") or u.get("first_name") or "User"]
    )
    kb = [
        [
            {"text": "🛒 ပစ္စည်းဝယ်မယ်", "callback_data": "shop"},
            {"text": "💳 ငွေဖြည့်မယ် (KPay)", "callback_data": "topup"}
        ],
        [{"text": "👤 ကိုယ်ရေးအကျဉ်း", "callback_data": "profile"}]
    ]
    if u["id"] == OWNER_ID:
        kb.append([{"text": "⚙️ Admin Panel", "callback_data": "admin"}])
    tg("sendMessage", {
        "chat_id": cid,
        "text": f"👋 မင်္ဂလာပါ {u.get('first_name', '')}!\n\n💰 လက်ကျန်ငွေ: **{get_bal(u['id']):,} Ks**",
        "parse_mode": "Markdown",
        "reply_markup": {"inline_keyboard": kb}
    })

def handle_update(upd):
    init_db()
    if "message" in upd:
        m = upd["message"]
        cid = m["chat"]["id"]
        u = m["from"]
        uid = u["id"]
        txt = m.get("text", "")

        if "photo" in m:
            db(
                "INSERT INTO users (user_id, username) VALUES ($1, $2) ON CONFLICT (user_id) DO NOTHING",
                [uid, u.get("first_name", "User")]
            )
            tg("sendPhoto", {
                "chat_id": OWNER_ID,
                "photo": m["photo"][-1]["file_id"],
                "caption": f"🧾 **ငွေဖြည့်ပြေစာ**\n👤 {u.get('first_name', '')}\n🆔 `{uid}`\n`/addbal {uid} 1000`",
                "parse_mode": "Markdown",
                "reply_markup": {"inline_keyboard": [[{"text": "❌ Cancel", "callback_data": f"cancel_topup_{uid}"}]]}
            })
            tg("sendMessage", {"chat_id": cid, "text": "✅ ပြေစာလက်ခံရရှိပါပြီ။ Admin စစ်ဆေးပြီး ငွေထည့်ပေးပါမယ်။"})
            return

        if txt.startswith("/start"):
            send_start(cid, u)
        elif txt.startswith("/addproduct") and uid == OWNER_ID:
            try:
                n, p = txt.split(" ", 1)[1].split("|")
                r = db("INSERT INTO products (name, price) VALUES ($1, $2) RETURNING id", [n.strip(), int(p.strip())])
                tg("sendMessage", {"chat_id": cid, "text": f"✅ ID: `{r[0]['id']}` | {n.strip()} - {int(p.strip()):,} Ks", "parse_mode": "Markdown"})
            except Exception as e:
                tg("sendMessage", {"chat_id": cid, "text": f"❌ `/addproduct Netflix 1M | 5000`\n({e})", "parse_mode": "Markdown"})
        elif txt.startswith("/addstock") and uid == OWNER_ID:
            try:
                pid, c = txt.split(" ", 1)[1].split("|", 1)
                db("INSERT INTO stocks (product_id, content) VALUES ($1, $2)", [int(pid.strip()), c.strip()])
                tg("sendMessage", {"chat_id": cid, "text": f"✅ Product ID `{pid.strip()}` Stock ထည့်ပြီးပါပြီ။", "parse_mode": "Markdown"})
            except Exception as e:
                tg("sendMessage", {"chat_id": cid, "text": f"❌ `/addstock 1 | email:pass`\n({e})", "parse_mode": "Markdown"})
        elif txt.startswith("/addbal") and uid == OWNER_ID:
            try:
                _, t, a = txt.split()
                t, a = int(t), int(a)
                db("INSERT INTO users (user_id, balance) VALUES ($1, $2) ON CONFLICT (user_id) DO UPDATE SET balance = users.balance + $2", [t, a])
                tg("sendMessage", {"chat_id": cid, "text": f"✅ User `{t}` ကို {a:,} Ks ထည့်ပြီးပါပြီ။", "parse_mode": "Markdown"})
                tg("sendMessage", {"chat_id": t, "text": f"🎉 သင့်အကောင့်ထဲသို့ **{a:,} Ks** ငွေဖြည့်ပြီးပါပြီ!", "parse_mode": "Markdown"})
            except Exception as e:
                tg("sendMessage", {"chat_id": cid, "text": f"❌ `/addbal 123456 5000`\n({e})", "parse_mode": "Markdown"})
        elif txt.startswith("/report") and uid == OWNER_ID:
            tg("sendMessage", {"chat_id": cid, "text": report_text(), "parse_mode": "Markdown"})

    elif "callback_query" in upd:
        cb = upd["callback_query"]
        cbid = cb["id"]
        uid = cb["from"]["id"]
        cid = cb["message"]["chat"]["id"]
        mid = cb["message"]["message_id"]
        d = cb["data"]

        if d == "shop":
            ps = db("SELECT p.id, p.name, p.price, COUNT(s.id) AS sc FROM products p LEFT JOIN stocks s ON p.id = s.product_id GROUP BY p.id ORDER BY p.id")
            if not ps:
                tg("answerCallbackQuery", {"callback_query_id": cbid, "text": "လောလောဆယ် ပစ္စည်းမရှိသေးပါ။"})
                return
            kb = [[{"text": f"{p['name']} - {int(p['price']):,} Ks (Stock: {p['sc']})", "callback_data": f"buy_{p['id']}"}] for p in ps]
            kb.append([{"text": "🔙 နောက်သို့", "callback_data": "home"}])
            tg("editMessageText", {"chat_id": cid, "message_id": mid, "text": "🛒 ဝယ်ယူလိုသော ပစ္စည်းကို ရွေးပါ:", "reply_markup": {"inline_keyboard": kb}})

        elif d.startswith("buy_"):
            pid = int(d.split("_")[1])
            ps = db("SELECT id, name, price FROM products WHERE id=$1", [pid])
            ss = db("SELECT id, content FROM stocks WHERE product_id=$1 ORDER BY id LIMIT 1", [pid])
            if not ps or not ss:
                tg("answerCallbackQuery", {"callback_query_id": cbid, "text": "❌ Stock ကုန်နေပါပြီ။", "show_alert": True})
                return
            price = int(ps[0]["price"])
            if get_bal(uid) < price:
                tg("answerCallbackQuery", {"callback_query_id": cbid, "text": "❌ လက်ကျန်ငွေ မလုံလောက်ပါ။", "show_alert": True})
                return
            db("UPDATE users SET balance = balance - $1 WHERE user_id = $2", [price, uid])
            db("DELETE FROM stocks WHERE id = $1", [ss[0]["id"]])
            db("INSERT INTO sales (user_id, product_name, price) VALUES ($1, $2, $3)", [uid, ps[0]["name"], price])
            tg("answerCallbackQuery", {"callback_query_id": cbid, "text": "✅ ဝယ်ယူမှု အောင်မြင်ပါတယ်!"})
            tg("sendMessage", {"chat_id": cid, "text": f"✅ **ဝယ်ယူမှု အောင်မြင်ပါတယ်!**\n\n📦 `{ps[0]['name']}` ({price:,} Ks)\n🔑 `{ss[0]['content']}`", "parse_mode": "Markdown"})

        elif d == "topup":
            tg("editMessageText", {
                "chat_id": cid, "message_id": mid,
                "text": f"💳 **KPay**\n📱 `{KPAY_PHONE}`\n👤 `{KPAY_NAME}`\n\nငွေလွှဲပြီး ပြေစာပုံပို့ပေးပါ။",
                "parse_mode": "Markdown",
                "reply_markup": {"inline_keyboard": [[{"text": "🔙 နောက်သို့", "callback_data": "home"}]]}
            })

        elif d == "profile":
            tg("editMessageText", {
                "chat_id": cid, "message_id": mid,
                "text": f"👤 **Profile**\n🆔 `{uid}`\n💰 **{get_bal(uid):,} Ks**",
                "parse_mode": "Markdown",
                "reply_markup": {"inline_keyboard": [[{"text": "🔙 နောက်သို့", "callback_data": "home"}]]}
            })

        elif d == "admin" and uid == OWNER_ID:
            tg("editMessageText", {
                "chat_id": cid, "message_id": mid,
                "text": "⚙️ **Admin**\n• `/addproduct နာမည် | ဈေး`\n• `/addstock ID | Info`\n• `/addbal UserID ငွေ`\n• `/report`",
                "parse_mode": "Markdown"
            })

        elif d == "home":
            tg("deleteMessage", {"chat_id": cid, "message_id": mid})
            send_start(cid, cb["from"])

        elif d.startswith("cancel_topup_") and uid == OWNER_ID:
            t = int(d.split("_")[2])
            tg("editMessageCaption", {"chat_id": cid, "message_id": mid, "caption": "❌ ပယ်ဖျက်လိုက်ပါပြီ။"})
            tg("sendMessage", {"chat_id": t, "text": "❌ သင့်ငွေဖြည့်ပြေစာကို Admin မှ ပယ်ဖျက်လိုက်ပါတယ်။"})

def app(environ, start_response):
    method = environ.get("REQUEST_METHOD", "GET")
    path = environ.get("PATH_INFO", "/")
    host = environ.get("HTTP_HOST", "annapre.vercel.app")

    if method == "POST":
        length = int(environ.get("CONTENT_LENGTH") or 0)
        body = environ["wsgi.input"].read(length).decode("utf-8") if length > 0 else "{}"
        try:
            handle_update(json.loads(body))
        except Exception as e:
            print("Update Error:", e)
        start_response("200 OK", [("Content-Type", "application/json")])
        return [b'{"ok":true}']

    if path == "/api/set_webhook":
        res = tg("setWebhook", {"url": f"https://{host}/api/webhook"})
        out = json.dumps({"status": "Webhook set", "telegram": res}).encode("utf-8")
    elif path == "/api/cron":
        tg("sendMessage", {"chat_id": OWNER_ID, "text": report_text(), "parse_mode": "Markdown"})
        out = b'{"status":"Daily report sent"}'
    else:
        out = b'{"status":"Bot is running on Vercel + Neon!"}'

    start_response("200 OK", [("Content-Type", "application/json")])
    return [out]
