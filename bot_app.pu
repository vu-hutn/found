import random
import sqlite3
import time
import logging
import os
from datetime import datetime, timedelta
from typing import Optional

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandObject
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.utils.keyboard import InlineKeyboardBuilder

# =========================================================
# КОНФИГ
# =========================================================
BOT_TOKEN = os.getenv("BOT_TOKEN", "YOUR_TOKEN")
DB_PATH = "/tmp/bot.db"          # на Vercel только /tmp writable
LOBBY_TIMEOUT = 120
RPS_TIMEOUT = 60
MIN_BET = 10
START_BALANCE = 1000
DAILY_BASE = 500
DAILY_STREAK_BONUS = 100
DAILY_STREAK_MAX = 7
REF_BONUS_INVITER = 1000
REF_BONUS_INVITEE = 500

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("cosmic")
SPACE = "🌌 <b>COSMIC CASINO</b> 🌌\n\n"

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# =========================================================
# БАЗА ДАННЫХ
# =========================================================
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = db()
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            balance INTEGER DEFAULT 1000,
            total_games INTEGER DEFAULT 0,
            wins INTEGER DEFAULT 0,
            losses INTEGER DEFAULT 0,
            referrer_id INTEGER,
            ref_count INTEGER DEFAULT 0,
            daily_streak INTEGER DEFAULT 0,
            last_daily TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS friends (
            user_id INTEGER, friend_id INTEGER,
            PRIMARY KEY (user_id, friend_id)
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS game_stats (
            user_id INTEGER, game_name TEXT,
            wins INTEGER DEFAULT 0, losses INTEGER DEFAULT 0,
            PRIMARY KEY (user_id, game_name)
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER, game_name TEXT, mode TEXT,
            bet INTEGER, payout INTEGER, win INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()

# --- упрощённые функции (всё так же, как раньше) ---
def get_user(user_id, username=None, first_name=None):
    conn = db(); c = conn.cursor()
    c.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
    row = c.fetchone()
    if not row:
        c.execute("INSERT INTO users (user_id, username, first_name, balance) VALUES (?, ?, ?, ?)",
                  (user_id, username, first_name, START_BALANCE))
        conn.commit()
        c.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        row = c.fetchone()
    else:
        c.execute("UPDATE users SET username = ?, first_name = ? WHERE user_id = ?",
                  (username, first_name, user_id))
        conn.commit()
        c.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        row = c.fetchone()
    conn.close(); return row

def update_balance(user_id, delta):
    conn = db(); conn.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (delta, user_id))
    conn.commit(); conn.close()

def try_spend(user_id, amount):
    conn = db()
    cur = conn.execute("UPDATE users SET balance = balance - ? WHERE user_id = ? AND balance >= ?",
                       (amount, user_id, amount))
    conn.commit(); ok = cur.rowcount > 0; conn.close(); return ok

def record_game(user_id, game_name, win, mode="", bet=0, payout=0):
    conn = db(); c = conn.cursor()
    c.execute("UPDATE users SET total_games = total_games + 1, wins = wins + ?, losses = losses + ? WHERE user_id = ?",
              (1 if win else 0, 0 if win else 1, user_id))
    c.execute("""INSERT INTO game_stats (user_id, game_name, wins, losses) VALUES (?, ?, ?, ?)
        ON CONFLICT(user_id, game_name) DO UPDATE SET wins = wins + excluded.wins, losses = losses + excluded.losses""",
        (user_id, game_name, 1 if win else 0, 0 if win else 1))
    c.execute("INSERT INTO history (user_id, game_name, mode, bet, payout, win) VALUES (?, ?, ?, ?, ?, ?)",
              (user_id, game_name, mode, bet, payout, 1 if win else 0))
    conn.commit(); conn.close()

def get_history(user_id, limit=5):
    conn = db()
    rows = conn.execute("SELECT game_name, mode, bet, payout, win FROM history WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                        (user_id, limit)).fetchall()
    conn.close(); return rows

def get_leaderboard(limit=10):
    conn = db()
    rows = conn.execute("SELECT first_name, username, balance FROM users ORDER BY balance DESC LIMIT ?", (limit,)).fetchall()
    conn.close(); return rows

def get_game_leaderboard(game_name, limit=10):
    conn = db()
    rows = conn.execute("""SELECT u.first_name, u.username, gs.wins FROM game_stats gs
        JOIN users u ON u.user_id = gs.user_id WHERE gs.game_name = ?
        ORDER BY gs.wins DESC LIMIT ?""", (game_name, limit)).fetchall()
    conn.close(); return rows

def get_ref_leaderboard(limit=10):
    conn = db()
    rows = conn.execute("SELECT first_name, username, ref_count FROM users WHERE ref_count > 0 ORDER BY ref_count DESC LIMIT ?", (limit,)).fetchall()
    conn.close(); return rows

def find_user_by_username(username):
    if not username: return None
    username = username.lstrip("@").lower()
    conn = db()
    row = conn.execute("SELECT * FROM users WHERE lower(username) = ?", (username,)).fetchone()
    conn.close(); return row

def add_friend(user_id, friend_id):
    if user_id == friend_id: return False
    conn = db()
    conn.execute("INSERT OR IGNORE INTO friends (user_id, friend_id) VALUES (?, ?)", (user_id, friend_id))
    conn.commit(); conn.close(); return True

def remove_friend(user_id, friend_id):
    conn = db()
    conn.execute("DELETE FROM friends WHERE user_id = ? AND friend_id = ?", (user_id, friend_id))
    conn.commit(); conn.close()

def get_friends(user_id):
    conn = db()
    rows = conn.execute("""SELECT u.user_id, u.first_name, u.username, u.balance
        FROM friends f JOIN users u ON u.user_id = f.friend_id
        WHERE f.user_id = ? ORDER BY u.balance DESC""", (user_id,)).fetchall()
    conn.close(); return rows

def set_referrer(user_id, referrer_id):
    if user_id == referrer_id: return False
    conn = db()
    row = conn.execute("SELECT referrer_id FROM users WHERE user_id = ?", (user_id,)).fetchone()
    if not row or row["referrer_id"] is not None:
        conn.close(); return False
    ref = conn.execute("SELECT user_id FROM users WHERE user_id = ?", (referrer_id,)).fetchone()
    if not ref:
        conn.close(); return False
    conn.execute("UPDATE users SET referrer_id = ? WHERE user_id = ?", (referrer_id, user_id))
    conn.execute("UPDATE users SET ref_count = ref_count + 1 WHERE user_id = ?", (referrer_id,))
    conn.commit(); conn.close(); return True

def claim_daily(user_id):
    conn = db()
    row = conn.execute("SELECT last_daily, daily_streak FROM users WHERE user_id = ?", (user_id,)).fetchone()
    if not row:
        conn.close(); return False, 0, 0, "Пользователь не найден."
    now = datetime.utcnow()
    streak = row["daily_streak"] or 0
    last_str = row["last_daily"]
    if last_str:
        try: last = datetime.fromisoformat(last_str)
        except ValueError: last = None
        if last and now - last < timedelta(hours=24):
            left = timedelta(hours=24) - (now - last)
            conn.close()
            return False, 0, streak, f"Бонус уже получен. Через {left.seconds//3600}ч {(left.seconds%3600)//60}м."
        streak = min(streak + 1, DAILY_STREAK_MAX) if last and now - last <= timedelta(hours=48) else 1
    else:
        streak = 1
    amount = DAILY_BASE + (streak - 1) * DAILY_STREAK_BONUS
    conn.execute("UPDATE users SET last_daily = ?, daily_streak = ? WHERE user_id = ?", (now.isoformat(), streak, user_id))
    conn.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, user_id))
    conn.commit(); conn.close()
    return True, amount, streak, "ok"

