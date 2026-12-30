import os
import json
import asyncio
import datetime
import pytz
import psycopg2
from flask import Flask, request, jsonify
from telegram import Bot, Update, InlineKeyboardButton, InlineKeyboardMarkup

app = Flask(__name__)

# ================= CONFIGURATION =================
BOT_TOKEN = os.environ.get("BOT_TOKEN", "9117058855:AAH-vvMtPcwfYEiGYS8eARjyLMyW-X18dLQ")
OWNER_ID = int(os.environ.get("OWNER_ID", "5323214584"))
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "Yurikomavis")
DATABASE_URL = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL")
TIMEZONE = pytz.timezone("Asia/Yangon")

DEFAULT_MSG_EMOJIS = {
    "shop": "🛒",
    "wallet": "💰",
    "success": "✅",
    "note": "📌",
    "profile": "👤",
    "history": "📜",
    "box": "📦",
    "lock": "🔐",
}

DEFAULT_BTN_EMOJIS = {
    "btn_shop": ("🛒", "Buy Premium"),
    "btn_topup": ("💰", "Top Up Balance"),
    "btn_history": ("📜", "My History"),
    "btn_profile": ("👤", "My Account"),
    "btn_contact": ("📞", "Contact Admin"),
    "btn_owner": ("⚙️", "Owner Panel"),
    "btn_back": ("🔙", "Back"),
    "btn_addprod": ("➕", "Add Product"),
    "btn_delprod": ("➖", "Remove Product"),
    "btn_addstock": ("📦", "Add Stock"),
    "btn_stats": ("📊", "Stats"),
    "btn_editpay": ("💳", "Edit Payment"),
    "btn_editwelcome": ("📝", "Edit Welcome"),
    "btn_editemoji": ("✨", "Edit Emojis"),
    "btn_broadcast": ("📢", "Broadcast"),
    "btn_report": ("📅", "Daily Report"),
    "btn_accept": ("✅", "Accept"),
    "btn_cancel": ("❌", "Cancel"),
}


# ================= NEON POSTGRESQL DATABASE =================
def get_default_db():
    return {
        "users": {},
        "products": {},
        "daily_sales": {},
        "states": {},
        "settings": {
            "payment_info": (
                "💳 <b>KBZPay:</b> <code>09960189867</code> (Zon Yadanar Moe)\n\n"
                "ငွေလွှဲပြီးပါက ပြေစာပုံ (Screenshot) ပို့ပေးပါ။"
            ),
            "welcome_msg": (
                "✨ <b>Premium App Store မှ ကြိုဆိုပါတယ်</b> ✨\n\n"
                "အောက်ပါ Menu မှတစ်ဆင့် စိတ်ကြိုက်ဝယ်ယူနိုင်ပါတယ်။"
            ),
            "emojis": DEFAULT_MSG_EMOJIS.copy(),
            "btn_emojis": {},
        },
    }


def get_conn():
    return psycopg2.connect(DATABASE_URL, sslmode="require")


def load_db():
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS bot_store (
                    id INT PRIMARY KEY,
                    data JSONB NOT NULL
                )
                """
            )
            cur.execute("SELECT data FROM bot_store WHERE id = 1")
            row = cur.fetchone()
            if not row:
                default_db = get_default_db()
                cur.execute(
                    "INSERT INTO bot_store (id, data) VALUES (1, %s)",
                    (json.dumps(default_db, ensure_ascii=False),),
                )
                conn.commit()
                return default_db
            db = row[0]
            if isinstance(db, str):
                db = json.loads(db)
            db.setdefault("states", {})
            db.setdefault("daily_sales", {})
            db["settings"].setdefault("emojis", DEFAULT_MSG_EMOJIS.copy())
            db["settings"].setdefault("btn_emojis", {})
            return db
    finally:
        conn.close()


def save_db(data):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO bot_store (id, data) VALUES (1, %s)
                ON CONFLICT (id) DO UPDATE SET data = EXCLUDED.data
                """,
                (json.dumps(data, ensure_ascii=False),),
            )
            conn.commit()
    finally:
        conn.close()


def set_state(db, uid, step=None, temp=None):
    uid = str(uid)
    if step is None:
        db["states"].pop(uid, None)
    else:
        existing = db["states"].get(uid, {}).get("temp", {})
        if temp is not None:
            existing.update(temp)
        db["states"][uid] = {"step": step, "temp": existing}


def get_state(db, uid):
    return db["states"].get(str(uid))


def register_user(db, user):
    uid = str(user.id)
    if uid not in db["users"]:
        db["users"][uid] = {
            "username": user.username or user.first_name,
            "balance": 0,
            "history": [],
        }


# ================= EMOJI & BUTTON HELPERS =================
def get_emoji(db, key):
    return db["settings"].get("emojis", {}).get(key, DEFAULT_MSG_EMOJIS.get(key, "✨"))


