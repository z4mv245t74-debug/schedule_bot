import os
import asyncio
import sqlite3

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (
    Message, CallbackQuery,
    InlineKeyboardMarkup, InlineKeyboardButton,
    ReplyKeyboardMarkup, KeyboardButton
)

# Токен берется из настроек Railway (переменная BOT_TOKEN)
TOKEN = os.getenv("BOT_TOKEN")

DB = "schedule.db"
DAYS = ["Пн","Вт","Ср","Чт","Пт","Сб","Вс"]

bot = Bot(token=TOKEN)
dp = Dispatcher()
temp_data = {}

def db_init():
    with sqlite3.connect(DB) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS lessons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            day INTEGER NOT NULL,
            number INTEGER NOT NULL,
            class_name TEXT NOT NULL,
            UNIQUE(user_id, day, number)
        );
        """)

def q(sql, params=(), fetch=None):
    with sqlite3.connect(DB) as c:
        cur = c.execute(sql, params)
        if fetch: return cur.fetchall() if fetch == "all" else cur.fetchone()

def lessons_week(uid):
    return q("SELECT id, day, number, class_name FROM lessons WHERE user_id=? ORDER BY day, number", (uid,), "all")

def fmt_week(uid):
    rows = lessons_week(uid)
    if not rows:
        return "📅 *Расписание пустое*\n\nНажми «➕ Добавить урок», чтобы начать."
    
    by_day = {}
    for lid, day, num, cls in rows:
        by_day.setdefault(day, []).append((num, cls))
    
    txt = "📅 *Расписание на неделю (Английский)*\n\n"
    for d in range(7):
        if d not in by_day: continue
        txt += f"*{DAYS[d]}*\n"
        for num, cls in sorted(by_day[d]):
            txt += f"{num}. {cls}\n"
        txt += "\n"
    return txt

def main_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Добавить класс", callback_data="lesson:add")],
        [InlineKeyboardButton(text="🗑 Удалить", callback_data="lesson:del")],
        [InlineKeyboardButton(text="🔄 Обновить", callback_data="refresh")],
    ])

def days_kb(prefix):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=DAYS[i], callback_data=f"{prefix}:{i}")]
        for i in range(7)
    ])

def numbers_kb(prefix):
    row1 = [InlineKeyboardButton(text=str(n), callback_data=f"{prefix}:{n}") for n in range(1,5)]
    row2 = [InlineKeyboardButton(text=str(n), callback_data=f"{prefix}:{n}") for n in range(5,9)]
    return InlineKeyboardMarkup(inline_keyboard=[row1, row2])

@dp.message(Command("start"))
async def start(m: Message):
    await m.answer("👋 Привет! Это твоё расписание уроков Английского.",
                   reply_markup=ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="📅 Неделя")]], resize_keyboard=True))
    await m.answer(fmt_week(m.from_user.id), parse_mode="Markdown", reply_markup=main_kb())

@dp.message(F.text == "📅 Неделя")
async def week_msg(m: Message):
    await m.answer(fmt_week(m.from_user.id), parse_mode="Markdown", reply_markup=main_kb())

@dp.callback_query(F.data == "refresh")
async def refresh(cb: CallbackQuery):
    await cb.message.edit_text(fmt_week(cb.from_user.id), parse_mode="Markdown", reply_markup=main_kb())
    await cb.answer()

@dp.callback_query(F.data == "lesson:add")
async def add_0(cb: CallbackQuery):
    await cb.message.edit_text("Выбери день:", reply_markup=days_kb("addday"))
    await cb.answer()

@dp.callback_query(F.data.startswith("addday:"))
async def add_1(cb: CallbackQuery):
    day = int(cb.data.split(":")[1])
    await cb.message.edit_text(f"*{DAYS[day]}*. Выбери номер урока:", 
                               reply_markup=numbers_kb(f"addnum_{day}"), parse_mode="Markdown")
    await cb.answer()

@dp.callback_query(F.data.startswith("addnum_"))
async def add_2(cb: CallbackQuery):
    parts = cb.data.split("_")[1].split(":")
    day = int(parts[0])
    num = int(parts[1])
    
    await cb.message.edit_text(f"*{DAYS[day]}, {num}-й урок.*\n\nНапиши название класса (например: `10А`):", parse_mode="Markdown")
    temp_data[cb.from_user.id] = {"day": day, "num": num}
    await cb.answer()

@dp.message(F.text & ~F.text.startswith("/") & ~F.text.in_({"📅 Неделя"}))
async def handle_class_input(m: Message):
    if m.from_user.id not in temp_data:
        return 
    
    data = temp_data.pop(m.from_user.id)
    day, num = data["day"], data["num"]
    cls = m.text.strip()
    
    try:
        q("INSERT INTO lessons (user_id, day, number, class_name) VALUES (?,?,?,?)",
          (m.from_user.id, day, num, cls))
        await m.answer(f"✅ Добавлено: {DAYS[day]}, {num} урок — {cls}")
    except sqlite3.IntegrityError:
        await m.answer("⚠️ На этот день и номер уже есть урок.")
    
    await m.answer(fmt_week(m.from_user.id), parse_mode="Markdown", reply_markup=main_kb())

@dp.callback_query(F.data == "lesson:del")
async def del_0(cb: CallbackQuery):
    rows = lessons_week(cb.from_user.id)
    if not rows:
        await cb.answer("Нечего удалять", show_alert=True); return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"{DAYS[day]} {num}. {cls}", callback_data=f"delpick:{lid}")] for lid, day, num, cls in rows
    ])
    await cb.message.edit_text("Какой урок удалить?", reply_markup=kb)
    await cb.answer()

@dp.callback_query(F.data.startswith("delpick:"))
async def del_1(cb: CallbackQuery):
    lid = int(cb.data.split(":")[1])
    q("DELETE FROM lessons WHERE id=?", (lid,))
    await cb.message.edit_text(fmt_week(cb.from_user.id), parse_mode="Markdown", reply_markup=main_kb())
    await cb.answer("Удалено")

async def main():
    db_init()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