# =========================================================
# ИГРЫ
# =========================================================
CHANCES = {"x2": 0.20, "x3": 0.10, "x4": 0.05}
def play_solo(bet, mode):
    if random.random() < CHANCES[mode]:
        mult = int(mode[1]); return True, bet * mult, f"🎉 Победа! x{mult}"
    return False, 0, "💀 Проигрыш"

GAMES = {
    "rocket":    {"name": "🚀 Ракета",         "kind": "solo", "func": play_solo},
    "mines":     {"name": "💣 Мины",           "kind": "solo", "func": play_solo},
    "roulette":  {"name": "🎡 Рулетка",        "kind": "solo", "func": play_solo},
    "dice":      {"name": "🎲 Кости",          "kind": "solo", "func": play_solo},
    "slots":     {"name": "🎰 Слоты",          "kind": "solo", "func": play_solo},
    "blackjack": {"name": "🃏 Блэкджек",       "kind": "solo", "func": play_solo},
    "wheel":     {"name": "☸️ Колесо",         "kind": "solo", "func": play_solo},
    "crash":     {"name": "📉 Краш",           "kind": "solo", "func": play_solo},
    "race":      {"name": "🏎 Гонки (2)",      "kind": "pvp2"},
    "duel":      {"name": "⚔️ Дуэль (2)",      "kind": "pvp2", "rps": True},
    "archery":   {"name": "🏹 Стрельба (2)",   "kind": "pvp2"},
    "battle":    {"name": "👑 Батл-рояль (3)", "kind": "pvp3"},
    "triathlon": {"name": "🏅 Триатлон (3)",   "kind": "pvp3"},
}

