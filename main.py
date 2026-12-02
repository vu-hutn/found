import asyncio
import random
import sqlite3
import time
import logging
from datetime import datetime, timedelta
from typing import Optional

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandObject
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.utils.keyboard import InlineKeyboardBuilder

# =========================================================
# КОНФИГ
# =========================================================
BOT_TOKEN = "YOUR_TOKEN"
DB_PATH = "bot.db"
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
            user_id INTEGER,
            friend_id INTEGER,
            PRIMARY KEY (user_id, friend_id)
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS game_stats (
            user_id INTEGER,
            game_name TEXT,
            wins INTEGER DEFAULT 0,
            losses INTEGER DEFAULT 0,
            PRIMARY KEY (user_id, game_name)
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            game_name TEXT,
            mode TEXT,
            bet INTEGER,
            payout INTEGER,
            win INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()

def _migrate_columns():
    """Добавляет новые колонки в старую БД, если её создавали ранней версией."""
    conn = db()
    cols = [r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()]
    for col, ddl in [
        ("referrer_id", "INTEGER"),
        ("ref_count", "INTEGER DEFAULT 0"),
        ("daily_streak", "INTEGER DEFAULT 0"),
        ("last_daily", "TEXT"),
    ]:
        if col not in cols:
            try:
                conn.execute(f"ALTER TABLE users ADD COLUMN {col} {ddl}")
            except sqlite3.OperationalError:
                pass
    conn.commit()
    conn.close()

def get_user(user_id, username=None, first_name=None):
    conn = db()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
    row = c.fetchone()
    if not row:
        c.execute(
            "INSERT INTO users (user_id, username, first_name, balance) VALUES (?, ?, ?, ?)",
            (user_id, username, first_name, START_BALANCE)
        )
        conn.commit()
        c.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        row = c.fetchone()
    else:
        c.execute(
            "UPDATE users SET username = ?, first_name = ? WHERE user_id = ?",
            (username, first_name, user_id)
        )
        conn.commit()
        c.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        row = c.fetchone()
    conn.close()
    return row

def update_balance(user_id, delta):
    conn = db()
    conn.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (delta, user_id))
    conn.commit()
    conn.close()

def get_balance(user_id):
    conn = db()
    row = conn.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)).fetchone()
    conn.close()
    return row["balance"] if row else 0

def try_spend(user_id, amount):
    conn = db()
    cur = conn.execute(
        "UPDATE users SET balance = balance - ? WHERE user_id = ? AND balance >= ?",
        (amount, user_id, amount)
    )
    conn.commit()
    ok = cur.rowcount > 0
    conn.close()
    return ok

def record_game(user_id, game_name, win: bool, mode: str = "", bet: int = 0, payout: int = 0):
    conn = db()
    c = conn.cursor()
    c.execute(
        "UPDATE users SET total_games = total_games + 1, wins = wins + ?, losses = losses + ? WHERE user_id = ?",
        (1 if win else 0, 0 if win else 1, user_id)
    )
    c.execute("""
        INSERT INTO game_stats (user_id, game_name, wins, losses)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(user_id, game_name) DO UPDATE SET
            wins = wins + excluded.wins,
            losses = losses + excluded.losses
    """, (user_id, game_name, 1 if win else 0, 0 if win else 1))
    c.execute(
        "INSERT INTO history (user_id, game_name, mode, bet, payout, win) VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, game_name, mode, bet, payout, 1 if win else 0)
    )
    conn.commit()
    conn.close()

def get_history(user_id, limit=5):
    conn = db()
    rows = conn.execute(
        "SELECT game_name, mode, bet, payout, win FROM history "
        "WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user_id, limit)
    ).fetchall()
    conn.close()
    return rows