def extract_custom_emoji_id(message):
    if message and message.entities:
        for ent in message.entities:
            if ent.type == "custom_emoji":
                return ent.custom_emoji_id
    return None


def make_btn(db, key, text=None, callback_data=None, url=None):
    default_icon, default_label = DEFAULT_BTN_EMOJIS.get(key, ("✨", ""))
    label = text if text is not None else default_label
    emoji_id = db["settings"].get("btn_emojis", {}).get(key)

    kwargs = {}
    if callback_data:
        kwargs["callback_data"] = callback_data
    if url:
        kwargs["url"] = url

    if emoji_id:
        return InlineKeyboardButton(label, icon_custom_emoji_id=emoji_id, **kwargs)
    return InlineKeyboardButton(f"{default_icon} {label}", **kwargs)


def main_menu_keyboard(db, user_id):
    keyboard = [
        [
            make_btn(db, "btn_shop", callback_data="menu_shop"),
            make_btn(db, "btn_topup", callback_data="menu_topup"),
        ],
        [
            make_btn(db, "btn_history", callback_data="menu_history"),
            make_btn(db, "btn_profile", callback_data="menu_profile"),
        ],
        [make_btn(db, "btn_contact", url=f"https://t.me/{ADMIN_USERNAME}")],
    ]
    if user_id == OWNER_ID:
        keyboard.append([make_btn(db, "btn_owner", callback_data="owner_panel")])
    return InlineKeyboardMarkup(keyboard)


def owner_panel_keyboard(db):
    return InlineKeyboardMarkup(
        [
            [
                make_btn(db, "btn_addprod", callback_data="op_addprod"),
                make_btn(db, "btn_delprod", callback_data="op_delprod"),
            ],
            [
                make_btn(db, "btn_addstock", callback_data="op_addstock"),
                make_btn(db, "btn_stats", callback_data="op_stats"),
            ],
            [
                make_btn(db, "btn_editpay", callback_data="op_editpay"),
                make_btn(db, "btn_editwelcome", callback_data="op_editwelcome"),
            ],
            [
                make_btn(db, "btn_editemoji", callback_data="op_editemoji"),
                make_btn(db, "btn_broadcast", callback_data="op_broadcast"),
            ],
            [
                make_btn(db, "btn_report", callback_data="op_report"),
                make_btn(db, "btn_back", text="Main Menu", callback_data="back_main"),
            ],
        ]
    )


def build_shop_markup(db):
    keyboard = []
    for pid, p in db["products"].items():
        stock_count = len(p["stock"])
        status_color = "🟢" if stock_count > 0 else "🔴"
        if p.get("emoji_id"):
            btn_text = f"{status_color} {p['name']} - {p['price']:,} Ks ({stock_count})"
            keyboard.append(
                [
                    InlineKeyboardButton(
                        btn_text,
                        callback_data=f"buy_{pid}",
                        icon_custom_emoji_id=p["emoji_id"],
                    )
                ]
            )
        else:
            btn_text = f"{status_color} {p['emoji']} {p['name']} - {p['price']:,} Ks ({stock_count})"
            keyboard.append([InlineKeyboardButton(btn_text, callback_data=f"buy_{pid}")])
    keyboard.append([make_btn(db, "btn_back", callback_data="back_main")])
    return InlineKeyboardMarkup(keyboard)


def build_stats_text(db):
    total_users = len(db["users"])
    total_balance = sum(u["balance"] for u in db["users"].values())
    lines = [
        "📊 <b>Bot Statistics</b>\n",
        f"👥 <b>Total Users:</b> {total_users}",
        f"💰 <b>Total User Balances:</b> {total_balance:,} Ks\n",
        "📦 <b>Remaining Stocks:</b>",
    ]
    for p in db["products"].values():
        p_em = p.get("emoji_html", p["emoji"])
        lines.append(f"• {p_em} {p['name']}: <b>{len(p['stock'])}</b>")
    lines.append("\n👤 <b>Users with Balance (>0 Ks):</b>")
    for uid, u in db["users"].items():
        if u["balance"] > 0:
            lines.append(f"• @{u['username']} (<code>{uid}</code>): {u['balance']:,} Ks")
    return "\n".join(lines)


async def send_daily_report(bot: Bot, db: dict, reset: bool = True):
    sales = db.get("daily_sales", {})
    today = datetime.datetime.now(TIMEZONE).strftime("%Y-%m-%d")
    if not sales:
        report = f"📅 <b>Daily Summary ({today})</b>\n\nယနေ့ ရောင်းချရမှု မရှိသေးပါ။"
    else:
        total_rev = 0
        lines = [f"📅 <b>Daily Summary ({today} - 11:00 PM)</b>\n"]
        for pname, data in sales.items():
            lines.append(f"• <b>{pname}:</b> {data['count']} ခု ({data['revenue']:,} Ks)")
            total_rev += data["revenue"]
        lines.append(f"\n💰 <b>စုစုပေါင်းဝင်ငွေ:</b> {total_rev:,} Ks")
        report = "\n".join(lines)

    await bot.send_message(OWNER_ID, report, parse_mode="HTML")
    if reset:
        db["daily_sales"] = {}
        save_db(db)