# =========================================================
# PVP ЛОББИ (в памяти процесса)
# =========================================================
class Lobby:
    def __init__(self, lid, game_key, mode, bet, creator_id, needed, chat_id, message_id):
        self.id = lid; self.game_key = game_key; self.mode = mode; self.bet = bet
        self.creator_id = creator_id; self.players = [creator_id]; self.needed = needed
        self.chat_id = chat_id; self.message_id = message_id
        self.created_at = time.time(); self.finished = False
        self.rps_choices = {}
LOBBIES: dict[int, Lobby] = {}
USER_IN_LOBBY: dict[int, int] = {}

# =========================================================
# КЛАВИАТУРЫ
# =========================================================
def main_menu():
    b = InlineKeyboardBuilder()
    b.button(text="👤 Профиль", callback_data="tab_profile")
    b.button(text="🎮 Игры", callback_data="tab_games")
    b.button(text="👥 Друзья", callback_data="tab_friends")
    b.button(text="🏆 Лидеры", callback_data="tab_leaders")
    b.button(text="🎁 Бонус", callback_data="tab_bonus")
    b.button(text="🔗 Рефералы", callback_data="tab_ref")
    b.adjust(2, 2, 2); return b.as_markup()

def games_menu():
    b = InlineKeyboardBuilder()
    for k, d in GAMES.items(): b.button(text=d["name"], callback_data=f"game_{k}")
    b.button(text="🔙 В главное меню", callback_data="tab_main")
    b.adjust(2, 2, 2, 2, 2, 2, 1, 1); return b.as_markup()

def mode_menu(key):
    b = InlineKeyboardBuilder()
    b.button(text="x2 (20%)", callback_data=f"mode_{key}_x2")
    b.button(text="x3 (10%)", callback_data=f"mode_{key}_x3")
    b.button(text="x4 (5%)",  callback_data=f"mode_{key}_x4")
    b.button(text="🔙 Назад", callback_data="tab_games"); b.adjust(3, 1); return b.as_markup()

def friends_menu():
    b = InlineKeyboardBuilder()
    b.button(text="➕ Добавить друга", callback_data="friend_add")
    b.button(text="🗑 Удалить друга", callback_data="friend_remove")
    b.button(text="🔙 В главное меню", callback_data="tab_main")
    b.adjust(1, 1, 1); return b.as_markup()