def get_leaderboard(limit=10):
    conn = db()
    rows = conn.execute(
        "SELECT first_name, username, balance FROM users ORDER BY balance DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return rows

def get_game_leaderboard(game_name, limit=10):
    conn = db()
    rows = conn.execute("""
        SELECT u.first_name, u.username, gs.wins
        FROM game_stats gs
        JOIN users u ON u.user_id = gs.user_id
        WHERE gs.game_name = ?
        ORDER BY gs.wins DESC LIMIT ?
    """, (game_name, limit)).fetchall()
    conn.close()
    return rows

def get_ref_leaderboard(limit=10):
    conn = db()
    rows = conn.execute(
        "SELECT first_name, username, ref_count FROM users "
        "WHERE ref_count > 0 ORDER BY ref_count DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return rows

def find_user_by_username(username: str):
    if not username:
        return None
    username = username.lstrip("@").lower()
    conn = db()
    row = conn.execute("SELECT * FROM users WHERE lower(username) = ?", (username,)).fetchone()
    conn.close()
    return row

def add_friend(user_id, friend_id):
    if user_id == friend_id:
        return False
    conn = db()
    conn.execute("INSERT OR IGNORE INTO friends (user_id, friend_id) VALUES (?, ?)", (user_id, friend_id))
    conn.commit()
    conn.close()
    return True

def remove_friend(user_id, friend_id):
    conn = db()
    conn.execute("DELETE FROM friends WHERE user_id = ? AND friend_id = ?", (user_id, friend_id))
    conn.commit()
    conn.close()

def get_friends(user_id):
    conn = db()
    rows = conn.execute("""
        SELECT u.user_id, u.first_name, u.username, u.balance
        FROM friends f
        JOIN users u ON u.user_id = f.friend_id
        WHERE f.user_id = ?
        ORDER BY u.balance DESC
    """, (user_id,)).fetchall()
    conn.close()
    return rows

# ---------- РЕФЕРАЛЬНАЯ СИСТЕМА ----------
def set_referrer(user_id, referrer_id):
    """Привязывает реферера, если у пользователя его ещё нет. Возвращает True при успехе."""
    if user_id == referrer_id:
        return False
    conn = db()
    row = conn.execute("SELECT referrer_id FROM users WHERE user_id = ?", (user_id,)).fetchone()
    if not row or row["referrer_id"] is not None:
        conn.close()
        return False
    # реферер существует?
    ref = conn.execute("SELECT user_id FROM users WHERE user_id = ?", (referrer_id,)).fetchone()
    if not ref:
        conn.close()
        return False
    conn.execute("UPDATE users SET referrer_id = ? WHERE user_id = ?", (referrer_id, user_id))
    conn.execute("UPDATE users SET ref_count = ref_count + 1 WHERE user_id = ?", (referrer_id,))
    conn.commit()
    conn.close()
    return True

def get_ref_count(user_id):
    conn = db()
    row = conn.execute("SELECT ref_count FROM users WHERE user_id = ?", (user_id,)).fetchone()
    conn.close()
    return row["ref_count"] if row else 0

# ---------- ЕЖЕДНЕВНЫЙ БОНУС ----------
def claim_daily(user_id):
    """
    Возвращает (ok, amount, streak, message).
    Проверяет 24 часа с последнего получения, обновляет streak.
    """
    conn = db()
    row = conn.execute(
        "SELECT last_daily, daily_streak FROM users WHERE user_id = ?", (user_id,)
    ).fetchone()
    if not row:
        conn.close()
        return False, 0, 0, "Пользователь не найден."

    now = datetime.utcnow()
    last_str = row["last_daily"]
    streak = row["daily_streak"] or 0

    if last_str:
        try:
            last = datetime.fromisoformat(last_str)
        except ValueError:
            last = None
        if last and now - last < timedelta(hours=24):
            left = timedelta(hours=24) - (now - last)
            hours = left.seconds // 3600
            minutes = (left.seconds % 3600) // 60
            conn.close()
            return False, 0, streak, f"Бонус уже получен. Возвращайся через {hours}ч {minutes}м."

        # streak продолжается, если зашли в течение 48 часов
        if last and now - last <= timedelta(hours=48):
            streak = min(streak + 1, DAILY_STREAK_MAX)
        else:
            streak = 1
    else:
        streak = 1

    amount = DAILY_BASE + (streak - 1) * DAILY_STREAK_BONUS

    conn.execute(
        "UPDATE users SET last_daily = ?, daily_streak = ? WHERE user_id = ?",
        (now.isoformat(), streak, user_id)
    )
    conn.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, user_id))
    conn.commit()
    conn.close()
    return True, amount, streak, "ok"

# =========================================================
# ИГРЫ
# =========================================================
CHANCES = {"x2": 0.20, "x3": 0.10, "x4": 0.05}

def play_solo(bet, mode):
    if random.random() < CHANCES[mode]:
        mult = int(mode[1])
        return True, bet * mult, f"🎉 Победа! x{mult}"
    return False, 0, "💀 Проигрыш"

def rocket_game(bet, mode):    return play_solo(bet, mode)
def mines_game(bet, mode):     return play_solo(bet, mode)
def roulette_game(bet, mode):  return play_solo(bet, mode)
def dice_game(bet, mode):      return play_solo(bet, mode)
def slots_game(bet, mode):     return play_solo(bet, mode)
def blackjack_game(bet, mode): return play_solo(bet, mode)
def wheel_game(bet, mode):     return play_solo(bet, mode)
def crash_game(bet, mode):     return play_solo(bet, mode)

GAMES = {
    "rocket":    {"name": "🚀 Ракета",          "kind": "solo", "func": rocket_game},
    "mines":     {"name": "💣 Мины",            "kind": "solo", "func": mines_game},
    "roulette":  {"name": "🎡 Рулетка",         "kind": "solo", "func": roulette_game},
    "dice":      {"name": "🎲 Кости",           "kind": "solo", "func": dice_game},
    "slots":     {"name": "🎰 Слоты",           "kind": "solo", "func": slots_game},
    "blackjack": {"name": "🃏 Блэкджек",        "kind": "solo", "func": blackjack_game},
    "wheel":     {"name": "☸️ Колесо фортуны",  "kind": "solo", "func": wheel_game},
    "crash":     {"name": "📉 Краш",            "kind": "solo", "func": crash_game},
    "race":      {"name": "🏎 Гонки (2)",       "kind": "pvp2"},
    "duel":      {"name": "⚔️ Дуэль (2)",       "kind": "pvp2", "rps": True},
    "archery":   {"name": "🏹 Стрельба (2)",    "kind": "pvp2"},
    "battle":    {"name": "👑 Батл-рояль (3)",  "kind": "pvp3"},
    "triathlon": {"name": "🏅 Триатлон (3)",    "kind": "pvp3"},
}

# =========================================================
# PVP-ЛОББИ
# =========================================================
class Lobby:
    def __init__(self, lobby_id, game_key, mode, bet, creator_id, needed, chat_id, message_id):
        self.id = lobby_id
        self.game_key = game_key
        self.mode = mode
        self.bet = bet
        self.creator_id = creator_id
        self.players = [creator_id]
        self.needed = needed
        self.chat_id = chat_id
        self.message_id = message_id
        self.created_at = time.time()
        self.finished = False
        self.rps_choices: dict[int, str] = {}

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
    b.adjust(2, 2, 2)
    return b.as_markup()