# ================= UPDATE PROCESSOR =================
async def process_update(req_data: dict):
    async with Bot(token=BOT_TOKEN) as bot:
        update = Update.de_json(req_data, bot)
        db = load_db()

        if update.effective_user:
            register_user(db, update.effective_user)

        # ---------- CALLBACK QUERIES ----------
        if update.callback_query:
            q = update.callback_query
            uid = q.from_user.id
            data = q.data
            chat_id = q.message.chat_id
            msg_id = q.message.message_id

            if data == "back_main":
                await q.answer()
                set_state(db, uid, None)
                await bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=msg_id,
                    text=db["settings"]["welcome_msg"],
                    parse_mode="HTML",
                    reply_markup=main_menu_keyboard(db, uid),
                )

            elif data == "menu_shop":
                await q.answer()
                e_shop = get_emoji(db, "shop")
                if not db["products"]:
                    await bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=msg_id,
                        text=f"{e_shop} လောလောဆယ် Product များ မရှိသေးပါ။",
                        parse_mode="HTML",
                        reply_markup=InlineKeyboardMarkup(
                            [[make_btn(db, "btn_back", callback_data="back_main")]]
                        ),
                    )
                else:
                    await bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=msg_id,
                        text=f"{e_shop} <b>ဝယ်ယူလိုသော Premium App ကို ရွေးချယ်ပါ</b>\n\n🟢 = In Stock | 🔴 = Out of Stock",
                        parse_mode="HTML",
                        reply_markup=build_shop_markup(db),
                    )

            elif data.startswith("buy_"):
                pid = data.split("_", 1)[1]
                user_rec = db["users"][str(uid)]
                if pid not in db["products"]:
                    await q.answer("Product မတွေ့ပါ။", show_alert=True)
                else:
                    product = db["products"][pid]
                    if len(product["stock"]) == 0:
                        await q.answer("🔴 Stock ကုန်နေပါပြီ။", show_alert=True)
                    elif user_rec["balance"] < product["price"]:
                        await q.answer(
                            f"❌ Balance မလောက်ပါ။ (လိုအပ်ငွေ: {product['price']:,} Ks | လက်ကျန်: {user_rec['balance']:,} Ks)",
                            show_alert=True,
                        )
                    else:
                        user_rec["balance"] -= product["price"]
                        account_data = product["stock"].pop(0)
                        now_str = datetime.datetime.now(TIMEZONE).strftime("%Y-%m-%d %H:%M")
                        user_rec["history"].append(
                            {
                                "product": product["name"],
                                "account": account_data,
                                "price": product["price"],
                                "date": now_str,
                            }
                        )
                        pname = product["name"]
                        db["daily_sales"].setdefault(pname, {"count": 0, "revenue": 0})
                        db["daily_sales"][pname]["count"] += 1
                        db["daily_sales"][pname]["revenue"] += product["price"]

                        await q.answer("✅ ဝယ်ယူမှု အောင်မြင်ပါတယ်!")
                        p_em = product.get("emoji_html", product["emoji"])
                        receipt = (
                            f"{get_emoji(db, 'success')} <b>ဝယ်ယူမှု အောင်မြင်ပါတယ်!</b>\n\n"
                            f"{get_emoji(db, 'box')} <b>Product:</b> {p_em} {product['name']}\n"
                            f"{get_emoji(db, 'wallet')} <b>Price:</b> {product['price']:,} Ks\n"
                            f"{get_emoji(db, 'lock')} <b>Account Info:</b>\n<code>{account_data}</code>\n\n"
                            f"{get_emoji(db, 'note')} <b>အမှာစာ (Note):</b>\n{product['note']}\n\n"
                            f"{get_emoji(db, 'wallet')} <b>လက်ကျန် Balance:</b> {user_rec['balance']:,} Ks"
                        )
                        await bot.send_message(chat_id, receipt, parse_mode="HTML")
                        await bot.edit_message_reply_markup(
                            chat_id=chat_id,
                            message_id=msg_id,
                            reply_markup=build_shop_markup(db),
                        )

            elif data == "menu_profile":
                await q.answer()
                u = db["users"][str(uid)]
                text = (
                    f"{get_emoji(db, 'profile')} <b>My Account</b>\n\n"
                    f"🆔 <b>ID:</b> <code>{uid}</code>\n"
                    f"{get_emoji(db, 'wallet')} <b>Balance:</b> {u['balance']:,} Ks\n"
                    f"{get_emoji(db, 'shop')} <b>Total Purchases:</b> {len(u['history'])}"
                )
                await bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=msg_id,
                    text=text,
                    parse_mode="HTML",
                    reply_markup=InlineKeyboardMarkup(
                        [[make_btn(db, "btn_back", callback_data="back_main")]]
                    ),
                )

            elif data == "menu_history":
                await q.answer()
                history = db["users"][str(uid)]["history"]
                e_hist, e_lock = get_emoji(db, "history"), get_emoji(db, "lock")
                if not history:
                    text = f"{e_hist} ဝယ်ယူထားသော မှတ်တမ်း မရှိသေးပါ။"
                else:
                    lines = [f"{e_hist} <b>သင်ဝယ်ယူထားသော Premium Account များ</b>\n"]
                    for i, h in enumerate(history[-15:], 1):
                        lines.append(
                            f"<b>{i}. {h['product']}</b> ({h['date']})\n{e_lock} <code>{h['account']}</code>\n"
                        )
                    text = "\n".join(lines)
                await bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=msg_id,
                    text=text,
                    parse_mode="HTML",
                    reply_markup=InlineKeyboardMarkup(
                        [[make_btn(db, "btn_back", callback_data="back_main")]]
                    ),
                )

            elif data == "menu_topup":
                await q.answer()
                set_state(db, uid, "TOPUP_AMOUNT")
                await bot.send_message(
                    chat_id,
                    f"{get_emoji(db, 'wallet')} <b>Balance ဖြည့်လိုသော ပမာဏ (Amount) ကို ဂဏန်းဖြင့် ရိုက်ထည့်ပါ။</b>\n(ဥပမာ - 5000)\n\nပယ်ဖျက်ရန် /cancel နှိပ်ပါ။",
                    parse_mode="HTML",
                )

            # ---------- OWNER ONLY CALLBACKS ----------
            elif uid == OWNER_ID:
                if data == "owner_panel":
                    await q.answer()
                    set_state(db, uid, None)
                    await bot.edit_message_text(
                        chat_id=chat_id,
                        message_id=msg_id,
                        text="⚙️ <b>Owner Control Panel</b>\n\nလုပ်ဆောင်လိုသော အရာကို ရွေးချယ်ပါ။",
                        parse_mode="HTML",
                        reply_markup=owner_panel_keyboard(db),
                    )

                elif data == "op_addprod":
                    await q.answer()
                    set_state(db, uid, "ADD_PROD_NAME", {})
                    await bot.send_message(
                        chat_id,
                        "📦 <b>Product နာမည်</b> ရိုက်ထည့်ပါ။ (ဥပမာ - Netflix 1 Month)",
                        parse_mode="HTML",
                    )

                elif data == "op_delprod":
                    await q.answer()
                    if not db["products"]:
                        await bot.send_message(chat_id, "ဖျက်စရာ Product မရှိပါ။")
                    else:
                        kb = [
                            [InlineKeyboardButton(f"🗑 {p['name']}", callback_data=f"delprod_{pid}")]
                            for pid, p in db["products"].items()
                        ]
                        kb.append([make_btn(db, "btn_back", callback_data="owner_panel")])
                        await bot.edit_message_text(
                            chat_id=chat_id,
                            message_id=msg_id,
                            text="🗑 ဖျက်လိုသော Product ကို ရွေးပါ။",
                            reply_markup=InlineKeyboardMarkup(kb),
                        )

                elif data.startswith("delprod_"):
                    pid = data.split("_", 1)[1]
                    if pid in db["products"]:
                        name = db["products"].pop(pid)["name"]
                        await q.answer(f"✅ {name} ကို ဖျက်လိုက်ပါပြီ။", show_alert=True)
                    kb = [
                        [InlineKeyboardButton(f"🗑 {p['name']}", callback_data=f"delprod_{p_id}")]
                        for p_id, p in db["products"].items()
                    ]
                    kb.append([make_btn(db, "btn_back", callback_data="owner_panel")])
                    await bot.edit_message_reply_markup(
                        chat_id=chat_id, message_id=msg_id, reply_markup=InlineKeyboardMarkup(kb)
                    )

                elif data == "op_addstock":
                    await q.answer()
                    if not db["products"]:
                        await bot.send_message(chat_id, "Product အရင်ထည့်ပေးပါ (/addproduct)။")
                    else:
                        kb = [
                            [
                                InlineKeyboardButton(
                                    f"{p['emoji']} {p['name']} (Stock: {len(p['stock'])})",
                                    callback_data=f"stk_{pid}",
                                )
                            ]
                            for pid, p in db["products"].items()
                        ]
                        kb.append([make_btn(db, "btn_back", callback_data="owner_panel")])
                        await bot.edit_message_text(
                            chat_id=chat_id,
                            message_id=