def leaders_menu():
    b = InlineKeyboardBuilder()
    b.button(text="💰 По балансу", callback_data="lb_balance")
    b.button(text="🔗 По рефералам", callback_data="lb_refs")
    for k, d in GAMES.items(): b.button(text=d["name"], callback_data=f"lb_game_{k}")
    b.button(text="🔙 В главное меню", callback_data="tab_main")
    b.adjust(1, 1, 2, 2, 2, 2, 2, 1); return b.as_markup()

def lobby_join_kb(lid):
    b = InlineKeyboardBuilder()
    b.button(text="✅ Присоединиться", callback_data=f"lobby_join_{lid}")
    b.button(text="❌ Отменить", callback_data=f"lobby_cancel_{lid}")
    b.adjust(1, 1); return b.as_markup()

def rps_kb(lid):
    b = InlineKeyboardBuilder()
    b.button(text="🪨 Камень", callback_data=f"rps_rock_{lid}")
    b.button(text="✂️ Ножницы", callback_data=f"rps_scissors_{lid}")
    b.button(text="📄 Бумага", callback_data=f"rps_paper_{lid}")
    b.adjust(3); return b.as_markup()

def bonus_menu(can):
    b = InlineKeyboardBuilder()
    if can: b.button(text="🎁 Забрать бонус", callback_data="claim_daily")
    b.button(text="🔙 В главное меню", callback_data="tab_main")
    b.adjust(1, 1); return b.as_markup()

def ref_menu(bot_username, user_id):
    b = InlineKeyboardBuilder()
    b.button(text="📤 Поделиться ссылкой",
             url=f"https://t.me/share/url?url=https://t.me/{bot_username}?start=ref_{user_id}&text=Залетай в Cosmic Casino! 🌌")
    b.button(text="🔙 В главное меню", callback_data="tab_main")
    b.adjust(1, 1); return b.as_markup()

# =========================================================
# FSM
# =========================================================
class BetState(StatesGroup): waiting_bet = State()
class FriendState(StatesGroup): waiting_username = State()
class FriendRemoveState(StatesGroup): waiting_username = State()

async def safe_edit(call: CallbackQuery, text, kb=None):
    try: await call.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    except Exception as e: log.debug("edit failed: %s", e)

# =========================================================
# ХЕНДЛЕРЫ
# =========================================================
@dp.message(Command("start"))
async def cmd_start(message: Message, command: CommandObject):
    get_user(message.from_user.id, message.from_user.username, message.from_user.first_name)
    ref_text = ""
    if (command.args or "").startswith("ref_"):
        try: rid = int(command.args.replace("ref_", ""))
        except ValueError: rid = None
        if rid and set_referrer(message.from_user.id, rid):
            update_balance(rid, REF_BONUS_INVITER)
            update_balance(message.from_user.id, REF_BONUS_INVITEE)
            ref_text = f"\n🎉 Ты пришёл по приглашению! Бонус: <b>{REF_BONUS_INVITEE}</b> ⭐\n"
            try: await bot.send_message(rid, f"🌌 Новый игрок по твоей ссылке! +{REF_BONUS_INVITER} ⭐", parse_mode="HTML")
            except Exception: pass
    await message.answer(
        "🌌 <b>Добро пожаловать в Cosmic Casino!</b>\n" + ref_text +
        "\nВыбирай вкладку ниже. 🎁 Не забудь забрать ежедневный бонус!",
        reply_markup=main_menu(), parse_mode="HTML")