def games_menu():
    b = InlineKeyboardBuilder()
    for key, data in GAMES.items():
        b.button(text=data["name"], callback_data=f"game_{key}")
    b.button(text="🔙 В главное меню", callback_data="tab_main")
    b.adjust(2, 2, 2, 2, 2, 2, 1, 1)
    return b.as_markup()

def mode_menu(game_cb: str):
    b = InlineKeyboardBuilder()
    b.button(text="x2 (20%)", callback_data=f"mode_{game_cb}_x2")
    b.button(text="x3 (10%)", callback_data=f"mode_{game_cb}_x3")
    b.button(text="x4 (5%)",  callback_data=f"mode_{game_cb}_x4")
    b.button(text="🔙 Назад", callback_data="tab_games")
    b.adjust(3, 1)
    return b.as_markup()

def friends_menu():
    b = InlineKeyboardBuilder()
    b.button(text="➕ Добавить друга", callback_data="friend_add")
    b.button(text="🗑 Удалить друга", callback_data="friend_remove")
    b.button(text="🔙 В главное меню", callback_data="tab_main")
    b.adjust(1, 1, 1)
    return b.as_markup()

def leaders_menu():
    b = InlineKeyboardBuilder()
    b.button(text="💰 По балансу", callback_data="lb_balance")
    b.button(text="🔗 По рефералам", callback_data="lb_refs")
    for key, data in GAMES.items():
        b.button(text=data["name"], callback_data=f"lb_game_{key}")
    b.button(text="🔙 В главное меню", callback_data="tab_main")
    b.adjust(1, 1, 2, 2, 2, 2, 2, 1)
    return b.as_markup()

def lobby_join_kb(lobby_id):
    b = InlineKeyboardBuilder()
    b.button(text="✅ Присоединиться", callback_data=f"lobby_join_{lobby_id}")
    b.button(text="❌ Отменить", callback_data=f"lobby_cancel_{lobby_id}")
    b.adjust(1, 1)
    return b.as_markup()

def rps_kb(lobby_id):
    b = InlineKeyboardBuilder()
    b.button(text="🪨 Камень", callback_data=f"rps_rock_{lobby_id}")
    b.button(text="✂️ Ножницы", callback_data=f"rps_scissors_{lobby_id}")
    b.button(text="📄 Бумага", callback_data=f"rps_paper_{lobby_id}")
    b.adjust(3)
    return b.as_markup()

def bonus_menu(can_claim: bool):
    b = InlineKeyboardBuilder()
    if can_claim:
        b.button(text="🎁 Забрать бонус", callback_data="claim_daily")
    b.button(text="🔙 В главное меню", callback_data="tab_main")
    b.adjust(1, 1)
    return b.as_markup()

def ref_menu(bot_username: str, user_id: int):
    b = InlineKeyboardBuilder()
    b.button(
        text="📤 Поделиться ссылкой",
        url=f"https://t.me/share/url?url=https://t.me/{bot_username}?start=ref_{user_id}"
            f"&text=Залетай в Cosmic Casino! 🌌"
    )
    b.button(text="🔙 В главное меню", callback_data="tab_main")
    b.adjust(1, 1)
    return b.as_markup()

# =========================================================
# БОТ / FSM
# =========================================================
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

class BetState(StatesGroup):
    waiting_bet = State()

class FriendState(StatesGroup):
    waiting_username = State()

class FriendRemoveState(StatesGroup):
    waiting_username = State()

# =========================================================
# ХЕЛПЕРЫ
# =========================================================
async def safe_edit(call: CallbackQuery, text: str, kb=None):
    try:
        await call.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    except Exception as e:
        log.debug("edit failed: %s", e)

async def get_bot_username() -> str:
    me = await bot.get_me()
    return me.username

def daily_available(user_row) -> bool:
    last_str = user_row["last_daily"]
    if not last_str:
        return True
    try:
        last = datetime.fromisoformat(last_str)
    except ValueError:
        return True
    return datetime.utcnow() - last >= timedelta(hours=24)

# =========================================================
# СТАРТ + РЕФЕРАЛ
# =========================================================
@dp.message(Command("start"))
async def cmd_start(message: Message, command: CommandObject):
    # создаём/обновляем пользователя ДО обработки реферала
    get_user(message.from_user.id, message.from_user.username, message.from_user.first_name)

    ref_arg = command.args or ""
    ref_text = ""
    if ref_arg.startswith("ref_"):
        try:
            referrer_id = int(ref_arg.replace("ref_", ""))
        except ValueError:
            referrer_id = None
        if referrer_id:
            ok = set_referrer(message.from_user.id, referrer_id)
            if ok:
                update_balance(referrer_id, REF_BONUS_INVITER)
                update_balance(message.from_user.id, REF_BONUS_INVITEE)
                ref_text = (
                    f"\n🎉 Ты пришёл по приглашению! Бонус: <b>{REF_BONUS_INVITEE}</b> ⭐\n"
                    f"<i>Пригласивший тоже получил {REF_BONUS_INVITER} ⭐</i>\n"
                )
                # уведомим пригласившего
                try:
                    await bot.send_message(
                        referrer_id,
                        f"🌌 По твоей ссылке пришёл новый игрок!\n"
                        f"💰 +{REF_BONUS_INVITER} ⭐",
                        parse_mode="HTML"
                    )
                except Exception:
                    pass

    await message.answer(
        "🌌 <b>Добро пожаловать в Cosmic Casino!</b>\n"
        f"{ref_text}\n"
        "Выбирай вкладку ниже. Аккаунт привязан к твоему Telegram ID — баланс не потеряется.\n\n"
        "🎁 Не забудь забрать ежедневный бонус!",
        reply_markup=main_menu(), parse_mode="HTML"
    )

