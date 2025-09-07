# --- START OF FILE bot.py ---

import os
import logging
import sqlite3
import time
from datetime import datetime, timedelta
import telebot
from telebot import types
import pytz

BOT_TOKEN = os.getenv("BOT_TOKEN", "8330302970:AAGurJfDIiqb_f45kXeLrmDbqq5uEFt7JEo") # O'zingizning bot tokeningizni yozing
ADMIN_IDS = [1999127490, 7613712615] 

CHANNEL_ID = -1002917480103  # Tekshiruv uchun kanal IDsi
CHANNEL_LINK = "https://t.me/Bepulilovalari"  # Kanal havolasi


VIP_GROUP_LINK = "https://t.me/+qT1VebG6eDM0OTFi"  # VIP a'zolar uchun yopiq guruh havolasi
INSTANT_VIEW_RULES_LINK = "https://telegra.ph/VIP-Azolar-uchun-Maxfiylik-Qoidalari-09-05" # O'zingiz telegra.ph da yaratgan qo'llanma havolasi

# --- YANGI QISM: VIP TARIFLARI ---
VIP_PRICES = {
    "lite": {"price": 15000, "days": 30, "title": "VIP Lite (1 oy)"},
    "gold": {"price": 25000, "days": 90, "title": "VIP Gold (3 oy)"},
    "platinum": {"price": 42000, "days": -1, "title": "VIP Platinum (Umrbod)"} # -1 umrbod degani
}
# --- YANGI QISM TUGADI ---

PAYMENT_INFO = os.getenv("PAYMENT_INFO", "5440810318892733 (Husanboy Isroilov)")
DB_PATH = os.getenv("DB_PATH", "bot.db")

TASHKENT_TZ = pytz.timezone('Asia/Tashkent')

bot = telebot.TeleBot(BOT_TOKEN, parse_mode='HTML')

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
log = logging.getLogger(__name__)

conn = sqlite3.connect(DB_PATH, check_same_thread=False, isolation_level=None)
conn.row_factory = sqlite3.Row