@dp.callback_query(F.data == "tab_main")
async def tab_main(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await safe_edit(call, "🌌 <b>Главное меню</b>", main_menu()); await call.answer()

@dp.callback_query(F.data == "tab_profile")
async def tab_profile(call: CallbackQuery):
    row = get_user(call.from_user.id, call.from_user.username, call.from_user.first_name)
    hist = get_history(call.from_user.id)
    htxt = "\n🕘 <b>Последние игры:</b>\n" + "".join(
        f"{'✅' if h['win'] else '❌'} {h['game_name']} | {h['mode']} | {h['bet']} → {h['payout']}\n" for h in hist
    ) if hist else "\n🕘 <i>История пуста.</i>\n"
    text = (f"{SPACE}👤 <b>Профиль</b>\n\n"
            f"🆔 ID: <code>{row['user_id']}</code>\n📛 Имя: {row['first_name']}\n"
            f"🔗 Username: @{row['username'] if row['username'] else '—'}\n"
            f"💰 Баланс: <b>{row['balance']}</b> ⭐\n"
            f"🎮 Игр: {row['total_games']} | ✅ {row['wins']} | ❌ {row['losses']}\n"
            f"🔥 Стрик: {row['daily_streak'] or 0}/{DAILY_STREAK_MAX}\n"
            f"🔗 Приглашено: {row['ref_count'] or 0}\n{htxt}")
    await safe_edit(call, text, main_menu()); await call.answer()

@dp.callback_query(F.data == "tab_games")
async def tab_games(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await safe_edit(call, f"{SPACE}🎮 <b>Выбери игру</b>\n\nСоло: 8\nНа двоих: 3\nНа троих: 2",
                    games_menu()); await call.answer()

@dp.callback_query(F.data == "tab_friends")
async def tab_friends(call: CallbackQuery, state: FSMContext):
    await state.clear()
    fr = get_friends(call.from_user.id)
    body = "\n".join(f"• {f['first_name'] or f['username'] or 'Игрок'} (@{f['username'] or '—'}) — {f['balance']} ⭐" for f in fr) if fr else "<i>Пока никого нет.</i>"
    await safe_edit(call, f"{SPACE}👥 <b>Друзья</b>\n\n{body}", friends_menu()); await call.answer()

@dp.callback_query(F.data == "tab_leaders")
async def tab_leaders(call: CallbackQuery):
    await safe_edit(call, f"{SPACE}🏆 <b>Лидеры</b>", leaders_menu()); await call.answer()

@dp.callback_query(F.data == "tab_bonus")
async def tab_bonus(call: CallbackQuery):
    row = get_user(call.from_user.id, call.from_user.username, call.from_user.first_name)
    can = True
    last = row["last_daily"]
    if last:
        try: can = datetime.utcnow() - datetime.fromisoformat(last) >= timedelta(hours=24)
        except Exception: can = True
    streak = row["daily_streak"] or 0
    if can:
        ns = min(streak + 1, DAILY_STREAK_MAX); amt = DAILY_BASE + (ns - 1) * DAILY_STREAK_BONUS
        body = f"🎁 <b>Ежедневный бонус</b>\n\n🔥 Стрик: {streak}/{DAILY_STREAK_MAX}\nСледующий бонус: <b>{amt}</b> ⭐"
    else:
        body = f"🎁 <b>Ежедневный бонус</b>\n\n🔥 Стрик: {streak}/{DAILY_STREAK_MAX}\n⏳ Бонус уже получен."
    await safe_edit(call, f"{SPACE}{body}", bonus_menu(can)); await call.answer()

@dp.callback_query(F.data == "claim_daily")
async def claim_daily_handler(call: CallbackQuery):
    get_user(call.from_user.id, call.from_user.username, call.from_user.first_name)
    ok, amount, streak, msg = claim_daily(call.from_user.id)
    if ok:
        await safe_edit(call, f"{SPACE}🎁 <b>Бонус получен!</b>\n\n💰 +<b>{amount}</b> ⭐\n🔥 Стрик: {streak}/{DAILY_STREAK_MAX}", bonus_menu(False))
        await call.answer(f"+{amount} ⭐")
    else:
        await call.answer(msg, show_alert=True)

@dp.callback_query(F.data == "tab_ref")
async def tab_ref(call: CallbackQuery):
    row = get_user(call.from_user.id, call.from_user.username, call.from_user.first_name)
    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start=ref_{call.from_user.id}"
    text = (f"{SPACE}🔗 <b>Реферальная система</b>\n\n"
            f"За друга: <b>{REF_BONUS_INVITER}</b> ⭐ тебе и <b>{REF_BONUS_INVITEE}</b> ⭐ другу.\n"
            f"👥 Приглашено: <b>{row['ref_count'] or 0}</b>\n\nТвоя ссылка:\n<code>{link}</code>")
    await safe_edit(call, text, ref_menu(me.username, call.from_user.id)); await call.answer()

@dp.callback_query(F.data == "lb_refs")
async def lb_refs(call: CallbackQuery):
    rows = get_ref_leaderboard()
    text = f"{SPACE}🔗 <b>Топ по рефералам</b>\n\n" + "".join(
        f"{i}. {r['first_name'] or r['username'] or 'Игрок'} — <b>{r['ref_count']}</b>\n" for i, r in enumerate(rows, 1)
    ) if rows else f"{SPACE}🔗 <b>Топ по рефералам</b>\n\n<i>Пока пусто.</i>"
    await safe_edit(call, text, leaders_menu()); await call.answer()

@dp.callback_query(F.data == "lb_balance")
async def lb_balance(call: CallbackQuery):
    rows = get_leaderboard()
    text = f"{SPACE}💰 <b>Топ по балансу</b>\n\n" + "".join(
        f"{i}. {r['first_name'] or r['username'] or 'Игрок'} — <b>{r['balance']}</b> ⭐\n" for i, r in enumerate(rows, 1)
    ) if rows else f"{SPACE}💰 <b>Топ по балансу</b>\n\n<i>Пока пусто.</i>"
    await safe_edit(call, text, leaders_menu()); await call.answer()

@dp.callback_query(F.data.startswith("lb_game_"))
async def lb_game(call: CallbackQuery):
    key = call.data.replace("lb_game_", ""); d = GAMES.get(key)
    if not d: await call.answer("Ошибка"); return
    rows = get_game_leaderboard(d["name"])
    text = f"{SPACE}🏆 <b>Топ: {d['name']}</b>\n\n" + "".join(
        f"{i}. {r['first_name'] or r['username'] or 'Игрок'} — <b>{r['wins']}</b>\n" for i, r in enumerate(rows, 1)
    ) if rows else f"{SPACE}🏆 <b>Топ: {d['name']}</b>\n\n<i>Пока пусто.</i>"
    await safe_edit(call, text, leaders_menu()); await call.answer()

@dp.callback_query(F.data == "friend_add")
async def friend_add(call: CallbackQuery, state: FSMContext):
    await state.set_state(FriendState.waiting_username)
    await safe_edit(call, f"{SPACE}➕ <b>Добавить друга</b>\n\nОтправь @username или /cancel.")
    await call.answer()

@dp.message(FriendState.waiting_username, F.text)
async def friend_add_process(message: Message, state: FSMContext):
    t = message.text.strip()
    if t == "/cancel":
        await state.clear(); await message.answer("Отменено.", reply_markup=friends_menu()); return
    target = find_user_by_username(t)
    if not target:
        await message.answer("❌ Не нашёл.", reply_markup=friends_menu()); await state.clear(); return
    if target["user_id"] == message.from_user.id:
        await message.answer("❌ Нельзя себя.", reply_markup=friends_menu()); await state.clear(); return
    add_friend(message.from_user.id, target["user_id"])
    await message.answer(f"✅ Добавлен: {target['first_name'] or target['username']}", reply_markup=friends_menu())
    await state.clear()

@dp.callback_query(F.data == "friend_remove")
async def friend_remove(call: CallbackQuery, state: FSMContext):
    if not get_friends(call.from_user.id):
        await call.answer("Список пуст.", show_alert=True); return
    await state.set_state(FriendRemoveState.waiting_username)
    await safe_edit(call, f"{SPACE}🗑 <b>Удалить друга</b>\n\nОтправь @username или /cancel.")
    await call.answer()

@dp.message(FriendRemoveState.waiting_username, F.text)
async def friend_remove_process(message: Message, state: FSMContext):
    t = message.text.strip()
    if t == "/cancel":
        await state.clear(); await message.answer("Отменено.", reply_markup=friends_menu()); return
    target = find_user_by_username(t)
    if not target:
        await message.answer("❌ Не найден.", reply_markup=friends_menu()); await state.clear(); return
    remove_friend(message.from_user.id, target["user_id"])
    await message.answer(f"🗑 Удалён: {target['first_name'] or target['username']}", reply_markup=friends_menu())
    await state.clear()

@dp.callback_query(F.data.startswith("game_"))
async def choose_game(call: CallbackQuery, state: FSMContext):
    await state.clear()
    key = call.data.replace("game_", ""); d = GAMES.get(key)
    if not d: await call.answer("Ошибка"); return
    note = "\n👥 PvP на 2." if d["kind"] == "pvp2" else ("\n👥 PvP на 3." if d["kind"] == "pvp3" else "")
    await safe_edit(call, f"{SPACE}<b>{d['name']}</b>{note}\n\nВыбери множитель:", mode_menu(key))
    await call.answer()

@dp.callback_query(F.data.startswith("mode_"))
async def choose_mode(call: CallbackQuery, state: FSMContext):
    parts = call.data.split("_")
    if len(parts) != 3: await call.answer("Ошибка"); return
    _, key, mode = parts; d = GAMES.get(key)
    if not d: await call.answer("Ошибка"); return
    await state.update_data(game_key=key, mode=mode); await state.set_state(BetState.waiting_bet)
    hint = f"Соло. Введи ставку (мин. {MIN_BET})." if d["kind"] == "solo" else "PvP. Введи ставку — создам лобби."
    await safe_edit(call, f"{SPACE}<b>{d['name']}</b> | <b>{mode}</b>\n\n{hint}")
    await call.answer()

@dp.message(BetState.waiting_bet, F.text)
async def process_bet(message: Message, state: FSMContext):
    data = await state.get_data()
    key, mode = data.get("game_key"), data.get("mode")
    if not key or not mode:
        await message.answer("Сессия истекла.", reply_markup=main_menu()); await state.clear(); return
    try: bet = int(message.text.strip())
    except ValueError: await message.answer("❌ Введи целое число."); return
    if bet < MIN_BET: await message.answer(f"❌ Мин. {MIN_BET} ⭐"); return
    row = get_user(message.from_user.id, message.from_user.username, message.from_user.first_name)
    if bet > row["balance"]: await message.answer(f"❌ Мало средств ({row['balance']})."); return
    game = GAMES[key]; await state.clear()

    if game["kind"] == "solo":
        if not try_spend(message.from_user.id, bet): await message.answer("❌ Мало средств."); return
        win, payout, detail = game["func"](bet, mode)
        if win:
            update_balance(message.from_user.id, payout)
            record_game(message.from_user.id, game["name"], True, mode, bet, payout)
            text = f"{SPACE}<b>{game['name']}</b> | {mode}\n\n{detail}\n\n💰 {bet} ⭐\n✅ Выигрыш: <b>{payout}</b> ⭐"
        else:
            record_game(message.from_user.id, game["name"], False, mode, bet, 0)
            text = f"{SPACE}<b>{game['name']}</b> | {mode}\n\n{detail}\n\n💰 {bet} ⭐ списано."
        await message.answer(text, reply_markup=games_menu(), parse_mode="HTML"); return

    # PVP
    if message.from_user.id in USER_IN_LOBBY:
        await message.answer("❌ Ты уже в лобби."); return
    if not try_spend(message.from_user.id, bet): await message.answer("❌ Мало средств."); return
    needed = 2 if game["kind"] == "pvp2" else 3
    lid = int(time.time() * 1000) % 10_000_000
    sent = await message
