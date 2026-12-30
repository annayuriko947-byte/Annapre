import os
import ssl
import datetime
from urllib.parse import urlparse
import pg8000.dbapi
from fastapi import FastAPI, Request
import telebot
from telebot import types

# ================= CONFIG =================
BOT_TOKEN = os.environ.get("BOT_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN") or "9117058855:AAH-vvMtPcwfYEiGYS8eARjyLMyW-X18dLQ"
OWNER_ID = int(os.environ.get("OWNER_ID", "5323214584"))
DATABASE_URL = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL")

KPAY_NAME = "Zon Yadanar Moe"
KPAY_PHONE = "09960189867"

bot = telebot.TeleBot(BOT_TOKEN, threaded=False)
app = FastAPI()

# ================= DATABASE =================
def get_db():
    url = urlparse(DATABASE_URL)
    ssl_ctx = ssl.create_default_context()
    return pg8000.dbapi.connect(
        user=url.username,
        password=url.password,
        host=url.hostname,
        port=url.port or 5432,
        database=url.path.lstrip("/"),
        ssl_context=ssl_ctx
    )

def init_db():
    if not DATABASE_URL:
        return
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id BIGINT PRIMARY KEY,
            username TEXT,
            balance INTEGER DEFAULT 0
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id SERIAL PRIMARY KEY,
            name TEXT UNIQUE NOT NULL,
            price INTEGER NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS stocks (
            id SERIAL PRIMARY KEY,
            product_id INTEGER REFERENCES products(id) ON DELETE CASCADE,
            content TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS sales (
            id SERIAL PRIMARY KEY,
            user_id BIGINT,
            product_name TEXT,
            price INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    cur.close()
    conn.close()

try:
    init_db()
except Exception as e:
    print("DB Init Error:", e)

def ensure_user(user):
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO users (user_id, username) VALUES (%s, %s) ON CONFLICT (user_id) DO NOTHING",
        (user.id, user.username or user.first_name)
    )
    conn.commit()
    cur.close()
    conn.close()

def get_balance(user_id):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT balance FROM users WHERE user_id = %s", (user_id,))
    row = cur.fetchone()
    cur.close()
    conn.close()
    return row[0] if row else 0

# ================= USER COMMANDS =================
@bot.message_handler(commands=["start"])
def cmd_start(message):
    ensure_user(message.from_user)
    bal = get_balance(message.from_user.id)
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("🛒 ပစ္စည်းဝယ်မယ်", callback_data="shop"),
        types.InlineKeyboardButton("💳 ငွေဖြည့်မယ် (KPay)", callback_data="topup"),
        types.InlineKeyboardButton("👤 ကိုယ်ရေးအကျဉ်း", callback_data="profile")
    )
    if message.from_user.id == OWNER_ID:
        markup.add(types.InlineKeyboardButton("⚙️ Admin Panel", callback_data="admin"))
    bot.send_message(
        message.chat.id,
        f"👋 မင်္ဂလာပါ {message.from_user.first_name}!\n\n💰 လက်ကျန်ငွေ: **{bal:,} Ks**\n\nအောက်ကခလုတ်များကို ရွေးချယ်အသုံးပြုနိုင်ပါတယ်။",
        parse_mode="Markdown",
        reply_markup=markup
    )