# =========================================================
# ВКЛАДКИ
# =========================================================
@dp.callback_query(F.data == "tab_main")
async def tab_main(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await safe_edit(call, "🌌 <b>Главное меню</b>", main_menu())
    await call.answer()

@dp.callback_query(F.data == "tab_profile")
async def tab_profile(call: CallbackQuery):
    row = get_user(call.from_user.id, call.from_user.username, call.from_user.first_name)
    history = get_history(call.from_user.id, 5)
    if history:
        hist_text = "\n🕘 <b>Последние игры:</b>\n"
        for h in history:
            mark = "✅" if h["win"] else "❌"
            hist_text += f"{mark} {h['game_name']} | {h['mode']} | ставка {h['bet']} → {h['payout']}\n"
    else:
        hist_text = "\n🕘 <i>История пуста.</i>\n"

    streak = row["daily_streak"] or 0
    text = (
        f"{SPACE}👤 <b>Профиль</b>\n\n"
        f"🆔 ID: <code>{row['user_id']}</code>\n"
        f"📛 Имя: {row['first_name']}\n"
        f"🔗 Username: @{row['username'] if row['username'] else '—'}\n"
        f"💰 Баланс: <b>{row['balance']}</b> ⭐\n"
        f"🎮 Игр: {row['total_games']} | ✅ {row['wins']} | ❌ {row['losses']}\n"
        f"🔥 Дейли-стрик: {streak}/{DAILY_STREAK_MAX}\n"
        f"🔗 Приглашено: {row['ref_count'] or 0}\n"
        f"{hist_text}\n"
        f"<i>Аккаунт привязан к Telegram ID.</i>"
    )
    await safe_edit(call, text, main_menu())
    await call.answer()

@dp.callback_query(F.data == "tab_games")
async def tab_games(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await safe_edit(
        call,
        f"{SPACE}🎮 <b>Выбери игру</b>\n\n"
        f"Соло: 8 игр\nНа двоих: 3 игры\nНа троих: 2 игры\n\n"
        f"<i>Сначала игра, затем множитель.</i>",
        games_menu()
    )
    await call.answer()

@dp.callback_query(F.data == "tab_friends")
async def tab_friends(call: CallbackQuery, state: FSMContext):
    await state.clear()
    friends = get_friends(call.from_user.id)
    if friends:
        body = "\n".join(
            f"• {f['first_name'] or f['username'] or 'Игрок'} (@{f['username'] or '—'}) — {f['balance']} ⭐"
            for f in friends
        )
    else:
        body = "<i>Пока никого нет. Добавь друга по @username.</i>"
    await safe_edit(call, f"{SPACE}👥 <b>Друзья</b>\n\n{body}", friends_menu())
    await call.answer()

@dp.callback_query(F.data == "tab_leaders")
async def tab_leaders(call: CallbackQuery):
    await safe_edit(call, f"{SPACE}🏆 <b>Лидеры</b>\n\nВыбери категорию:", leaders_menu())
    await call.answer()

# =========================================================
# ЕЖЕДНЕВНЫЙ БОНУС
# =========================================================
@dp.callback_query(F.data == "tab_bonus")
async def tab_bonus(call: CallbackQuery):
    row = get_user(call.from_user.id, call.from_user.username, call.from_user.first_name)
    can = daily_available(row)
    streak = row["daily_streak"] or 0
    if can:
        next_streak = min(streak + 1, DAILY_STREAK_MAX)
        amount = DAILY_BASE + (next_streak - 1) * DAILY_STREAK_BONUS
        body = (
            f"🎁 <b>Ежедневный бонус</b>\n\n"
            f"🔥 Текущий стрик: {streak}/{DAILY_STREAK_MAX}\n"
            f"Следующий бонус: <b>{amount}</b> ⭐ (стрик {next_streak})\n\n"
            f"<i>Заходи каждый день — бонус растёт до +{DAILY_STREAK_BONUS} за день стрика.</i>"
        )
    else:
        body = (
            f"🎁 <b>Ежедневный бонус</b>\n\n"
            f"🔥 Стрик: {streak}/{DAILY_STREAK_MAX}\n"
            f"⏳ Бонус уже получен. Возвращайся позже."
        )
    await safe_edit(call, f"{SPACE}{body}", bonus_menu(can))
    await call.answer()

@dp.callback_query(F.data == "claim_daily")
async def claim_daily_handler(call: CallbackQuery):
    get_user(call.from_user.id, call.from_user.username, call.from_user.first_name)
    ok, amount, streak, msg = claim_daily(call.from_user.id)
    if ok:
        await safe_edit(
            call,
            f"{SPACE}🎁 <b>Бонус получен!</b>\n\n"
            f"💰 +<b>{amount}</b> ⭐\n"
            f"🔥 Стрик: {streak}/{DAILY_STREAK_MAX}",
            bonus_menu(False)
        )
        await call.answer(f"+{amount} ⭐")
    else:
        await call.answer(msg, show_alert=True)

# =========================================================
# РЕФЕРАЛЫ
# =========================================================
@dp.callback_query(F.data == "tab_ref")
async def tab_ref(call: CallbackQuery):
    row = get_user(call.from_user.id, call.from_user.username, call.from_user.first_name)
    username = await get_bot_username()
    link = f"https://t.me/{username}?start=ref_{call.from_user.id}"
    text = (
        f"{SPACE}🔗 <b>Реферальная система</b>\n\n"
        f"Приглашай друзей и получай <b>{REF_BONUS_INVITER}</b> ⭐ за каждого,\n"
        f"а друг получит <b>{REF_BONUS_INVITEE}</b> ⭐ на старте.\n\n"
        f"👥 Приглашено: <b>{row['ref_count'] or 0}</b>\n\n"
        f"Твоя ссылка:\n<code>{link}</code>"
    )
    await safe_edit(call, text, ref_menu(username, call.from_user.id))
    await call.answer()

@dp.callback_query(F.data == "lb_refs")
async def lb_refs(call: CallbackQuery):
    rows = get_ref_leaderboard()
    text = f"{SPACE}🔗 <b>Топ по рефералам</b>\n\n"
    if not rows:
        text += "<i>Пока пусто.</i>"
    for i, r in enumerate(rows, 1):
        name = r["first_name"] or r["username"] or "Игрок"
        text += f"{i}. {name} — <b>{r['ref_count']}</b> приглашений\n"
    await safe_edit(call, text, leaders_menu())
    await call.answer()

# =========================================================
# ЛИДЕРБОРДЫ
# =========================================================
@dp.callback_query(F.data == "lb_balance")
async def lb_balance(call: CallbackQuery):
    rows = get_leaderboard()
    text = f"{SPACE}💰 <b>Топ по балансу</b>\n\n"
    if not rows:
        text += "<i>Пока пусто.</i>"
    for i, r in enumerate(rows, 1):
        name = r["first_name"] or r["username"] or "Игрок"
        text += f"{i}. {name} — <b>{r['balance']}</b> ⭐\n"
    await safe_edit(call, text, leaders_menu())
    await call.answer()

@dp.callback_query(F.data.startswith("lb_game_"))
async def lb_game(call: CallbackQuery):
    key = call.data.replace("lb_game_", "")
    data = GAMES.get(key)
    if not data:
        await call.answer("Ошибка")
        return
    rows = get_game_leaderboard(data["name"])
    text = f"{SPACE}🏆 <b>Топ в игре {data['name']}</b>\n\n"
    if not rows:
        text += "<i>Пока никто не играл.</i>"
    for i, r in enumerate(rows, 1):
        name = r["first_name"] or r["username"] or "Игрок"
        text += f"{i}. {name} — <b>{r['wins']}</b> побед\n"
    await safe_edit(call, text, leaders_menu())
    await call.answer()

# =========================================================
# ДРУЗЬЯ
# =========================================================
@dp.callback_query(F.data == "friend_add")
async def friend_add(call: CallbackQuery, state: FSMContext):
    await state.set_state(FriendState.waiting_username)
    await safe_edit(
        call,
        f"{SPACE}➕ <b>Добавить друга</b>\n\n"
        f"Отправь @username игрока, который уже запускал бота.\n"
        f"Или /cancel для отмены."
    )
    await call.answer()

@dp.message(FriendState.waiting_username, F.text)
async def friend_add_process(message: Message, state: FSMContext):
    text = message.text.strip()
    if text == "/cancel":
        await state.clear()
        await message.answer("Отменено.", reply_markup=friends_menu())
        return
    target = find_user_by_username(text)
    if not target:
        await message.answer(
            "❌ Не нашёл такого пользователя. Убедись, что он запускал бота и username указан верно.",
            reply_markup=friends_menu()
        )
        await state.clear()
        return
    if target["user_id"] == message.from_user.id:
        await message.answer("❌ Нельзя добавить себя.", reply_markup=friends_menu())
        await state.clear()
        return
    add_friend(message.from_user.id, target["user_id"])
    await message.answer(
        f"✅ Добавлен друг: {target['first_name'] or target['username']}",
        reply_markup=friends_menu()
    )
    await state.clear()

@dp.callback_query(F.data == "friend_remove")
async def friend_remove(call: CallbackQuery, state: FSMContext):
    friends = get_friends(call.from_user.id)
    if not friends:
        await call.answer("У тебя нет друзей в списке.", show_alert=True)
        return
    await state.set_state(FriendRemoveState.waiting_username)
    await safe_edit(
        call,
        f"{SPACE}🗑 <b>Удалить друга</b>\n\n"
        f"Отправь @username друга из списка.\n"
        f"Или /cancel для отмены."
    )
    await call.answer()

@dp.message(FriendRemoveState.waiting_username, F.text)
async def friend_remove_process(message: Message, state: FSMContext):
    text = message.text.strip()
    if text == "/cancel":
        await state.clear()
        await message.answer("Отменено.", reply_markup=friends_menu())
        return
    target = find_user_by_username(text)
    if not target:
        await message.answer("❌ Пользователь не найден.", reply_markup=friends_menu())
        await state.clear()
        return
    remove_friend(message.from_user.id, target["user_id"])
    await message.answer(
        f"🗑 Удалён из друзей: {target['first_name'] or target['username']}",
        reply_markup=friends_menu()
    )
    await state.clear()

# =========================================================
# ВЫБОР ИГРЫ / МНОЖИТЕЛЯ
# =========================================================
@dp.callback_query(F.data.startswith("game_"))
async def choose_game(call: CallbackQuery, state: FSMContext):
    await state.clear()
    key = call.data.replace("game_", "")
    data = GAMES.get(key)
    if not data:
        await call.answer("Неизвестная игра")
        return
    kind = data["kind"]
    note = ""
    if kind == "pvp2":
        note = "\n👥 PvP на 2 игроков. Создашь лобби — второй игрок присоединится."
    elif kind == "pvp3":
        note = "\n👥 PvP на 3 игроков. Создашь лобби — нужно ещё двое."
    await safe_edit(
        call,
        f"{SPACE}<b>{data['name']}</b>{note}\n\nВыбери множитель:\n"
        f"x2 — шанс 20%\nx3 — шанс 10%\nx4 — шанс 5%",
        mode_menu(key)
    )
    await call.answer()

@dp.callback_query(F.data.startswith("mode_"))
async def choose_mode(call: CallbackQuery, state: FSMContext):
    parts = call.data.split("_")
    if len(parts) != 3:
        await call.answer("Ошибка")
        return
    _, game_key, mode = parts
    data = GAMES.get(game_key)
    if not data:
        await call.answer("Ошибка")
        return
    await state.update_data(game_key=game_key, mode=mode)
    await state.set_state(BetState.waiting_bet)

    kind = data["kind"]
    if kind == "solo":
        hint = f"Соло-игра. Введи сумму ставки (целое число ⭐). Минимум {MIN_BET}."
    else:
        needed = 2 if kind == "pvp2" else 3
        hint = (
            f"PvP на {needed} игроков. Введи ставку — создам лобби.\n"
            f"Таймаут {LOBBY_TIMEOUT} сек. Ставка списывается при создании."
        )
    await safe_edit(call, f"{SPACE}<b>{data['name']}</b> | Режим <b>{mode}</b>\n\n{hint}")
    await call.answer()

# =========================================================
# ОБРАБОТКА СТАВКИ
# =========================================================
@dp.message(BetState.waiting_bet, F.text)
async def process_bet(message: Message, state: FSMContext):
    data = await state.get_data()
    game_key = data.get("game_key")
    mode = data.get("mode")
    if not game_key or not mode:
        await message.answer("Сессия истекла. Начни заново.", reply_markup=main_menu())
        await state.clear()
        return

    try:
        bet = int(message.text.strip())
    except ValueError:
        await message.answer("❌ Введи целое число.")
        return
    if bet < MIN_BET:
        await message.answer(f"❌ Минимальная ставка: {MIN_BET} ⭐")
        return

    user_row = get_user(message.from_user.id, message.from_user.username, message.from_user.first_name)
    if bet > user_row["balance"]:
        await message.answer(f"❌ Недостаточно средств. Баланс: {user_row['balance']} ⭐")
        return

    game = GAMES[game_key]
    await state.clear()

    if game["kind"] == "solo":
        if not try_spend(message.from_user.id, bet):
            await message.answer("❌ Недостаточно средств.")
            return
        win, payout, detail = game["func"](bet, mode)
        if win:
            update_balance(message.from_user.id, payout)
            record_game(message.from_user.id, game["name"], True, mode, bet, payout)
            text = (
                f"{SPACE}<b>{game['name']}</b> | {mode}\n\n{detail}\n\n"
                f"💰 Ставка: {bet} ⭐\n✅ Выигрыш: <b>{payout}</b> ⭐"
            )
        else:
            record_game(message.from_user.id, game["name"], False, mode, bet, 0)
            text = (
                f"{SPACE}<b>{game['name']}</b> | {mode}\n\n{detail}\n\n"
                f"💰 Ставка: {bet} ⭐ списана."
            )
        await message.answer(text, reply_markup=games_menu(), parse_mode="HTML")
        return

    # PVP
    if message.from_user.id in USER_IN_LOBBY:
        await message.answer("❌ Ты уже в лобби. Дождись завершения или отмени.")
        return
    if not try_spend(message.from_user.id, bet):
        await message.answer("❌ Недостаточно средств.")
        return

    needed = 2 if game["kind"] == "pvp2" else 3
    lobby_id = int(time.time() * 1000) % 10_000_000
    sent = await message.answer(
        f"{SPACE}<b>{game['name']}</b> | {mode} | ставка {bet} ⭐\n\n"
        f"👥 Лобби #{lobby_id}\n"
        f"Игроков: 1/{needed}\n"
        f"Создатель: {message.from_user.first_name}\n\n"
        f"<i>Ждём соперников… Таймаут {LOBBY_TIMEOUT} сек.</i>",
        reply_markup=lobby_join_kb(lobby_id), parse_mode="HTML"
    )
    lobby = Lobby(
        lobby_id=lobby_id, game_key=game_key, mode=mode, bet=bet,
        creator_id=message.from_user.id, needed=needed,
        chat_id=sent.chat.id, message_id=sent.message_id
    )
    LOBBIES[lobby_id] = lobby
    USER_IN_LOBBY[message.from_user.id] = lobby_id
    asyncio.create_task(lobby_timeout(lobby_id))

async def lobby_timeout(lobby_id):
    await asyncio.sleep(LOBBY_TIMEOUT)
    lobby = LOBBIES.get(lobby_id)
    if not lobby or lobby.finished:
        return
    lobby.finished = True
    for uid in lobby.players:
        update_balance(uid, lobby.bet)
        USER_IN_LOBBY.pop(uid, None)
    del LOBBIES[lobby_id]
    try:
        await bot.edit_message_text(
            chat_id=lobby.chat_id, message_id=lobby.message_id,
            text=f"{SPACE}⌛ Лобби #{lobby_id} истекло. Ставки возвращены.",
            parse_mode="HTML"
        )
    except Exception:
        pass

# =========================================================
# ЛОББИ
# =========================================================
@dp.callback_query(F.data.startswith("lobby_join_"))
async def lobby_join(call: CallbackQuery):
    lobby_id = int(call.data.replace("lobby_join_", ""))
    lobby = LOBBIES.get(lobby_id)
    if not lobby or lobby.finished:
        await call.answer("Лобби уже закрыто.", show_alert=True)
        return
    uid = call.from_user.id
    if uid in lobby.players:
        await call.answer("Ты уже в лобби.", show_alert=True)
        return
    if uid in USER_IN_LOBBY:
        await call.answer("Ты уже в другом лобби.", show_alert=True)
        return
    if not try_spend(uid, lobby.bet):
        await call.answer(f"Недостаточно средств. Нужно {lobby.bet} ⭐", show_alert=True)
        return

    lobby.players.append(uid)
    USER_IN_LOBBY[uid] = lobby_id
    game = GAMES[lobby.game_key]

    if len(lobby.players) < lobby.needed:
        try:
            await call.message.edit_text(
                f"{SPACE}<b>{game['name']}</b> | {lobby.mode} | ставка {lobby.bet} ⭐\n\n"
                f"👥 Лобби #{lobby_id}\n"
                f"Игроков: {len(lobby.players)}/{lobby.needed}\n\n"
                f"<i>Ждём ещё {lobby.needed - len(lobby.players)}…</i>",
                reply_markup=lobby_join_kb(lobby_id), parse_mode="HTML"
            )
        except Exception:
            pass
        await call.answer("Ты в лобби! Ждём остальных.")
        return

    lobby.finished = True
    LOBBIES.pop(lobby_id, None)
    if game.get("rps"):
        await start_rps(lobby, call.message)
    else:
        await run_pvp(lobby, game, call.message)

@dp.callback_query(F.data.startswith("lobby_cancel_"))
async def lobby_cancel(call: CallbackQuery):
    lobby_id = int(call.data.replace("lobby_cancel_", ""))
    lobby = LOBBIES.get(lobby_id)
    if not lobby or lobby.finished:
        await call.answer("Лобби уже закрыто.", show_alert=True)
        return
    if call.from_user.id not in lobby.players:
        await call.answer("Только участник может отменить.", show_alert=True)
        return
    lobby.finished = True
    for uid in lobby.players:
        update_balance(uid, lobby.bet)
        USER_IN_LOBBY.pop(uid, None)
    LOBBIES.pop(lobby_id, None)
    try:
        await call.message.edit_text(
            f"{SPACE}❌ Лобби #{lobby_id} отменено. Ставки возвращены.",
            parse_mode="HTML"
        )
    except Exception:
        pass
    await call.answer("Отменено")

# =========================================================
# PVP — ОБЫЧНЫЕ
# =========================================================
async def run_pvp(lobby: Lobby, game: dict, message: Message):
    results = [(uid, random.randint(1, 100)) for uid in lobby.players]
    results.sort(key=lambda x: x[1], reverse=True)
    best = results[0][1]
    winners = [uid for uid, s in results if s == best]

    lines = []
    for uid, score in results:
        conn = db()
        u = conn.execute("SELECT first_name, username FROM users WHERE user_id = ?", (uid,)).fetchone()
        conn.close()
        name = (u["first_name"] or u["username"] or str(uid)) if u else str(uid)
        mark = "🏆" if uid in winners else "•"
        lines.append(f"{mark} {name}: {score}")

    text = (
        f"{SPACE}<b>{game['name']}</b> | {lobby.mode} | ставка {lobby.bet} ⭐\n\n"
        + "\n".join(lines) + "\n\n"
    )

    mult = int(lobby.mode[1])
    if len(winners) == 1:
        wid = winners[0]
        if random.random() < CHANCES[lobby.mode]:
            payout = lobby.bet * mult
            update_balance(wid, payout)
            record_game(wid, game["name"], True, lobby.mode, lobby.bet, payout)
            for uid in lobby.players:
                if uid != wid:
                    record_game(uid, game["name"], False, lobby.mode, lobby.bet, 0)
            text += f"🎉 Победитель получает <b>{payout}</b> ⭐"
        else:
            for uid in lobby.players:
                record_game(uid, game["name"], False, lobby.mode, lobby.bet, 0)
            text += "💀 Победитель не прошёл проверку шанса. Пул сгорает."
    else:
        total = lobby.bet * mult
        share = total // len(winners)
        for wid in winners:
            update_balance(wid, share)
            record_game(wid, game["name"], True, lobby.mode, lobby.bet, share)
        for uid in lobby.players:
            if uid not in winners:
                record_game(uid, game["name"], False, lobby.mode, lobby.bet, 0)
        text += f"🤝 Ничья. Каждый победитель получает <b>{share}</b> ⭐"

    for uid in lobby.players:
        USER_IN_LOBBY.pop(uid, None)

    await message.edit_text(text, reply_markup=games_menu(), parse_mode="HTML")

# =========================================================
# PVP — RPS
# =========================================================
BEATS = {"rock": "scissors", "scissors": "paper", "paper": "rock"}
RPS_EMOJI = {"rock": "🪨", "scissors": "✂️", "paper": "📄"}

async def start_rps(lobby: Lobby, message: Message):
    try:
        await message.edit_text(
            f"{SPACE}<b>⚔️ Дуэль</b> | {lobby.mode} | ставка {lobby.bet} ⭐\n\n"
            f"Оба игрока выбирают: 🪨 / ✂️ / 📄\n"
            f"Выбор скрыт до готовности обоих.\n\n"
            f"<i>Каждый получил личное сообщение с кнопками.</i>",
            parse_mode="HTML"
        )
    except Exception:
        pass
    for uid in lobby.players:
        try:
            await bot.send_message(
                uid,
                f"{SPACE}⚔️ Твой выбор в дуэли (лобби #{lobby.id}):",
                reply_markup=rps_kb(lobby.id),
                parse_mode="HTML"
            )
        except Exception:
            pass
    asyncio.create_task(rps_timeout(lobby.id))

async def rps_timeout(lobby_id):
    await asyncio.sleep(RPS_TIMEOUT)
    lobby = LOBBIES.get(lobby_id)
    if not lobby or lobby.finished:
        return
    lobby.finished = True
    for uid in lobby.players:
        update_balance(uid, lobby.bet)
        USER_IN_LOBBY.pop(uid, None)
    LOBBIES.pop(lobby_id, None)
    try:
        await bot.send_message(
            lobby.chat_id,
            f"{SPACE}⌛ Дуэль #{lobby_id} не состоялась (таймаут). Ставки возвращены.",
            parse_mode="HTML"
        )
    except Exception:
        pass

@dp.callback_query(F.data.startswith("rps_"))
async def rps_choice(call: CallbackQuery):
    parts = call.data.split("_")
    if len(parts) != 3:
        await call.answer("Ошибка")
        return
    _, choice, lobby_id_s = parts
    lobby_id = int(lobby_id_s)
    lobby = LOBBIES.get(lobby_id)
    if not lobby or lobby.finished:
        await call.answer("Дуэль уже завершена.", show_alert=True)
        return
    uid = call.from_user.id
    if uid not in lobby.players:
        await call.answer("Ты не участник этой дуэли.", show_alert=True)
        return
    if uid in lobby.rps_choices:
        await call.answer("Ты уже сделал выбор.", show_alert=True)
        return
    lobby.rps_choices[uid] = choice
    await call.answer(f"Выбрано: {RPS_EMOJI[choice]}")

    if len(lobby.rps_choices) < lobby.needed:
        return

    lobby.finished = True
    LOBBIES.pop(lobby_id, None)

    p1, p2 = lobby.players[0], lobby.players[1]
    c1, c2 = lobby.rps_choices[p1], lobby.rps_choices[p2]

    conn = db()
    u1 = conn.execute("SELECT first_name, username FROM users WHERE user_id = ?", (p1,)).fetchone()
    u2 = conn.execute("SELECT first_name, username FROM users WHERE user_id = ?", (p2,)).fetchone()
    conn.close()
    n1 = (u1["first_name"] or u1["username"] or str(p1)) if u1 else str(p1)
    n2 = (u2["first_name"] or u2["username"] or str(p2)) if u2 else str(p2)

    text = (
        f"{SPACE}<b>⚔️ Дуэль</b> | {lobby.mode} | ставка {lobby.bet} ⭐\n\n"
        f"{n1}: {RPS_EMOJI[c1]}\n{n2}: {RPS_EMOJI[c2]}\n\n"
    )

    mult = int(lobby.mode[1])
    if c1 == c2:
        update_balance(p1, lobby.bet)
        update_balance(p2, lobby.bet)
        record_game(p1, "⚔️ Дуэль (2)", False, lobby.mode, lobby.bet, lobby.bet)
        record_game(p2, "⚔️ Дуэль (2)", False, lobby.mode, lobby.bet, lobby.bet)
        text += "🤝 Ничья. Ставки возвращены."
    else:
        winner = p1 if BEATS[c1] == c2 else p2
        loser = p2 if winner == p1 else p1
        if random.random() < CHANCES[lobby.mode]:
            payout = lobby.bet * mult
            update_balance(winner, payout)
            record_game(winner, "⚔️ Дуэль (2)", True, lobby.mode, lobby.bet, payout)
            record_game(loser, "⚔️ Дуэль (2)", False, lobby.mode, lobby.bet, 0)
            text += f"🏆 Победил {n1 if winner == p1 else n2} и получает <b>{payout}</b> ⭐"
        else:
            record_game(winner, "⚔️ Дуэль (2)", False, lobby.mode, lobby.bet, 0)
            record_game(loser, "⚔️ Дуэль (2)", False, lobby.mode, lobby.bet, 0)
            text += "💀 Победа была, но шанс не прошёл. Пул сгорает."

    for uid in (p1, p2):
        USER_IN_LOBBY.pop(uid, None)

    try:
        await bot.send_message(p1, text, reply_markup=games_menu(), parse_mode="HTML")
    except Exception:
        pass
    try:
        await bot.send_message(p2, text, reply_markup=games_menu(), parse_mode="HTML")
    except Exception:
        pass

# =========================================================
# ЗАПУСК
# =========================================================
async def main():
    init_db()
    _migrate_columns()
    print("Бот запущен…")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
