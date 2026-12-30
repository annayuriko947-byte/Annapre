import os
import json
import datetime
import urllib.request
import urllib.parse
from http.server import BaseHTTPRequestHandler

# ================= CONFIG =================
BOT_TOKEN = os.environ.get("BOT_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN") or "9117058855:AAH-vvMtPcwfYEiGYS8eARjyLMyW-X18dLQ"
OWNER_ID = int(os.environ.get("OWNER_ID", "5323214584"))
DATABASE_URL = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL") or ""

KPAY_NAME = "Zon Yadanar Moe"
KPAY_PHONE = "09960189867"

# ================= TELEGRAM API =================
def tg(method, data):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    req = urllib.request.Request(
        url,
        data=json.dumps(data).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as res:
            return json.loads(res.read().decode("utf-8"))
    except Exception as e:
        print("TG Error:", method, e)
        return {"ok": False, "error": str(e)}

# ================= NEON HTTP SQL =================
def db_query(sql, params=None):
    if not DATABASE_URL:
        return []
    host = urllib.parse.urlparse(DATABASE_URL).hostname
    url = f"https://{host}/sql"
    body = {"query": sql, "params": params or []}
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Neon-Connection-String": DATABASE_URL
        },
        method="POST"
    )
    with urllib.request.urlopen(req, timeout=10) as res:
        return json.loads(res.read().decode("utf-8")).get("rows", [])

def init_db():
    if not DATABASE_URL:
        return
    db_query("CREATE TABLE IF NOT EXISTS users (user_id BIGINT PRIMARY KEY, username TEXT, balance INTEGER DEFAULT 0)")
    db_query("CREATE TABLE IF NOT EXISTS products (id SERIAL PRIMARY KEY, name TEXT UNIQUE NOT NULL, price INTEGER NOT NULL)")
    db_query("CREATE TABLE IF NOT EXISTS stocks (id SERIAL PRIMARY KEY, product_id INTEGER REFERENCES products(id) ON DELETE CASCADE, content TEXT NOT NULL)")
    db_query("CREATE TABLE IF NOT EXISTS sales (id SERIAL PRIMARY KEY, user_id BIGINT, product_name TEXT, price INTEGER, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")

def ensure_user(user):
    uid = user["id"]
    uname = user.get("username") or user.get("first_name") or "User"
    db_query(
        "INSERT INTO users (user_id, username) VALUES ($1, $2) ON CONFLICT (user_id) DO NOTHING",
        [uid, uname]
    )

def get_balance(uid):
    rows = db_query("SELECT balance FROM users WHERE user_id = $1", [uid])
    return int(rows[0]["balance"]) if rows else 0

def get_daily_report():
    rows = db_query("SELECT COUNT(*) AS cnt, COALESCE(SUM(price), 0) AS total FROM sales WHERE created_at >= CURRENT_DATE")
    cnt = int(rows[0]["cnt"]) if rows else 0
    total = int(rows[0]["total"]) if rows else 0
    today = datetime.date.today().strftime("%Y-%m-%d")
    return f"📊 **နေ့စဉ်အရောင်းစာရင်း ({today})**\n\n🛒 ရောင်းရအရေအတွက်: {cnt} ခု\n💰 စုစုပေါင်းရောင်းရငွေ: **{total:,} Ks**"

def send_start(chat_id, user):
    ensure_user(user)
    bal = get_balance(user["id"])
    kb = [
        [
            {"text": "🛒 ပစ္စည်းဝယ်မယ်", "callback_data": "shop"},
            {"text": "💳 ငွေဖြည့်မယ် (KPay)", "callback_data": "topup"}
        ],
        [{"text": "👤 ကိုယ်ရေးအကျဉ်း", "callback_data": "profile"}]
    ]
    if user["id"] == OWNER_ID:
        kb.append([{"text": "⚙️ Admin Panel", "callback_data": "admin"}])
    tg("sendMessage", {
        "chat_id": chat_id,
        "text": f"👋 မင်္ဂလာပါ {user.get('first_name', '')}!\n\n💰 လက်ကျန်ငွေ: **{bal:,} Ks**\n\nအောက်ကခလုတ်များကို ရွေးချယ်အသုံးပြုနိုင်ပါတယ်။",
        "parse_mode": "Markdown",
        "reply_markup": {"inline_keyboard": kb}
    })

# ================= BOT LOGIC =================
def process_update(update):
    init_db()
    if "message" in update:
        msg = update["message"]
        chat_id = msg["chat"]["id"]
        user = msg["from"]
        uid = user["id"]
        text = msg.get("text", "")

        if "photo" in msg:
            ensure_user(user)
            file_id = msg["photo"][-1]["file_id"]
            tg("sendPhoto", {
                "chat_id": OWNER_ID,
                "photo": file_id,
                "caption": f"🧾 **ငွေဖြည့်ပြေစာအသစ်**\n👤 User: {user.get('first_name', '')}\n🆔 ID: `{uid}`\n\nငွေထည့်ပေးရန်:\n`/addbal {uid} 1000`",
                "parse_mode": "Markdown",
                "reply_markup": {"inline_keyboard": [[{"text": "❌ Cancel", "callback_data": f"cancel_topup_{uid}"}]]}
            })
            tg("sendMessage", {"chat_id": chat_id, "text": "✅ ပြေစာလက်ခံရရှိပါပြီ။ Admin စစ်ဆေးပြီး ခဏအတွင်း ငွေထည့်ပေးပါမယ်။"})
            return

        if text.startswith("/start"):
            send_start(chat_id, user)
        elif text.startswith("/addproduct") and uid == OWNER_ID:
            try:
                name, price = text.split(" ", 1)[1].split("|")
                rows = db_query("INSERT INTO products (name, price) VALUES ($1, $2) RETURNING id", [name.strip(), int(price.strip())])
                tg("sendMessage", {"chat_id": chat_id, "text": f"✅ ထည့်ပြီးပါပြီ!\nID: `{rows[0]['id']}` | {name.strip()} - {int(price.strip()):,} Ks", "parse_mode": "Markdown"})
            except Exception as e:
                tg("sendMessage", {"chat_id": chat_id, "text": f"❌ ပုံစံမှားနေပါတယ်:\n`/addproduct Netflix 1M | 5000`\n({e})", "parse_mode": "Markdown"})
        elif text.startswith("/addstock") and uid == OWNER_ID:
            try:
                pid, content = text.split(" ", 1)[1].split("|", 1)
                db_query("INSERT INTO stocks (product_id, content) VALUES ($1, $2)", [int(pid.strip()), content.strip()])
                tg("sendMessage", {"chat_id": chat_id, "text": f"✅ Product ID `{pid.strip()}` အတွက် Stock ထည့်ပြီးပါပြီ။", "parse_mode": "Markdown"})
            except Exception as e:
                tg("sendMessage", {"chat_id": chat_id, "text": f"❌ ပုံစံမှားနေပါတယ်:\n`/addstock 1 | email:pass`\n({e})", "parse_mode": "Markdown"})
        elif text.startswith("/addbal") and uid == OWNER_ID:
            try:
                _, t_uid, amt = text.split()
                t_