@bot.callback_query_handler(func=lambda call: True)
def handle_callbacks(call):
    uid = call.from_user.id
    data = call.data

    if data == "shop":
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            SELECT p.id, p.name, p.price, COUNT(s.id) AS stock_count
            FROM products p
            LEFT JOIN stocks s ON p.id = s.product_id
            GROUP BY p.id ORDER BY p.id
        """)
        products = cur.fetchall()
        cur.close()
        conn.close()

        markup = types.InlineKeyboardMarkup(row_width=1)
        if not products:
            bot.answer_callback_query(call.id, "လောလောဆယ် ပစ္စည်းမရှိသေးပါ။")
            return
        for p in products:
            markup.add(types.InlineKeyboardButton(
                f"{p[1]} - {p[2]:,} Ks (Stock: {p[3]})",
                callback_data=f"buy_{p[0]}"
            ))
        markup.add(types.InlineKeyboardButton("🔙 နောက်သို့", callback_data="home"))
        bot.edit_message_text("🛒 ဝယ်ယူလိုသော ပစ္စည်းကို ရွေးပါ:", call.message.chat.id, call.message.message_id, reply_markup=markup)

    elif data.startswith("buy_"):
        pid = int(data.split("_")[1])
        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT id, name, price FROM products WHERE id = %s", (pid,))
        prod = cur.fetchone()
        cur.execute("SELECT id, content FROM stocks WHERE product_id = %s ORDER BY id LIMIT 1", (pid,))
        stock = cur.fetchone()
        cur.execute("SELECT balance FROM users WHERE user_id = %s", (uid,))
        user = cur.fetchone()

        if not prod or not stock:
            cur.close()
            conn.close()
            bot.answer_callback_query(call.id, "❌ Stock ကုန်နေပါပြီ။", show_alert=True)
            return

        if not user or user[0] < prod[2]:
            cur.close()
            conn.close()
            bot.answer_callback_query(call.id, "❌ လက်ကျန်ငွေ မလုံလောက်ပါ။ ငွေအရင်ဖြည့်ပါ။", show_alert=True)
            return

        cur.execute("UPDATE users SET balance = balance - %s WHERE user_id = %s", (prod[2], uid))
        cur.execute("DELETE FROM stocks WHERE id = %s", (stock[0],))
        cur.execute("INSERT INTO sales (user_id, product_name, price) VALUES (%s, %s, %s)", (uid, prod[1], prod[2]))
        conn.commit()
        cur.close()
        conn.close()

        bot.answer_callback_query(call.id, "✅ ဝယ်ယူမှု အောင်မြင်ပါတယ်!")
        bot.send_message(
            call.message.chat.id,
            f"✅ **ဝယ်ယူမှု အောင်မြင်ပါတယ်!**\n\n📦 ပစ္စည်း: `{prod[1]}`\n💵 ကျသင့်ငွေ: {prod[2]:,} Ks\n\n🔑 Account / Code:\n`{stock[1]}`",
            parse_mode="Markdown"
        )

    elif data == "topup":
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("🔙 နောက်သို့", callback_data="home"))
        bot.edit_message_text(
            f"💳 **KPay ဖြင့် ငွေဖြည့်ရန်**\n\n📱 ဖုန်းနံပါတ်: `{KPAY_PHONE}`\n👤 နာမည်: `{KPAY_NAME}`\n\nငွေလွှဲပြီးပါက **ပြေစာပုံ (Screenshot)** ကို ဒီ Chat ထဲ တိုက်ရိုက်ပို့ပေးပါ။ Admin စစ်ဆေးပြီး ငွေထည့်ပေးပါမယ်။",
            call.message.chat.id,
            call.message.message_id,
            parse_mode="Markdown",
            reply_markup=markup
        )

    elif data == "profile":
        bal = get_balance(uid)
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("🔙 နောက်သို့", callback_data="home"))
        bot.edit_message_text(
            f"👤 **Profile**\n\n🆔 ID: `{uid}`\n💰 လက်ကျန်ငွေ: **{bal:,} Ks**",
            call.message.chat.id,
            call.message.message_id,
            parse_mode="Markdown",
            reply_markup=markup
        )

    elif data == "admin" and uid == OWNER_ID:
        text = (
            "⚙️ **Admin Commands**\n\n"
            "• `/addproduct နာမည် | ဈေးနှုန်း`\n"
            "• `/addstock ProductID | AccountInfo`\n"
            "• `/addbal UserID ငွေပမာဏ`\n"
            "• `/report` - ယနေ့အရောင်းစာရင်းကြည့်ရန်"
        )
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, parse_mode="Markdown")

    elif data == "home":
        bot.delete_message(call.message.chat.id, call.message.message_id)
        cmd_start(call.message)

    elif data.startswith("cancel_topup_") and uid == OWNER_ID:
        target_id = int(data.split("_")[2])
        bot.edit_message_caption("❌ ငွေဖြည့်မှု ပယ်ဖျက်လိုက်ပါပြီ။", call.message.chat.id, call.message.message_id)
        bot.send_message(target_id, "❌ သင့်ငွေဖြည့်ပြေစာကို Admin မှ ပယ်ဖျက်လိုက်ပါတယ်။")

# ================= RECEIPT FORWARDING =================
@bot.message_handler(content_types=["photo"])
def handle_receipt(message):
    ensure_user(message.from_user)
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("❌ Cancel", callback_data=f"cancel_topup_{message.from_user.id}"))
    bot.send_photo(
        OWNER_ID,
        message.photo[-1].file_id,
        caption=f"🧾 **ငွေဖြည့်ပြေစာအသစ်**\n👤 User: {message.from_user.first_name}\n🆔 ID: `{message.from_user.id}`\n\nငွေထည့်ပေးရန်:\n`/addbal {message.from_user.id} 1000`",
        parse_mode="Markdown",
        reply_markup=markup
    )
    bot.reply_to(message, "✅ ပြေစာလက်ခံရရှိပါပြီ။ Admin စစ်ဆေးပြီး ခဏအတွင်း ငွေထည့်ပေးပါမယ်။")

# ================= ADMIN COMMANDS =================
@bot.message_handler(commands=["addproduct"])
def cmd_addproduct(message):
    if message.from_user.id != OWNER_ID:
        return
    try:
        parts = message.text.split(" ", 1)[1].split("|")
        name = parts[0].strip()
        price = int(parts[1].strip())
        conn = get_db()
        cur = conn.cursor()
        cur.execute("INSERT INTO products (name, price) VALUES (%s, %s) RETURNING id", (name, price))
        pid = cur.fetchone()[0]
        conn.commit()
        cur.close()
        conn.close()
        bot.reply_to(message, f"✅ ထည့်ပြီးပါပြီ!\nID: `{pid}` | {name} - {price:,} Ks", parse_mode="Markdown")
    except Exception as e:
        bot.reply_to(message, f"❌ ပုံစံမှားနေပါတယ်:\n`/addproduct Netflix 1M | 5000`\n({e})", parse_mode="Markdown")

@bot.message_handler(commands=["addstock"])
def cmd_addstock(message):
    if message.from_user.id != OWNER_ID:
        return
    try:
        parts = message.text.split(" ", 1)[1].split("|", 1)
        pid = int(parts[0].strip())
        content = parts[1].strip()
        conn = get_db()
        cur = conn.cursor()
        cur.execute("INSERT INTO stocks (product_id, content) VALUES (%s, %s)", (pid, content))
        conn.commit()
        cur.close()
        conn.close()
        bot.reply_to(message, f"✅ Product ID `{pid}` အတွက် Stock ထည့်ပြီးပါပြီ။", parse_mode="Markdown")
    except Exception as e:
        bot.reply_to(message, f"❌ ပုံစံမှားနေပါတယ်:\n`/addstock 1 | email:pass`\n({e})", parse_mode="Markdown")

@bot.message_handler(commands=["addbal"])
def cmd_addbal(message):
    if message.from_user.id != OWNER_ID:
        return
    try:
        _, uid_str, amt_str = message.text.split()
        uid, amt = int(uid_str), int(amt_str)
        conn = get_db()
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO users (user_id, balance) VALUES (%s, %s) ON CONFLICT (user_id) DO UPDATE SET balance = users.balance + %s",
            (uid, amt, amt)
        )
        conn.commit()
        cur.close()
        conn.close()
        bot.reply_to(message, f"✅ User `{uid}` ကို {amt:,} Ks ထည့်ပေးပြီးပါပြီ။", parse_mode="Markdown")
        bot.send_message(uid, f"🎉 သင့်အကောင့်ထဲသို့ **{amt:,} Ks** ငွေဖြည့်ပြီးပါပြီ!", parse_mode="Markdown")
    except Exception as e:
        bot.reply_to(message, f"❌ ပုံစံမှားနေပါတယ်:\n`/addbal 123456789 5000`\n({e})", parse_mode="Markdown")

def get_daily_report_text():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*), COALESCE(SUM(price), 0) FROM sales WHERE created_at >= CURRENT_DATE")
    row = cur.fetchone()
    cur.close()
    conn.close()
    today = datetime.date.today().strftime("%Y-%m-%d")
    return f"📊 **နေ့စဉ်အရောင်းစာရင်း ({today})**\n\n🛒 ရောင်းရအရေအတွက်: {row[0]} ခု\n💰 စုစုပေါင်းရောင်းရငွေ: **{row[1]:,} Ks**"

@bot.message_handler(commands=["report"])
def cmd_report(message):
    if message.from_user.id != OWNER_ID:
        return
    bot.reply_to(message, get_daily_report_text(), parse_mode="Markdown")

# ================= FASTAPI ROUTES =================
@app.get("/")
def home():
    return {"status": "Bot is running on Vercel + Neon!"}

@app.post("/api/webhook")
async def webhook(request: Request):
    json_data = await request.json()
    update = telebot.types.Update.de_json(json_data)
    bot.process_new_updates([update])
    return {"ok": True}

@app.get("/api/set_webhook")
def set_webhook(request: Request):
    webhook_url = f"https://{request.headers.get('host')}/api/webhook"
    bot.remove_webhook()
    ok = bot.set_webhook(url=webhook_url)
    return {"status": "Webhook set successfully" if ok else "Failed", "url": webhook_url}

@app.get("/api/cron")
def cron_daily_report():
    bot.send_message(OWNER_ID, get_daily_report_text(), parse_mode="Markdown")
    return {"status": "Daily report sent"}