def setup_database():
    log.info("Ma'lumotlar bazasini sozlash...")
    with conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY,
            telegram_id INTEGER UNIQUE,
            username TEXT,
            is_vip INTEGER DEFAULT 0,
            vip_expire TEXT DEFAULT NULL,
            rules_accepted INTEGER DEFAULT 0,
            created_at TEXT
        );
        CREATE TABLE IF NOT EXISTS folders (
            id INTEGER PRIMARY KEY,
            title TEXT NOT NULL,
            parent_id INTEGER DEFAULT NULL,
            is_vip INTEGER DEFAULT 0,
            created_by_admin_id INTEGER,
            is_closed INTEGER DEFAULT 0,
            created_at TEXT
        );
        CREATE TABLE IF NOT EXISTS files (
            id INTEGER PRIMARY KEY,
            folder_id INTEGER,
            file_type TEXT,
            file_id TEXT,
            caption TEXT,
            is_vip INTEGER DEFAULT 0,
            created_at TEXT
        );
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY,
            user_id INTEGER,
            screenshot_file_id TEXT,
            status TEXT DEFAULT 'pending',
            created_at TEXT
        );
        -- YANGI JADVAL: Buyurtmalar uchun
        CREATE TABLE IF NOT EXISTS app_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            app_name TEXT,
            details TEXT,
            status TEXT DEFAULT 'pending',
            created_at TEXT
        );
        """)
        # --- BAZAGA YANGI USTUNLAR QO'SHISH ---
        try:
            conn.execute("ALTER TABLE users ADD COLUMN rules_accepted INTEGER DEFAULT 0;")
            log.info("'rules_accepted' ustuni 'users' jadvaliga muvaffaqiyatli qo'shildi.")
        except sqlite3.OperationalError: pass
        try:
            conn.execute("ALTER TABLE files ADD COLUMN download_count INTEGER DEFAULT 0;")
            log.info("'download_count' ustuni 'files' jadvaliga muvaffaqiyatli qo'shildi.")
        except sqlite3.OperationalError: pass
        try:
            conn.execute("ALTER TABLE users ADD COLUMN vip_tier TEXT;")
            log.info("'vip_tier' ustuni 'users' jadvaliga muvaffaqiyatli qo'shildi.")
        except sqlite3.OperationalError: pass
        try:
            conn.execute("ALTER TABLE payments ADD COLUMN requested_tier TEXT;")
            log.info("'requested_tier' ustuni 'payments' jadvaliga muvaffaqiyatli qo'shildi.")
        except sqlite3.OperationalError: pass
        try:
            conn.execute("ALTER TABLE users ADD COLUMN is_banned INTEGER DEFAULT 0;")
            log.info("'is_banned' ustuni 'users' jadvaliga muvaffaqiyatli qo'shildi.")
        except sqlite3.OperationalError: pass
        # --- BAZA O'ZGARTIRISHLARI TUGADI ---

setup_database()

def setup_initial_folders():
    cursor = conn.cursor()
    base_folders = ["Ilovalar", "O'yinlar"]
    for folder_title in base_folders:
        cursor.execute("SELECT id FROM folders WHERE title=? AND parent_id IS NULL", (folder_title,))
        if cursor.fetchone() is None:
            cursor.execute(
                "INSERT INTO folders (title, parent_id, is_vip, is_closed, created_at) VALUES (?, NULL, 0, 1, ?)",
                (folder_title, now_iso())
            )
            log.info(f"Asosiy kategoriya '{folder_title}' yaratildi.")

def cleanup_old_categories():
    log.info("Eski 'Kitoblar' kategoriyasini tekshirish va o'chirish...")
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM folders WHERE title='Kitoblar' AND parent_id IS NULL")
    book_folder = cursor.fetchone()
    
    if book_folder:
        folder_id_to_delete = book_folder['id']
        log.warning(f"'Kitoblar' kategoriyasi (ID: {folder_id_to_delete}) topildi va o'chirilmoqda...")
        with conn:
            conn.execute("DELETE FROM files WHERE folder_id=?", (folder_id_to_delete,))
            conn.execute("DELETE FROM folders WHERE id=?", (folder_id_to_delete,))
        log.info(f"'Kitoblar' kategoriyasi muvaffaqiyatli o'chirildi.")
    else:
        log.info("'Kitoblar' kategoriyasi topilmadi. Tozalash shart emas.")

admin_states = {}
user_states = {}

def set_admin_state(admin_id, action, temp=None):
    admin_states[admin_id] = {"action": action, "temp": temp if temp is not None else {}}
def get_admin_state(admin_id):
    return admin_states.get(admin_id)
def clear_admin_state(admin_id):
    if admin_id in admin_states:
        del admin_states[admin_id]

def now_iso():
    return datetime.now(TASHKENT_TZ).isoformat()

def add_user_if_not_exists(tg_user: types.User):
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO users (telegram_id, username, created_at) VALUES (?, ?, ?)",
            (tg_user.id, tg_user.username or "", now_iso())
        )

def get_user(telegram_id: int):
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE telegram_id=?", (telegram_id,))
    return cursor.fetchone()

def can_access_vip_content(user_data: sqlite3.Row) -> bool:
    if not user_data or not user_data['is_vip']:
        return False
    if not user_data['rules_accepted']:
        return False
    
    if user_data['vip_tier'] == 'platinum':
        return True

    expire_date_str = user_data['vip_expire']
    if not expire_date_str: return True

    try:
        if datetime.fromisoformat(expire_date_str) > datetime.now(TASHKENT_TZ):
            return True
        else:
            with conn:
                conn.execute("UPDATE users SET is_vip=0, vip_expire=NULL, rules_accepted=0, vip_tier=NULL WHERE telegram_id=?", (user_data['telegram_id'],))
            try:
                bot.send_message(user_data['telegram_id'], "Sizning VIP obunangiz muddati tugadi. Qayta obuna bo'lish uchun '⭐ VIP bo'lish' tugmasini bosing.")
            except Exception as e:
                log.error(f"VIP tugaganligi haqida xabar yuborishda xato {user_data['telegram_id']}: {e}")
            return False
    except ValueError:
        return False

def make_user_vip_by_rowid(user_row_id: int, tier: str):
    if tier not in VIP_PRICES:
        log.error(f"Noma'lum VIP tarifi: {tier}")
        return

    tier_info = VIP_PRICES[tier]
    expire_date = None
    if tier_info['days'] != -1: # -1 umrbod uchun
        expire_date = datetime.now(TASHKENT_TZ) + timedelta(days=tier_info['days'])
        expire_date = expire_date.isoformat()

    with conn:
        conn.execute("UPDATE users SET is_vip=1, vip_expire=?, rules_accepted=0, vip_tier=? WHERE id=?", 
                     (expire_date, tier, user_row_id))

def get_main_reply_keyboard(user_id: int):
    user = get_user(user_id)
    is_admin = user_id in ADMIN_IDS
    is_vip = user and can_access_vip_content(user)

    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    if is_vip:
        kb.add(types.KeyboardButton("⚠️ VIP Qoidalari"))
    else:
        kb.add(types.KeyboardButton("💎 VIP Afzalliklari"))

    kb.add(types.KeyboardButton("Ilovalar"), types.KeyboardButton("O'yinlar"))
    
    kb.add(types.KeyboardButton("🔥 Ommabop"), types.KeyboardButton("🔍 Qidiruv"))
    
    kb.add(types.KeyboardButton("⭐ VIP bo'lish"), types.KeyboardButton("📥 Ilovaga buyurtma berish"))

    kb.add(types.KeyboardButton("✍️ Adminga xabar yuborish"))
    if is_admin:
        kb.add(types.KeyboardButton("🔐 Admin Panel"))
    return kb

def get_reply_keyboard_for_folder(parent_id):
    cursor = conn.cursor()
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    cursor.execute("SELECT id, title, is_vip FROM folders WHERE parent_id=? ORDER BY id", (parent_id,))
    rows = cursor.fetchall()
    for row in rows:
        label = f"{row['title']}{' 🔒' if row['is_vip'] else ''}"
        kb.add(types.KeyboardButton(label))
    kb.add(types.KeyboardButton("⬅️ Orqaga"), types.KeyboardButton("🏠 Bosh menyu"))
    return kb

def find_folder_by_title_and_parent(title_text: str, parent_id):
    cursor = conn.cursor()
    title_text = title_text.strip().replace("🔒", "").strip()
    
    query = "SELECT * FROM folders WHERE title=?"
    params = [title_text]

    if parent_id is not None:
        query += " AND parent_id = ?"
        params.append(parent_id)
    else:
        query += " AND parent_id IS NULL"
        
    cursor.execute(query, tuple(params))
    return cursor.fetchone()

def check_subscription(user_id):
    try:
        member = bot.get_chat_member(chat_id=CHANNEL_ID, user_id=user_id)
        return member.status in ['member', 'administrator', 'creator']
    except Exception as e:
        log.error(f"Obunani tekshirishda xato (user_id: {user_id}): {e}")
        return False

def show_subscription_message(chat_id):
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(types.InlineKeyboardButton("➕ Obuna bo'lish", url=CHANNEL_LINK),
           types.InlineKeyboardButton("✅ Tasdiqlash", callback_data="check_subscription"))
    bot.send_message(chat_id, "Assalomu alaykum! Botdan to'liq foydalanish uchun, iltimos, bizning rasmiy kanalimizga obuna bo'ling.", reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data == "check_subscription")
def cb_check_subscription(callback: types.CallbackQuery):
    if check_subscription(callback.from_user.id):
        bot.delete_message(callback.message.chat.id, callback.message.message_id)
        add_user_if_not_exists(callback.from_user)
        user_name = callback.from_user.first_name
        text = (
            f"Assalomu alaykum, {user_name}!\n\n"
            "Bu bot orqali siz turli xil <b>bepul ilovalar va o'yinlarni</b> topishingiz mumkin.\n\n"
            "<b>⭐ VIP a'zolik esa sizga qo'shimcha imkoniyatlar beradi:</b>\n"
            "- Eksklyuziv, premium ilovalar va o'yinlar.\n"
            "- O'zingizga kerakli ilovaga buyurtma berish imkoniyati.\n"
            "- Maxsus yopiq guruh va tezkor yordam.\n\n"
            "Menyudan kerakli bo'limni tanlang!"
        )
        kb = get_main_reply_keyboard(callback.from_user.id)
        bot.send_message(callback.from_user.id, text, reply_markup=kb)
    else:
        bot.answer_callback_query(callback.id, "Siz hali kanalga obuna bo'lmadingiz.", show_alert=True)


def send_rules_confirmation(user_id: int):
    text = (
        "<b>⚠️ DIQQAT: VIP QOIDALARI!</b>\n\n"
        "Siz endi VIP a'zosiz. Obunangizdan unumli foydalanish va bloklanib qolmaslik uchun quyidagi qoidalarga qat'iy rioya qilishingiz <b>SHART</b>:\n\n"
        "<b>❌ TAQIQLANADI:</b>\n"
        "<b>1. Kontentni tarqatish:</b> VIP bo'limlardagi har qanday fayl, dastur, o'yin yoki matnni boshqa kanallar, guruhlar yoki shaxslarga yuborish (forward qilish).\n"
        "<b>2. Saqlash va nusxalash:</b> Fayllarni telefon yoki kompyuterga saqlash, matnlardan nusxa ko'chirish.\n"
        "<b>3. Skrinshot qilish:</b> Botdagi VIP kontentni skrinshot qilish (Telegram buni avtomatik bloklaydi).\n\n"
        "❗️<b>ESLATMA:</b> Qoidalarni buzishga har qanday urinish tizim tomonidan aniqlanadi va sizning akkauntingiz botdan <b>ogohlantirishsiz, abadiy bloklanishiga</b> olib keladi. To'langan summa qaytarilmaydi.\n\n"
        "<i>Ushbu qoidalarni o'qib chiqib, ularga to'liq roziligingizni bildirish uchun quyidagi tugmani bosing. Shundan so'ng siz uchun VIP bo'limlar ochiladi.</i>"
    )
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("Tushundim va qoidalarga roziman ✅", callback_data="accept_rules"))
    bot.send_message(user_id, text, reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data == "accept_rules")
def cb_accept_rules(callback: types.CallbackQuery):
    user = get_user(callback.from_user.id)
    if not user or not user['is_vip']:
        bot.answer_callback_query(callback.id, "Siz VIP a'zo emassiz.", show_alert=True)
        return

    with conn:
        conn.execute("UPDATE users SET rules_accepted=1 WHERE telegram_id=?", (callback.from_user.id,))
    bot.delete_message(callback.message.chat.id, callback.message.message_id)
    
    kb_group = types.InlineKeyboardMarkup()
    kb_group.add(types.InlineKeyboardButton("Guruhga qo'shilish ➕", url=VIP_GROUP_LINK))
    bot.send_message(callback.from_user.id, "Tabriklaymiz! Siz qoidalarni qabul qildingiz va endi barcha VIP imkoniyatlardan foydalanishingiz mumkin. 🎉")
    bot.send_message(callback.from_user.id,
        "<b>Eksklyuziv VIP-klubga qo'shiling!</b>\n\n"
        "Bu yerda siz boshqa a'zolar bilan muloqot qilishingiz, yangiliklardan birinchi bo'lib xabardor bo'lishingiz va maxsus bonuslarga ega bo'lishingiz mumkin.",
        reply_markup=kb_group)
    
    bot.send_message(callback.from_user.id, "Asosiy menyu:", reply_markup=get_main_reply_keyboard(callback.from_user.id))

def banned_user_check(func):
    def wrapper(message):
        user = get_user(message.from_user.id)
        if user and user['is_banned']:
            bot.reply_to(message, "Siz botdan foydalanish huquqidan mahrum qilingansiz.")
            return
        return func(message)
    return wrapper

@bot.message_handler(commands=['start'])
@banned_user_check
def cmd_start(message: types.Message):
    is_admin = message.from_user.id in ADMIN_IDS
    if not is_admin and not check_subscription(message.from_user.id):
        show_subscription_message(message.chat.id)
        return
    try:
        add_user_if_not_exists(message.from_user)
        kb = get_main_reply_keyboard(message.from_user.id)
        user_name = message.from_user.first_name
        
        text = (
            f"Assalomu alaykum, {user_name}!\n\n"
            "Bu bot orqali siz turli xil <b>bepul ilovalar va o'yinlarni</b> topishingiz mumkin.\n\n"
            "<b>⭐ VIP a'zolik esa sizga qo'shimcha imkoniyatlar beradi:</b>\n"
            "- Eksklyuziv, premium ilovalar va o'yinlar.\n"
            "- O'zingizga kerakli ilovaga buyurtma berish imkoniyati.\n"
            "- Maxsus yopiq guruh va tezkor yordam.\n\n"
            "Menyudan kerakli bo'limni tanlang!"
        )

        if is_admin: 
            text = "Salom Admin! Boshqaruv uchun '🔐 Admin Panel' tugmasini bosing.\n\n" + text
        
        bot.reply_to(message, text, reply_markup=kb)
    except Exception as e:
        log.exception("start error: %s", e)
        bot.reply_to(message, "Xatolik yuz berdi, keyinroq urinib ko'ring.")

@bot.message_handler(func=lambda m: m.text == "🏠 Bosh menyu")
@banned_user_check
def go_home(message: types.Message):
    user_nav.pop(message.from_user.id, None)
    clear_admin_state(message.from_user.id)
    bot.reply_to(message, "Asosiy menyu:", reply_markup=get_main_reply_keyboard(message.from_user.id))

def show_folder_management_menu(admin_id: int, parent_id: int = None, parent_title: str = "Asosiy bo'limlar"):
    cursor = conn.cursor()
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    query = "SELECT title, is_vip FROM folders WHERE "
    query += "parent_id = ?" if parent_id else "parent_id IS NULL"
    query += " ORDER BY id"
    
    cursor.execute(query, (parent_id,) if parent_id else ())
    
    subfolders = cursor.fetchall()
    for folder in subfolders:
        kb.add(types.KeyboardButton(f"{folder['title']}{' 🔒' if folder['is_vip'] else ''}"))

    kb.add(types.KeyboardButton(f"➕ Kategoriya qo'shish"))
    if parent_id:
        kb.add(types.KeyboardButton("➕ Fayl qo'shish"), types.KeyboardButton("📄 Fayllarni ko'rish"))
        kb.add(types.KeyboardButton("✏️ Nomini o'zgartirish"), types.KeyboardButton("🗑️ Kategoriyani o'chirish"))
        kb.add(types.KeyboardButton("🔄 VIP/Oddiy almashtirish"))

    if parent_id:
        kb.add(types.KeyboardButton("⬅️ Orqaga"))
    kb.add(types.KeyboardButton("🏠 Bosh menyu"))

    set_admin_state(admin_id, "managing_content", {"current_folder_id": parent_id})
    bot.send_message(admin_id, f"Boshqaruv: <b>{parent_title}</b>", reply_markup=kb)

@bot.message_handler(func=lambda m: m.text == "🔐 Admin Panel" and m.from_user.id in ADMIN_IDS)
def show_admin_panel(message: types.Message):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    kb.add(types.KeyboardButton("🗂️ Kontentni Boshqarish"))
    kb.add(types.KeyboardButton("📣 Barchaga xabar yuborish"))
    kb.add(types.KeyboardButton("✅ Oddiy userlarga xabar"), types.KeyboardButton("⭐ VIP userlarga xabar"))
    kb.add(types.KeyboardButton("👥 VIP ro'yxat"), types.KeyboardButton("💳 To'lovlar"))
    kb.add(types.KeyboardButton("📊 Statistika"), types.KeyboardButton("👤 Foydalanuvchini boshqarish"))
    kb.add(types.KeyboardButton("🗒️ Buyurtmalar"), types.KeyboardButton("💾 Backup"))
    kb.add(types.KeyboardButton("🏠 Bosh menyu"))
    bot.reply_to(message, "Admin panel — Kerakli amalni tanlang:", reply_markup=kb)

@bot.message_handler(func=lambda m: m.text == "🗂️ Kontentni Boshqarish" and m.from_user.id in ADMIN_IDS)
def admin_manage_content_start(message: types.Message):
    show_folder_management_menu(message.from_user.id)

@bot.callback_query_handler(func=lambda c: c.data.startswith("admin_delete_file_"))
def cb_admin_delete_file(callback: types.CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        bot.answer_callback_query(callback.id, "Siz admin emassiz.")
        return

    try:
        file_id_to_delete = int(callback.data.split("_")[3])
        with conn:
            conn.execute("DELETE FROM files WHERE id = ?", (file_id_to_delete,))
        
        bot.delete_message(callback.message.chat.id, callback.message.message_id)
        bot.answer_callback_query(callback.id, f"Fayl #{file_id_to_delete} o'chirildi.")
    except Exception as e:
        log.error(f"Fayl o'chirishda xato: {e}")
        bot.answer_callback_query(callback.id, "Xatolik yuz berdi.", show_alert=True)

@bot.message_handler(func=lambda m: m.text == "📊 Statistika" and m.from_user.id in ADMIN_IDS)
def admin_statistics(message: types.Message):
    cursor = conn.cursor()
    now = datetime.now(TASHKENT_TZ)
    
    cursor.execute("SELECT count(id) FROM users")
    total_users = cursor.fetchone()[0]
    cursor.execute("SELECT count(id) FROM users WHERE is_vip = 1")
    vip_users = cursor.fetchone()[0]
    cursor.execute("SELECT count(id) FROM users WHERE is_banned = 1")
    banned_users = cursor.fetchone()[0]
    
    def count_by_date(table, date_col, days):
        date_limit = (now - timedelta(days=days)).isoformat()
        cursor.execute(f"SELECT count(id) FROM {table} WHERE {date_col} >= ?", (date_limit,))
        return cursor.fetchone()[0]

    users_24h = count_by_date("users", "created_at", 1)
    users_7d = count_by_date("users", "created_at", 7)
    users_30d = count_by_date("users", "created_at", 30)

    def count_payments_by_date(days):
        date_limit = (now - timedelta(days=days)).isoformat()
        cursor.execute("SELECT count(id) FROM payments WHERE status = 'accepted' AND created_at >= ?", (date_limit,))
        return cursor.fetchone()[0]

    vips_24h = count_payments_by_date(1)
    vips_7d = count_payments_by_date(7)
    vips_30d = count_payments_by_date(30)
    
    stat_text = (
        f"<b>📊 Bot Statistikasi</b>\n\n"
        f"<b>Jami foydalanuvchilar:</b> {total_users} ta\n"
        f"<b>⭐ VIP a'zolar:</b> {vip_users} ta\n"
        f"<b>🚫 Bloklanganlar:</b> {banned_users} ta\n\n"
        f"<b>📈 Yangi a'zolar:</b>\n"
        f"- So'nggi 24 soatda: {users_24h} ta\n"
        f"- So'nggi 7 kunda: {users_7d} ta\n"
        f"- So'nggi 30 kunda: {users_30d} ta\n\n"
        f"<b>💰 VIP Sotuvlar:</b>\n"
        f"- So'nggi 24 soatda: {vips_24h} ta\n"
        f"- So'nggi 7 kunda: {vips_7d} ta\n"
        f"- So'nggi 30 kunda: {vips_30d} ta"
    )
    bot.reply_to(message, stat_text)

@bot.message_handler(func=lambda m: m.text == "👥 VIP ro'yxat" and m.from_user.id in ADMIN_IDS)
def admin_list_vips(message: types.Message):
    cursor = conn.cursor()
    cursor.execute("SELECT telegram_id, username, created_at, vip_tier FROM users WHERE is_vip=1 ORDER BY id")
    rows = cursor.fetchall()
    if not rows:
        bot.reply_to(message, "VIP foydalanuvchilar yo'q.")
        return
    lines = []
    for row in rows:
        tier_name = VIP_PRICES.get(row['vip_tier'], {}).get('title', 'Noma\'lum')
        lines.append(f"@{row['username'] or row['telegram_id']} (ID: {row['telegram_id']}) - {tier_name}")
    bot.reply_to(message, "VIP foydalanuvchilar:\n" + "\n".join(lines))

@bot.message_handler(func=lambda m: m.text == "💳 To'lovlar" and m.from_user.id in ADMIN_IDS)
def admin_list_payments(message: types.Message):
    cursor = conn.cursor()
    cursor.execute("""
        SELECT p.id, u.telegram_id, u.username, p.status, p.created_at, p.screenshot_file_id, p.requested_tier
        FROM payments p LEFT JOIN users u ON p.user_id=u.id 
        ORDER BY p.created_at DESC
    """)
    rows = cursor.fetchall()
    if not rows:
        bot.reply_to(message, "To'lov so'rovlari yo'q.")
        return
        
    pending_requests = [r for r in rows if r['status'] == 'pending']
    if not pending_requests:
        bot.reply_to(message, "Yangi to'lov so'rovlari yo'q.")
        return

    for row in pending_requests:
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.add(
            types.InlineKeyboardButton("Qabul qilish ✅", callback_data=f"pay_accept_{row['id']}"),
            types.InlineKeyboardButton("Rad etish ❌", callback_data=f"pay_decline_{row['id']}")
        )
        tier_name = VIP_PRICES.get(row['requested_tier'], {'title': 'Noma\'lum'}).get('title')
        caption = (f"Yangi to'lov so'rovi:\n"
                   f"ID: {row['id']}\n"
                   f"User: @{row['username'] or row['telegram_id']}\n"
                   f"Vaqt: {row['created_at']}\n"
                   f"<b>Tarif: {tier_name}</b>")
        try:
            bot.send_photo(message.chat.id, row['screenshot_file_id'], caption=caption, reply_markup=kb)
        except Exception as e:
            log.error(f"To'lov skrinshotini yuborishda xato: {e}")
            bot.send_message(message.chat.id, f"{caption}\n\n(Skrinshotni yuborib bo'lmadi)")

@bot.message_handler(func=lambda m: m.text == "💾 Backup" and m.from_user.id in ADMIN_IDS)
def admin_backup(message: types.Message):
    try:
        with open(DB_PATH, 'rb') as db_file:
            bot.send_document(message.chat.id, db_file, caption=f"Ma'lumotlar bazasi zaxira nusxasi ({datetime.now(TASHKENT_TZ).strftime('%Y-%m-%d %H:%M')})")
    except Exception as e:
        log.error(f"Backup yaratishda xato: {e}")
        bot.reply_to(message, "Backup faylini yuborishda xatolik yuz berdi.")

@bot.message_handler(func=lambda m: m.text == "👤 Foydalanuvchini boshqarish" and m.from_user.id in ADMIN_IDS)
def admin_manage_user_start(message: types.Message):
    set_admin_state(message.from_user.id, "manage_user_ask_id")
    bot.reply_to(message, "Foydalanuvchining Telegram ID sini yuboring:", reply_markup=types.ReplyKeyboardRemove())

@bot.message_handler(func=lambda m: m.text == "🗒️ Buyurtmalar" and m.from_user.id in ADMIN_IDS)
def admin_show_requests(message: types.Message):
    cursor = conn.cursor()
    cursor.execute("""
        SELECT r.id, r.status, r.app_name, r.details, u.telegram_id, u.username
        FROM app_requests r JOIN users u ON r.user_id = u.id
        WHERE r.status = 'pending' ORDER BY r.created_at DESC
    """)
    pending_requests = cursor.fetchall()
    if not pending_requests:
        bot.reply_to(message, "Yangi buyurtmalar yo'q.")
        return

    bot.reply_to(message, f"Yangi buyurtmalar ({len(pending_requests)} ta):")
    for req in pending_requests:
        kb = types.InlineKeyboardMarkup(row_width=3)
        kb.add(
            types.InlineKeyboardButton("✅ Bajarildi", callback_data=f"req_completed_{req['id']}"),
            types.InlineKeyboardButton("⏳ Jarayonda", callback_data=f"req_progress_{req['id']}"),
            types.InlineKeyboardButton("❌ Topilmadi", callback_data=f"req_notfound_{req['id']}")
        )
        text = (
            f"<b>Buyurtma #{req['id']}</b>\n"
            f"Foydalanuvchi: @{req['username'] or req['telegram_id']}\n"
            f"<b>Ilova nomi:</b> {req['app_name']}\n"
            f"<b>Izoh:</b> {req['details']}"
        )
        bot.send_message(message.chat.id, text, reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data.startswith("req_"))
def cb_admin_request_action(callback: types.CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS: return
    
    parts = callback.data.split("_")
    action, req_id = parts[1], int(parts[2])

    status_map = {
        "completed": ("Bajarildi", "✅ Sizning \"{app_name}\" uchun buyurtmangiz bajarildi."),
        "progress": ("Jarayonda", "⏳ Sizning \"{app_name}\" uchun buyurtmangiz ko'rib chiqilmoqda."),
        "notfound": ("Topilmadi", "❌ Afsuski, siz so'ragan \"{app_name}\" ilovasi topilmadi."),
    }
    
    if action not in status_map: return
    
    new_status, user_message_template = status_map[action]
    
    cursor = conn.cursor()
    cursor.execute("SELECT user_id, app_name FROM app_requests WHERE id=?", (req_id,))
    req_data = cursor.fetchone()
    
    if not req_data:
        bot.answer_callback_query(callback.id, "Buyurtma topilmadi.", show_alert=True)
        return
    
    with conn:
        conn.execute("UPDATE app_requests SET status=? WHERE id=?", (new_status, req_id))
    
    bot.edit_message_text(f"{callback.message.text}\n\n<b>Status: {new_status.upper()}</b>",
                          callback.message.chat.id, callback.message.message_id, reply_markup=None)
    bot.answer_callback_query(callback.id, f"Buyurtma statusi '{new_status}' ga o'zgartirildi.")
    
    try:
        cursor.execute("SELECT telegram_id FROM users WHERE id=?", (req_data['user_id'],))
        user_tg_id = cursor.fetchone()['telegram_id']
        bot.send_message(user_tg_id, user_message_template.format(app_name=req_data['app_name']))
    except Exception as e:
        log.error(f"Buyurtma holati haqida foydalanuvchiga yuborishda xato: {e}")

@bot.message_handler(func=lambda m: m.text in ["📣 Barchaga xabar yuborish", "✅ Oddiy userlarga xabar", "⭐ VIP userlarga xabar"] and m.from_user.id in ADMIN_IDS)
def ask_for_broadcast_message(message: types.Message):
    actions = {
        "📣 Barchaga xabar yuborish": ("broadcasting_all", "Barcha"),
        "✅ Oddiy userlarga xabar": ("broadcasting_regular", "Faqat ODDDIY"),
        "⭐ VIP userlarga xabar": ("broadcasting_vip", "Faqat VIP")
    }
    action, user_group = actions[message.text]
    set_admin_state(message.from_user.id, action)
    bot.reply_to(message, f"{user_group} foydalanuvchilarga yuboriladigan xabarni yuboring (matn, rasm, video, hujjat). Bekor qilish uchun /cancel",
                 reply_markup=types.ReplyKeyboardRemove())

@bot.message_handler(commands=['cancel'])
def cmd_cancel(message: types.Message):
    if message.from_user.id in ADMIN_IDS:
        state = get_admin_state(message.from_user.id)
        if state:
            clear_admin_state(message.from_user.id)
            bot.send_message(message.chat.id, "Jarayon bekor qilindi.", reply_markup=get_main_reply_keyboard(message.from_user.id))

@bot.message_handler(
    func=lambda m: get_admin_state(m.from_user.id) and get_admin_state(m.from_user.id).get("action") in ["broadcasting_all", "broadcasting_regular", "broadcasting_vip"],
    content_types=['audio', 'photo', 'voice', 'video', 'document', 'text']
)
def process_broadcast_message(message: types.Message):
    admin_id = message.from_user.id
    state = get_admin_state(admin_id)
    if not state: return

    action = state["action"]
    clear_admin_state(admin_id)
    bot.reply_to(message, "Xabar yuborish boshlandi...")

    cursor = conn.cursor()
    queries = {
        "broadcasting_all": "SELECT telegram_id FROM users WHERE is_banned=0",
        "broadcasting_regular": "SELECT telegram_id FROM users WHERE is_vip = 0 AND is_banned=0",
        "broadcasting_vip": "SELECT telegram_id FROM users WHERE is_vip = 1 AND is_banned=0"
    }
    cursor.execute(queries[action])
    users = cursor.fetchall()

    success_count, fail_count = 0, 0
    for (user_id,) in users:
        try:
            bot.copy_message(user_id, admin_id, message.message_id)
            success_count += 1
            time.sleep(0.1)
        except telebot.apihelper.ApiTelegramException as e:
            fail_count += 1
            log.error(f"Broadcast xatosi (user: {user_id}): {e}")

    bot.reply_to(message, f"Xabar yuborish yakunlandi.\n✅ Yuborildi: {success_count}\n❌ Bloklaganlar: {fail_count}",
                 reply_markup=get_main_reply_keyboard(admin_id))

@bot.message_handler(func=lambda m: m.text == "⚠️ VIP Qoidalari")
@banned_user_check
def show_vip_warning(message: types.Message):
    user = get_user(message.from_user.id)
    if not user or not can_access_vip_content(user):
        return
    
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("Batafsil o'qish 📖", url=INSTANT_VIEW_RULES_LINK))
    bot.reply_to(message, "VIP a'zolik qoidalarini doim yodda tuting. Qoidalarni buzish profilingizni bloklanishiga olib keladi. Batafsil ma'lumot uchun tugmani bosing.", reply_markup=kb)

@bot.message_handler(func=lambda m: m.text == "💎 VIP Afzalliklari")
@banned_user_check
def show_vip_advantages(message: types.Message):
    user = get_user(message.from_user.id)
    if user and can_access_vip_content(user):
        return
    
    text = (
        "<b>💎 Siz qanday imkoniyatlardan mahrum bo'layapsiz?</b>\n\n"
        "VIP obuna — bu shunchaki qo'shimcha kontent emas. Bu — eksklyuziv klubga a'zolik!\n\n"
        "<b>⭐ VIP a'zo bo'lib, siz:</b>\n"
        "<b>1. Maxsus Kontentga ega bo'lasiz:</b> Eng sara, premium ilovalar va o'yinlar faqat siz uchun.\n"
        "<b>2. Kontentni Himoya Qilasiz:</b> Barcha VIP fayllar himoyalangan (forward, saqlash, skrinshot mumkin emas). Bu kontentning noyobligini saqlaydi.\n"
        "<b>3. Ilovalarga Buyurtma Berasiz:</b> O'zingizga kerakli ilova yoki o'yinni topa olmayapsizmi? Adminga yozing, biz siz uchun topib beramiz!\n"
        "<b>4. Maxsus Guruhga Qo'shilasiz:</b> Faqat VIP a'zolar uchun mo'ljallangan yopiq guruhda muloqot qiling, bonuslar oling va yangiliklardan birinchi xabardor bo'ling.\n"
        "<b>5. Premium Qo'llab-quvvatlash:</b> Sizning murojaatlaringiz adminlar uchun doim birinchi o'rinda bo'ladi.\n\n"
        "<i>Ushbu imkoniyatlarni qo'ldan boy bermang! Hoziroq VIP a'zo bo'ling!</i>"
    )
    bot.reply_to(message, text, reply_markup=get_main_reply_keyboard(message.from_user.id))

@bot.message_handler(func=lambda m: m.text == "⭐ VIP bo'lish")
@banned_user_check
def on_vip_button(message: types.Message):
    if message.from_user.id not in ADMIN_IDS and not check_subscription(message.from_user.id):
        show_subscription_message(message.chat.id)
        return

    user = get_user(message.from_user.id)
    is_active_vip = user and can_access_vip_content(user)
    
    if is_active_vip:
        tier_title = VIP_PRICES.get(user['vip_tier'], {}).get('title', 'Noma\'lum')
        if user['vip_tier'] == 'platinum':
            expire_info = "Umrbod"
        else:
            expire_date = datetime.fromisoformat(user['vip_expire'])
            expire_info = expire_date.strftime("%d.%m.%Y %H:%M")
        
        bot.reply_to(message, f"Siz allaqachon VIP a'zosiz.\n\n"
                              f"<b>Sizning tarifingiz:</b> {tier_title}\n"
                              f"<b>Obunangiz tugash sanasi:</b> {expire_info}")
    else:
        text = (
            f"<b>⭐ VIP obuna bilan cheksiz imkoniyatlarga ega bo'ling!</b>\n\n"
            f"O'zingizga mos tarifni tanlang va quyidagi tugmalardan birini bosing:"
        )
        kb = types.InlineKeyboardMarkup(row_width=1)
        for tier_key, tier_info in VIP_PRICES.items():
            kb.add(types.InlineKeyboardButton(f"{tier_info['title']} - {tier_info['price']:,} so'm", callback_data=f"choose_vip_{tier_key}"))
        
        bot.reply_to(message, text, reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data.startswith("choose_vip_"))
def cb_choose_vip_tier(callback: types.CallbackQuery):
    tier_key = callback.data.split("_")[2]
    if tier_key not in VIP_PRICES:
        bot.answer_callback_query(callback.id, "Xato tarif tanlandi.", show_alert=True)
        return

    tier_info = VIP_PRICES[tier_key]
    user_states[callback.from_user.id] = {"action": "awaiting_payment_screenshot", "tier": tier_key}
    
    text = (
        f"❗️ <b>DIQQAT! MUHIM QADAM!</b>\n\n"
        f"Siz <b>{tier_info['title']}</b> tarifini tanladingiz.\n"
        f"To'lov summasi: <b>{tier_info['price']:,} so'm</b>\n\n"
        f"To'lov uchun karta raqami:\n<b>{PAYMENT_INFO}</b>\n\n"
        f"To'lovni amalga oshirgandan so'ng, uning skrinshotini (rasmini) <b>DARHOL SHU YERGA YUBORING.</b>\n\n"
        f"❌ <b>BOSHQA TUGMALARNI BOSMANG</b>, aks holda to'lovni tasdiqlash jarayoni bekor bo'ladi va biz skrinshotni qabul qila olmaymiz.\n\n"
        f"<i>Skrinshot yuborilganidan so'ng, adminlar uni tekshirib, obunangizni faollashtirishadi.</i>"
    )
    bot.edit_message_text(text, callback.message.chat.id, callback.message.message_id)

@bot.message_handler(func=lambda m: m.text == "✍️ Adminga xabar yuborish")
@banned_user_check
def ask_for_message_to_admin(message: types.Message):
    if message.from_user.id not in ADMIN_IDS and not check_subscription(message.from_user.id):
        show_subscription_message(message.chat.id)
        return
    user_states[message.from_user.id] = {"action": "messaging_admin"}
    bot.reply_to(message, "Adminga yuboriladigan xabaringizni yozing (iltimos, ilova buyurtma berayotgan bo'lsangiz, uni aniq yozing):", reply_markup=types.ReplyKeyboardRemove())

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("reply_to_"))
def cb_reply_to_user(callback: types.CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        bot.answer_callback_query(callback.id, "Siz admin emassiz.")
        return
    user_id_to_reply = int(callback.data.split("_")[2])
    set_admin_state(callback.from_user.id, "replying_to_user", {"user_id": user_id_to_reply})
    bot.send_message(callback.message.chat.id, f"Foydalanuvchi (ID: {user_id_to_reply}) uchun javobingizni yozing:")
    bot.answer_callback_query(callback.id, "Javob yozish rejimiga o'tildi.")

@bot.callback_query_handler(func=lambda c: c.data and (c.data.startswith("pay_accept_") or c.data.startswith("pay_decline_")))
def cb_payment_action(callback: types.CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        bot.answer_callback_query(callback.id, "Siz admin emassiz.")
        return
    
    act, payment_id = callback.data.split("_")[1], int(callback.data.split("_")[2])
    cursor = conn.cursor()
    cursor.execute("SELECT p.user_id, p.status, p.requested_tier, u.telegram_id FROM payments p JOIN users u ON p.user_id = u.id WHERE p.id=?", (payment_id,))
    r = cursor.fetchone()
    if not r:
        bot.answer_callback_query(callback.id, "To'lov topilmadi.")
        return
    if r['status'] != 'pending':
        bot.answer_callback_query(callback.id, f"Bu so'rov allaqachon {r['status']} qilingan.", show_alert=True)
        bot.edit_message_reply_markup(chat_id=callback.message.chat.id, message_id=callback.message.message_id, reply_markup=None)
        return

    user_row_id, user_telegram_id, requested_tier = r['user_id'], r['telegram_id'], r['requested_tier']
    
    new_status = "accepted" if act == "accept" else "declined"
    with conn:
        conn.execute("UPDATE payments SET status=? WHERE id=?", (new_status, payment_id))
    
    if new_status == "accepted":
        if not requested_tier:
            bot.answer_callback_query(callback.id, "XATO: To'lovda tarif tanlanmagan!", show_alert=True)
            return
        make_user_vip_by_rowid(user_row_id, requested_tier)
        admin_feedback = "To'lov qabul qilindi va foydalanuvchi VIP qilindi."
        caption_suffix = "\n\n✅ QABUL QILINDI"
        if user_telegram_id:
            try:
                bot.send_message(user_telegram_id, "Sizning VIP to'lovingiz qabul qilindi. Tabriklaymiz! ⭐")
                send_rules_confirmation(user_telegram_id)
            except Exception as e: log.exception(f"user notify failed: {e}")
    else:
        admin_feedback = "To'lov rad etildi."
        caption_suffix = "\n\n❌ RAD ETILDI"
        if user_telegram_id:
            try: bot.send_message(user_telegram_id, "Sizning VIP to'lovingiz rad etildi. Adminga murojaat qiling.")
            except Exception as e: log.exception(f"user notify failed: {e}")
    
    bot.answer_callback_query(callback.id, admin_feedback)
    if callback.message.caption:
      bot.edit_message_caption(callback.message.caption + caption_suffix, chat_id=callback.message.chat.id, message_id=callback.message.message_id, reply_markup=None)


# --- YANGILANGAN FUNKSIYA ---
@bot.message_handler(content_types=['photo', 'document', 'video', 'audio', 'voice'])
@banned_user_check
def content_handler(message: types.Message):
    uid = message.from_user.id
    state = get_admin_state(uid)

    # Admin fayl qo'shish jarayoni
    if uid in ADMIN_IDS and state and state.get("action") == "adding_files":
        folder_id = state["temp"].get("folder_id")
        is_vip_flag = state["temp"].get("is_vip", 0)
        
        file_type = message.content_type
        if file_type == 'photo': file_id = message.photo[-1].file_id
        elif file_type == 'document': file_id = message.document.file_id
        elif file_type == 'video': file_id = message.video.file_id
        elif file_type == 'audio': file_id = message.audio.file_id
        elif file_type == 'voice': file_id = message.voice.file_id
        else: return

        with conn:
            conn.execute("INSERT INTO files (folder_id, file_type, file_id, caption, is_vip, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                         (folder_id, file_type, file_id, message.caption or "", is_vip_flag, now_iso()))
        bot.reply_to(message, f"{file_type.capitalize()} saqlandi. Davom ettiring yoki /cancel yozib bekor qiling.")
        return

    user_state = user_states.get(uid, {})
    
    # Foydalanuvchi to'lov skrinshotini yuborish jarayoni
    if message.content_type in ['photo', 'document'] and user_state.get("action") == "awaiting_payment_screenshot":
        tier = user_state.get("tier")
        if not tier:
            bot.reply_to(message, "Iltimos, avval VIP tarifini tanlang.")
            return

        add_user_if_not_exists(message.from_user)
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM users WHERE telegram_id=?", (uid,))
        user_row = cursor.fetchone()
        if not user_row:
            bot.reply_to(message, "Xatolik yuz berdi. Iltimos /start ni bosing.")
            return

        user_row_id = user_row['id']
        
        # Rasm yoki hujjat (fayl) ID'sini olish
        if message.content_type == 'photo':
            file_id = message.photo[-1].file_id
        else: # 'document' bo'lsa
            file_id = message.document.file_id

        with conn:
            cursor.execute("INSERT INTO payments (user_id, screenshot_file_id, created_at, requested_tier) VALUES (?, ?, ?, ?)",
                           (user_row_id, file_id, now_iso(), tier))
        payment_id = cursor.lastrowid
        del user_states[uid]

        user = message.from_user
        tier_title = VIP_PRICES.get(tier, {}).get('title', "Noma'lum")
        text = (f"Yangi VIP to'lov so'rovi:\n\n"
                f"👤 <b>Ism:</b> {user.full_name.replace('<', '&lt;')}\n"
                f"🔗 <b>Username:</b> @{user.username if user.username else 'Mavjud emas'}\n"
                f"🆔 <b>ID:</b> <code>{user.id}</code>\n"
                f"🧾 <b>To'lov ID:</b> {payment_id}\n"
                f"💎 <b>Tanlangan tarif:</b> {tier_title}")

        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.add(
            types.InlineKeyboardButton("Qabul qilish ✅", callback_data=f"pay_accept_{payment_id}"),
            types.InlineKeyboardButton("Rad etish ❌", callback_data=f"pay_decline_{payment_id}")
        )
        
        # Adminga rasm yoki faylni to'g'ri yuborish
        for aid in ADMIN_IDS:
            try: 
                if message.content_type == 'photo':
                    bot.send_photo(aid, file_id, caption=text, reply_markup=kb)
                else: # 'document' bo'lsa
                    bot.send_document(aid, file_id, caption=text, reply_markup=kb)
            except Exception as e: 
                log.warning("Admin %s ga xabar yuborib bo'lmadi: %s", aid, e)
                
        bot.reply_to(message, "To'lov skrinshoti adminlarga yuborildi. Tasdiqlanishni kuting.", reply_markup=get_main_reply_keyboard(uid))
        return
# --- YANGILANGAN FUNKSIYA TUGADI ---


user_nav = {}

@bot.message_handler(func=lambda m: m.text == "⬅️ Orqaga")
@banned_user_check
def go_back(message: types.Message):
    uid = message.from_user.id
    
    if uid in ADMIN_IDS and get_admin_state(uid):
        state = get_admin_state(uid)
        if state.get("action") == "managing_content":
            current_folder_id = state.get("temp", {}).get("current_folder_id")
            if current_folder_id is None:
                show_admin_panel(message)
                return
            
            cursor = conn.cursor()
            cursor.execute("SELECT parent_id FROM folders WHERE id=?", (current_folder_id,))
            res = cursor.fetchone()
            parent_id = res['parent_id'] if res else None
            
            parent_title = "Asosiy bo'limlar"
            if parent_id:
                cursor.execute("SELECT title FROM folders WHERE id=?", (parent_id,))
                title_res = cursor.fetchone()
                parent_title = title_res['title'] if title_res else "..."

            show_folder_management_menu(uid, parent_id, parent_title)
            return

    curr_folder_id = user_nav.get(uid)
    if not curr_folder_id:
        go_home(message)
        return
        
    cursor = conn.cursor()
    cursor.execute("SELECT parent_id FROM folders WHERE id=?", (curr_folder_id,))
    r = cursor.fetchone()
    parent_id = r['parent_id'] if r else None
    user_nav[uid] = parent_id

    if parent_id is None:
        go_home(message)
    else:
        cursor.execute("SELECT title FROM folders WHERE id=?", (parent_id,))
        title_res = cursor.fetchone()
        title = title_res['title'] if title_res else "Orqaga"
        bot.reply_to(message, f"Bo'lim: {title}", reply_markup=get_reply_keyboard_for_folder(parent_id))

@bot.message_handler(func=lambda m: m.text == "🔍 Qidiruv")
@banned_user_check
def search_start(message: types.Message):
    user_states[message.from_user.id] = {"action": "searching"}
    bot.reply_to(message, "Qidirish uchun ilova yoki o'yin nomini yozing:", reply_markup=types.ReplyKeyboardRemove())

@bot.message_handler(func=lambda m: m.text == "🔥 Ommabop")
@banned_user_check
def popular_files(message: types.Message):
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM files WHERE download_count > 0 ORDER BY download_count DESC LIMIT 10")
    files = cursor.fetchall()
    if not files:
        bot.reply_to(message, "Hozircha ommabop fayllar mavjud emas.")
        return

    text = "<b>🔥 Eng ommabop 10 ta fayl:</b>\n\n"
    for i, file in enumerate(files):
        caption = file['caption'] or file['file_type']
        text += f"{i+1}. {caption[:50]}... ({file['download_count']} marta yuklangan)\n"

    kb = types.InlineKeyboardMarkup(row_width=2)
    for file in files:
        caption = file['caption'] or f"Fayl #{file['id']}"
        kb.add(types.InlineKeyboardButton(caption[:30], callback_data=f"getfile_{file['id']}"))
        
    bot.reply_to(message, text, reply_markup=kb)

@bot.message_handler(func=lambda m: m.text == "📥 Ilovaga buyurtma berish")
@banned_user_check
def request_app_start(message: types.Message):
    user = get_user(message.from_user.id)
    if not user or not can_access_vip_content(user):
        bot.reply_to(message, "Kechirasiz, bu funksiya faqat VIP a'zolar uchun mavjud. VIP bo'lish uchun '⭐ VIP bo'lish' tugmasini bosing.")
        return
        
    user_states[message.from_user.id] = {"action": "request_app_name"}
    bot.reply_to(message, "Buyurtma bermoqchi bo'lgan ilova yoki o'yin nomini yozing:", reply_markup=types.ReplyKeyboardRemove())

@bot.callback_query_handler(func=lambda c: c.data.startswith("getfile_"))
def cb_get_file(callback: types.CallbackQuery):
    file_id = int(callback.data.split("_")[1])
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM files WHERE id=?", (file_id,))
    file = cursor.fetchone()
    if not file:
        bot.answer_callback_query(callback.id, "Fayl topilmadi.", show_alert=True)
        return
    
    uid = callback.from_user.id
    current_user = get_user(uid)
    is_admin = uid in ADMIN_IDS

    cursor.execute("SELECT is_vip FROM folders WHERE id=?", (file['folder_id'],))
    folder = cursor.fetchone()
    is_vip_folder = folder['is_vip'] if folder else False

    if (file['is_vip'] or is_vip_folder) and not is_admin and not can_access_vip_content(current_user):
        bot.answer_callback_query(callback.id, "Bu VIP kontent. Sizda ruxsat yo'q.", show_alert=True)
        return
        
    should_protect = bool(file['is_vip'] or is_vip_folder)
    try:
        if file['file_type'] == "text": bot.send_message(uid, file['caption'] or "...", protect_content=should_protect)
        elif file['file_type'] == "photo": bot.send_photo(uid, file['file_id'], caption=file['caption'], protect_content=should_protect)
        elif file['file_type'] == "video": bot.send_video(uid, file['file_id'], caption=file['caption'], protect_content=should_protect)
        elif file['file_type'] == "document": bot.send_document(uid, file['file_id'], caption=file['caption'], protect_content=should_protect)
        
        with conn:
            conn.execute("UPDATE files SET download_count = download_count + 1 WHERE id=?", (file['id'],))
        bot.answer_callback_query(callback.id)
    except Exception as e:
        log.exception(f"sending content error from callback: {e}")
        bot.answer_callback_query(callback.id, "Faylni yuborishda xatolik.", show_alert=True)

@bot.message_handler(func=lambda message: True, content_types=['text'])
@banned_user_check
def handle_text(message: types.Message):
    uid, text = message.from_user.id, (message.text or "").strip()
    is_admin = uid in ADMIN_IDS
    
    if text.startswith("/"): return

    if not is_admin and not check_subscription(uid):
        show_subscription_message(uid)
        return

    current_user = get_user(uid)

    user_state = user_states.get(uid, {})
    if user_state:
        action = user_state.get("action")
        if action == "searching":
            del user_states[uid]
            search_term = f"%{text}%"
            cursor = conn.cursor()
            cursor.execute("SELECT id, title FROM folders WHERE title LIKE ? LIMIT 5", (search_term,))
            folders = cursor.fetchall()
            cursor.execute("SELECT id, caption FROM files WHERE caption LIKE ? LIMIT 10", (search_term,))
            files = cursor.fetchall()

            if not folders and not files:
                bot.reply_to(message, "Hech narsa topilmadi.", reply_markup=get_main_reply_keyboard(uid))
                return

            kb = types.InlineKeyboardMarkup(row_width=1)
            results_text = "<b>🔍 Qidiruv natijalari:</b>\n\n"
            if folders:
                results_text += "📂 Bo'limlar:\n"
                for folder in folders:
                    kb.add(types.InlineKeyboardButton(f"📂 {folder['title']}", callback_data=f"goto_folder_{folder['id']}"))
            if files:
                results_text += "📄 Fayllar:\n"
                for file in files:
                    kb.add(types.InlineKeyboardButton(f"📄 {file['caption'][:40]}", callback_data=f"getfile_{file['id']}"))
            
            bot.reply_to(message, results_text, reply_markup=kb)
            return
        
        if action == "request_app_name":
            user_states[uid] = {"action": "request_app_details", "app_name": text}
            bot.reply_to(message, "Yaxshi. Endi ilova haqida qo'shimcha ma'lumot (masalan, versiyasi, kerakli funksiyalari) yozing. Agar qo'shimcha ma'lumot bo'lmasa, 'yoq' deb yozing.")
            return

        if action == "request_app_details":
            app_name = user_state.get("app_name")
            details = text if text.lower() != 'yoq' else "Qo'shimcha ma'lumot berilmagan"
            
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM users WHERE telegram_id=?", (uid,))
            user_row_id = cursor.fetchone()['id']

            with conn:
                conn.execute("INSERT INTO app_requests (user_id, app_name, details, created_at) VALUES (?, ?, ?, ?)",
                             (user_row_id, app_name, details, now_iso()))
                req_id = cursor.lastrowid
            
            del user_states[uid]
            bot.reply_to(message, "Rahmat! Buyurtmangiz qabul qilindi va adminga yuborildi.", reply_markup=get_main_reply_keyboard(uid))
            
            user = message.from_user
            admin_text = (f"<b>Yangi ilova buyurtmasi #{req_id}</b>\n\n"
                          f"Foydalanuvchi: @{user.username or user.id}\n"
                          f"<b>Ilova nomi:</b> {app_name}\n"
                          f"<b>Izoh:</b> {details}")
            for admin_id in ADMIN_IDS:
                bot.send_message(admin_id, admin_text)
            return

    if user_states.get(uid, {}).get("action") == "messaging_admin":
        user = message.from_user
        user_status = "⭐ VIP" if (current_user and current_user['is_vip']) else "✅ Oddiy"
        
        user_info = (f"Yangi xabar ({user_status}):\n\n"
                     f"👤 <b>Kimdan:</b> {user.full_name.replace('<', '&lt;')}\n"
                     f"🔗 <b>Username:</b> @{user.username if user.username else 'Mavjud emas'}\n"
                     f"🆔 <b>ID:</b> <code>{user.id}</code>")
        reply_kb = types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("Javob yozish ↩️", callback_data=f"reply_to_{uid}"))
        for admin_id in ADMIN_IDS:
            try:
                bot.send_message(admin_id, user_info)
                bot.copy_message(admin_id, uid, message.message_id, reply_markup=reply_kb)
            except Exception as e: log.error(f"Adminga xabar yuborishda xato: {e}")
        bot.reply_to(message, "Xabaringiz adminga yuborildi.", reply_markup=get_main_reply_keyboard(uid))
        del user_states[uid]
        return

    state = get_admin_state(uid)
    if is_admin and state:
        action, temp = state.get("action"), state.get("temp", {})
        cursor = conn.cursor()

        if action == "manage_user_ask_id":
            try:
                target_user_id = int(text)
                target_user = get_user(target_user_id)
                if not target_user:
                    bot.reply_to(message, "Bunday IDga ega foydalanuvchi topilmadi.")
                    clear_admin_state(uid)
                    return
                
                clear_admin_state(uid)
                
                status = "Oddiy"
                if target_user['is_vip']:
                    tier_title = VIP_PRICES.get(target_user['vip_tier'], {}).get('title', 'Noma\'lum')
                    status = f"⭐ VIP ({tier_title})"
                if target_user['is_banned']:
                    status = "🚫 BLOKLANGAN"

                user_info_text = (
    f"<b>Foydalanuvchi ma'lumotlari:</b>\n"
    f"<b>ID:</b> <code>{target_user['telegram_id']}</code>\n"
    f"<b>Username:</b> @{target_user['username'] or 'yo‘q'}\n"
    f"<b>Status:</b> {status}\n"
    f"<b>A'zo bo'lgan sana:</b> {target_user['created_at'][:10]}\n"
    f"<b>VIP tugash sanasi:</b> {target_user['vip_expire'][:10] if target_user['vip_expire'] else 'Mavjud emas'}"

                )
                
                kb = types.InlineKeyboardMarkup(row_width=2)
                if target_user['is_vip']:
                    kb.add(types.InlineKeyboardButton("❌ VIPni olib tashlash", callback_data=f"usermod_removevip_{target_user['id']}"))
                else:
                    kb.add(types.InlineKeyboardButton("⭐ VIP berish", callback_data=f"usermod_givevip_{target_user['id']}"))
                
                if target_user['is_banned']:
                    kb.add(types.InlineKeyboardButton("✅ Blokdan yechish", callback_data=f"usermod_unban_{target_user['id']}"))
                else:
                    kb.add(types.InlineKeyboardButton("🚫 Bloklash", callback_data=f"usermod_ban_{target_user['id']}"))

                bot.reply_to(message, user_info_text, reply_markup=kb)

            except ValueError:
                bot.reply_to(message, "ID raqamlardan iborat bo'lishi kerak.")
            return

        if action == "replying_to_user":
            user_id_to_reply = temp.get("user_id")
            try:
                bot.send_message(user_id_to_reply, "<b>Admindan javob:</b>")
                bot.copy_message(user_id_to_reply, uid, message.message_id)
                bot.reply_to(message, f"Javob foydalanuvchiga (ID: {user_id_to_reply}) yuborildi.")
            except Exception as e:
                bot.reply_to(message, f"Xabar yuborishda xatolik: {e}")
            clear_admin_state(uid)
            return

        if action == "adding_files":
             with conn:
                conn.execute("INSERT INTO files (folder_id, file_type, caption, is_vip, created_at) VALUES (?, 'text', ?, ?, ?)",
                           (temp.get("folder_id"), text, temp.get("is_vip", 0), now_iso()))
             bot.reply_to(message, "Matn saqlandi. Yana yuboring yoki /cancel yozib bekor qiling.")
             return

        if action == "creating_category_ask_name":
            temp["title"] = text
            kb = types.ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
            kb.add(types.KeyboardButton("Ochiq (bepul)"), types.KeyboardButton("VIP (pullik)"), types.KeyboardButton("Bekor qilish"))
            set_admin_state(uid, "creating_category_ask_type", temp)
            bot.reply_to(message, "Kategoriya turi qanday bo'lsin?", reply_markup=kb)
            return

        if action == "creating_category_ask_type":
            if "bekor qilish" in text.lower():
                clear_admin_state(uid)
                show_folder_management_menu(uid, temp.get("parent_id"))
                return
            is_vip = 1 if "vip" in text.lower() else 0
            with conn:
                conn.execute("INSERT INTO folders (title, parent_id, is_vip, created_by_admin_id, created_at) VALUES (?, ?, ?, ?, ?)",
                           (temp["title"], temp.get("parent_id"), is_vip, uid, now_iso()))
            bot.reply_to(message, f"'{temp['title']}' nomli yangi kategoriya yaratildi.")
            clear_admin_state(uid)
            show_folder_management_menu(uid, temp.get("parent_id"))
            return

        if action == "renaming_folder_ask_name":
            with conn:
                conn.execute("UPDATE folders SET title=? WHERE id=?", (text, temp.get("folder_id")))
            bot.reply_to(message, "Kategoriya nomi muvaffaqiyatli o'zgartirildi.")
            clear_admin_state(uid)
            show_folder_management_menu(uid, temp.get("parent_id"))
            return

        if action == "managing_content":
            current_folder_id = temp.get("current_folder_id")
            
            clicked_folder = find_folder_by_title_and_parent(text, current_folder_id)
            if clicked_folder:
                show_folder_management_menu(uid, clicked_folder['id'], clicked_folder['title'])
                return
            
            if "Kategoriya qo'shish" in text:
                set_admin_state(uid, "creating_category_ask_name", {"parent_id": current_folder_id})
                bot.reply_to(message, "Yangi kategoriya uchun nom yuboring:", reply_markup=types.ReplyKeyboardRemove())
                return
            
            if "Fayl qo'shish" in text and current_folder_id:
                kb = types.ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
                kb.add(types.KeyboardButton("Ochiq fayl"), types.KeyboardButton("VIP fayl"), types.KeyboardButton("Bekor qilish"))
                set_admin_state(uid, "adding_files_ask_type", {"folder_id": current_folder_id})
                bot.reply_to(message, "Fayllar turi qanday bo'lsin?", reply_markup=kb)
                return

            if "Fayllarni ko'rish" in text and current_folder_id:
                cursor.execute("SELECT * FROM files WHERE folder_id=? ORDER BY id", (current_folder_id,))
                files = cursor.fetchall()
                if not files:
                    bot.reply_to(message, "Bu kategoriyada fayllar mavjud emas.")
                    return
                bot.reply_to(message, f"Jami {len(files)} ta fayl topildi. Har bir faylni o'chirish uchun uning ostidagi tugmani bosing.")
                for f in files:
                    kb = types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("🗑️ O'chirish", callback_data=f"admin_delete_file_{f['id']}"))
                    try:
                        if f['file_type'] == "text": bot.send_message(uid, f['caption'] or "...", reply_markup=kb)
                        elif f['file_type'] == "photo": bot.send_photo(uid, f['file_id'], caption=f['caption'], reply_markup=kb)
                        elif f['file_type'] == "video": bot.send_video(uid, f['file_id'], caption=f['caption'], reply_markup=kb)
                        elif f['file_type'] == "document": bot.send_document(uid, f['file_id'], caption=f['caption'], reply_markup=kb)
                    except Exception as e:
                        log.error(f"Admin faylini yuborishda xato: {e}")
                return

            if "Nomini o'zgartirish" in text and current_folder_id:
                cursor.execute("SELECT parent_id FROM folders WHERE id=?", (current_folder_id,))
                res = cursor.fetchone()
                set_admin_state(uid, "renaming_folder_ask_name", {"folder_id": current_folder_id, "parent_id": res['parent_id'] if res else None})
                bot.reply_to(message, "Kategoriya uchun yangi nom yuboring:", reply_markup=types.ReplyKeyboardRemove())
                return

            if "VIP/Oddiy almashtirish" in text and current_folder_id:
                cursor.execute("SELECT is_vip FROM folders WHERE id=?", (current_folder_id,))
                r = cursor.fetchone()
                if r:
                    new_status = 0 if r['is_vip'] else 1
                    with conn: conn.execute("UPDATE folders SET is_vip=? WHERE id=?", (new_status, current_folder_id))
                    bot.reply_to(message, f"Kategoriya holati yangilandi: {'VIP' if new_status else 'Oddiy'}")
                return
            
            if "Kategoriyani o'chirish" in text and current_folder_id:
                 cursor.execute("SELECT is_closed, parent_id FROM folders WHERE id=?", (current_folder_id,))
                 r = cursor.fetchone()
                 if r and r['is_closed'] == 1:
                     bot.reply_to(message, "Bu asosiy bo'limni o'chirib bo'lmaydi.")
                     return
                 
                 with conn:
                     conn.execute("DELETE FROM files WHERE folder_id=?", (current_folder_id,))
                     conn.execute("DELETE FROM folders WHERE parent_id=?", (current_folder_id,))
                     conn.execute("DELETE FROM folders WHERE id=?", (current_folder_id,))
                 
                 bot.reply_to(message, f"Kategoriya va uning ichidagi barcha ma'lumotlar o'chirildi.")
                 show_folder_management_menu(uid, r['parent_id'] if r else None)
                 return

        if action == "adding_files_ask_type":
            if "bekor qilish" in text.lower():
                clear_admin_state(uid)
                show_folder_management_menu(uid, temp.get("folder_id"))
                return
            is_vip = 1 if "vip" in text.lower() else 0
            set_admin_state(uid, "adding_files", {"folder_id": temp['folder_id'], "is_vip": is_vip})
            bot.reply_to(message, f"Endi {('VIP' if is_vip else 'Ochiq')} fayl yoki matnlarni yuboring. To'xtatish uchun /cancel buyrug'ini yozing.", reply_markup=types.ReplyKeyboardRemove())
            return
            
    parent_id = user_nav.get(uid)
    folder_row = find_folder_by_title_and_parent(text, parent_id)
    if not folder_row:
        return
        
    folder_id, title, is_vip_folder = folder_row['id'], folder_row['title'], folder_row['is_vip']
    
    if is_vip_folder and not is_admin and not can_access_vip_content(current_user):
        if current_user and current_user['is_vip'] and not current_user['rules_accepted']:
            bot.reply_to(message, "Bu bo'limga kirishdan avval VIP qoidalarini tasdiqlashingiz kerak.")
            send_rules_confirmation(uid)
        else:
            kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
            kb.add(types.KeyboardButton("⭐ VIP bo'lish"), types.KeyboardButton("⬅️ Orqaga"), types.KeyboardButton("🏠 Bosh menyu"))
            bot.reply_to(message, "Bu bo'lim faqat VIP uchun. VIP bo'lishni xohlaysizmi?", reply_markup=kb)
        return

    cursor = conn.cursor()
    cursor.execute("SELECT id FROM folders WHERE parent_id=?", (folder_id,))
    if cursor.fetchone():
        user_nav[uid] = folder_id
        bot.reply_to(message, f"Bo'lim: {title}", reply_markup=get_reply_keyboard_for_folder(folder_id))
        return

    files = cursor.execute("SELECT * FROM files WHERE folder_id=? ORDER BY id", (folder_id,)).fetchall()
    if not files:
        bot.send_message(uid, "Bu bo'limda hali kontent mavjud emas.")
        return

    for file in files:
        if file['is_vip'] and not is_admin and not can_access_vip_content(current_user):
            continue
        
        should_protect = bool(file['is_vip'] or is_vip_folder)

        try:
            if file['file_type'] == "text": bot.send_message(uid, file['caption'] or "...", protect_content=should_protect)
            elif file['file_type'] == "photo": bot.send_photo(uid, file['file_id'], caption=file['caption'], protect_content=should_protect)
            elif file['file_type'] == "video": bot.send_video(uid, file['file_id'], caption=file['caption'], protect_content=should_protect)
            elif file['file_type'] == "document": bot.send_document(uid, file['file_id'], caption=file['caption'], protect_content=should_protect)
            
            if not is_admin: 
                with conn:
                    conn.execute("UPDATE files SET download_count = download_count + 1 WHERE id=?", (file['id'],))

            time.sleep(0.2)
        except Exception as e:
            log.exception(f"sending content error: {e}")
            bot.send_message(uid, f"Faylni yuborishda xatolik yuz berdi (ID: {file['id']})")

@bot.callback_query_handler(func=lambda c: c.data.startswith("goto_folder_"))
def cb_goto_folder(callback: types.CallbackQuery):
    folder_id = int(callback.data.split("_")[2])
    cursor = conn.cursor()
    cursor.execute("SELECT title FROM folders WHERE id=?", (folder_id,))
    folder = cursor.fetchone()
    if not folder:
        bot.answer_callback_query(callback.id, "Bo'lim topilmadi.", show_alert=True)
        return
    
    user_nav[callback.from_user.id] = folder_id
    bot.send_message(callback.from_user.id, f"Bo'lim: {folder['title']}", reply_markup=get_reply_keyboard_for_folder(folder_id))
    bot.answer_callback_query(callback.id)

@bot.callback_query_handler(func=lambda c: c.data.startswith("usermod_"))
def cb_usermod_action(callback: types.CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS: return

    parts = callback.data.split("_")
    action, user_row_id = parts[1], int(parts[2])
    
    with conn:
        if action == "removevip":
            conn.execute("UPDATE users SET is_vip=0, vip_expire=NULL, vip_tier=NULL, rules_accepted=0 WHERE id=?", (user_row_id,))
            bot.answer_callback_query(callback.id, "Foydalanuvchidan VIP status olib tashlandi.")
        elif action == "ban":
            conn.execute("UPDATE users SET is_banned=1 WHERE id=?", (user_row_id,))
            bot.answer_callback_query(callback.id, "Foydalanuvchi bloklandi.")
        elif action == "unban":
            conn.execute("UPDATE users SET is_banned=0 WHERE id=?", (user_row_id,))
            bot.answer_callback_query(callback.id, "Foydalanuvchi blokdan yechildi.")
        elif action == "givevip":
            kb = types.InlineKeyboardMarkup(row_width=1)
            for tier, info in VIP_PRICES.items():
                kb.add(types.InlineKeyboardButton(info['title'], callback_data=f"givevip_{tier}_{user_row_id}"))
            bot.edit_message_text("Qaysi VIP tarifni bermoqchisiz?", callback.message.chat.id, callback.message.message_id, reply_markup=kb)
            return
            
    bot.delete_message(callback.message.chat.id, callback.message.message_id)

@bot.callback_query_handler(func=lambda c: c.data.startswith("givevip_"))
def cb_givevip_tier(callback: types.CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS: return

    parts = callback.data.split("_")
    tier, user_row_id = parts[1], int(parts[2])
    
    make_user_vip_by_rowid(user_row_id, tier)
    
    bot.delete_message(callback.message.chat.id, callback.message.message_id)
    bot.answer_callback_query(callback.id, f"Foydalanuvchiga {VIP_PRICES[tier]['title']} berildi.", show_alert=True)

if __name__ == "__main__":
    if not isinstance(CHANNEL_ID, int) or not str(CHANNEL_ID).startswith("-100"):
        log.critical("XATOLIK: `CHANNEL_ID` noto'g'ri kiritilgan! U -100 dan boshlanishi kerak.")
    else:
        setup_initial_folders()
        cleanup_old_categories()
        
        log.info("Bot `telebot` kutubxonasida ishga tushdi...")
        while True:
            try:
                bot.polling(non_stop=True)
            except Exception as e:
                log.error(f"Bot pollingda to'xtadi: {e}")
                time.sleep(2) # Qayta ishga tushishdan oldin 2 soniya kutish
# --- END OF FILE bot.py ---