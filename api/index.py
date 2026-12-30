import os
import datetime
import psycopg2
from psycopg2.extras import RealDictCursor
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
    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)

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
        );
        CREATE TABLE IF NOT EXISTS products (
            id SERIAL PRIMARY KEY,
            name TEXT UNIQUE NOT NULL,
            price INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS stocks (
            id SERIAL PRIMARY KEY,
            product_id INTEGER REFERENCES products(id) ON DELETE CASCADE,
            content TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sales (
            id SERIAL PRIMARY KEY,
            user_id BIGINT,
            product_name TEXT,
            price INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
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
    return row["balance"] if row else 0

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
            markup
