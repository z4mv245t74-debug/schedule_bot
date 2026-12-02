import os
import asyncio
import sqlite3

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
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

# ================= БАЗА =================
def db_init():
    with sqlite3.connect(DB) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS classes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE
        );
        CREATE TABLE IF NOT EXISTS subjects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE
        );
        CREATE TABLE IF NOT EXISTS lessons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            day INTEGER NOT NULL,
            number INTEGER NOT NULL,
            class_id INTEGER NOT NULL,
            subject_id INTEGER NOT NULL,
            room TEXT,
            topic TEXT,
            UNIQUE(user_id, day, number)
        );
        """)

def q(sql, params=(), fetch=None):
    with sqlite3.connect(DB) as c:
        cur = c.execute(sql, params)
        if fetch: return cur.fetchall() if fetch == "all" else cur.fetchone()

def classes_all():
    return q("SELECT id, name FROM classes ORDER BY name", fetch="all")

def subjects_all():
    return q("SELECT id, name FROM subjects ORDER BY name", fetch="all")

def class_by_id(cid):
    r = q("SELECT name FROM classes WHERE id=?", (cid,), "one")
    return r[0] if r else "?"

def subject_by_id(sid):
    r = q("SELECT name FROM subjects WHERE id=?", (sid,), "one")
    return r[0] if r else "?"

def lessons_week(uid):
    return q("""SELECT id, day, number, class_id, subject_id, room, topic
                FROM lessons WHERE user_id=? ORDER BY day, number""",
             (uid,), "all")

def lesson_by_id(lid):
    return q("SELECT * FROM lessons WHERE id=?", (lid,), "one")

# ================= ФОРМАТИРОВАНИЕ =================
def fmt_week(uid):
    rows = lessons_week(uid)
    if not rows:
        return "📅 *Расписание пустое*\n\nНажми «➕ Добавить урок», чтобы начать."
    by_day = {}
    for lid, day, num, cid, sid, room, topic in rows:
        by_day.setdefault(day, []).append((num, cid, sid, room, topic))
    txt = "📅 *Расписание на неделю*\n\n"
    for d in range(7):
        if d not in by_day: continue
        txt += f"*{DAYS[d]}*\n"
        for num, cid, sid, room, topic in sorted(by_day[d]):
            line = f"{num}. {subject_by_id(sid)} · {class_by_id(cid)}"
            if room: line += f" · каб.{room}"
            if topic: line += f"\n   📌 {topic}"
            txt += line + "\n"
        txt += "\n"
    return txt

# ================= КЛАВИАТУРЫ =================
def main_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Добавить урок", callback_data="lesson:add")],
        [InlineKeyboardButton(text="✏️ Изменить", callback_data="lesson:edit"),
         InlineKeyboardButton(text="🗑 Удалить", callback_data="lesson:del")],
        [InlineKeyboardButton(text="🏫 Классы", callback_data="classes"),
         InlineKeyboardButton(text="📚 Предметы", callback_data="subjects")],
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

def classes_kb(prefix):
    rows = classes_all()
    if not rows:
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⚠️ Сначала добавь класс", callback_data="classes")]
        ])
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=name, callback_data=f"{prefix}:{cid}")]
        for cid, name in rows
    ])

def subjects_kb(prefix):
    rows = subjects_all()
    if not rows:
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⚠️ Сначала добавь предмет", callback_data="subjects")]
        ])
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=name, callback_data=f"{prefix}:{sid}")]
        for sid, name in rows
    ])

# ================= СОСТОЯНИЯ =================
class AddLesson(StatesGroup):
    day = State(); number = State(); class_id = State()
    subject_id = State(); room = State(); topic = State()

class EditLesson(StatesGroup):
    field = State(); value = State()

class NewClass(StatesGroup):
    name = State()

class NewSubject(StatesGroup):
    name = State()

# ================= СТАРТ =================
@dp.message(Command("start"))
async def start(m: Message):
    await m.answer("👋 Привет! Это твоё расписание.\nМеняй его кнопками.",
                   reply_markup=ReplyKeyboardMarkup(keyboard=[
                       [KeyboardButton(text="📅 Неделя")]
                   ], resize_keyboard=True))
    await m.answer(fmt_week(m.from_user.id), parse_mode="Markdown", reply_markup=main_kb())

@dp.message(F.text == "📅 Неделя")
async def week_msg(m: Message):
    await m.answer(fmt_week(m.from_user.id), parse_mode="Markdown", reply_markup=main_kb())

@dp.callback_query(F.data == "refresh")
async def refresh(cb: CallbackQuery):
    try:
        await cb.message.edit_text(fmt_week(cb.from_user.id), parse_mode="Markdown", reply_markup=main_kb())
    except Exception:
        await cb.message.answer(fmt_week(cb.from_user.id), parse_mode="Markdown", reply_markup=main_kb())
    await cb.answer()

# ================= КЛАССЫ =================
@dp.callback_query(F.data == "classes")
async def classes_menu(cb: CallbackQuery):
    rows = classes_all()
    txt = "🏫 *Классы:*\n" + ("\n".join(f"• {n}" for _, n in rows) if rows else "_пока нет_")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Добавить класс", callback_data="class:add")],
        [InlineKeyboardButton(text="⬅️ В расписание", callback_data="refresh")],
    ])
    await cb.message.edit_text(txt, parse_mode="Markdown", reply_markup=kb)
    await cb.answer()

@dp.callback_query(F.data == "class:add")
async def class_add(cb: CallbackQuery, state: FSMContext):
    await state.set_state(NewClass.name)
    await cb.message.edit_text("Введи название класса (например, 10А):")
    await cb.answer()

@dp.message(NewClass.name)
async def class_save(m: Message, state: FSMContext):
    name = m.text.strip()
    try:
        q("INSERT INTO classes (name) VALUES (?)", (name,))
        await m.answer(f"✅ Класс «{name}» добавлен.")
    except sqlite3.IntegrityError:
        await m.answer(f"Класс «{name}» уже есть.")
    await state.clear()
    await m.answer(fmt_week(m.from_user.id), parse_mode="Markdown", reply_markup=main_kb())

# ================= ПРЕДМЕТЫ =================
@dp.callback_query(F.data == "subjects")
async def subjects_menu(cb: CallbackQuery):
    rows = subjects_all()
    txt = "📚 *Предметы:*\n" + ("\n".join(f"• {n}" for _, n in rows) if rows else "_пока нет_")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Добавить предмет", callback_data="subject:add")],
        [InlineKeyboardButton(text="⬅️ В расписание", callback_data="refresh")],
    ])
    await cb.message.edit_text(txt, parse_mode="Markdown", reply_markup=kb)
    await cb.answer()

@dp.callback_query(F.data == "subject:add")
async def subject_add(cb: CallbackQuery, state: FSMContext):
    await state.set_state(NewSubject.name)
    await cb.message.edit_text("Введи название предмета (например, Математика):")
    await cb.answer()

@dp.message(NewSubject.name)
async def subject_save(m: Message, state: FSMContext):
    name = m.text.strip()
    try:
        q("INSERT INTO subjects (name) VALUES (?)", (name,))
        await m.answer(f"✅ Предмет «{name}» добавлен.")
    except sqlite3.IntegrityError:
        await m.answer(f"Предмет «{name}» уже есть.")
    await state.clear()
    await m.answer(fmt_week(m.from_user.id), parse_mode="Markdown", reply_markup=main_kb())

# ================= ДОБАВЛЕНИЕ УРОКА =================
@dp.callback_query(F.data == "lesson:add")
async def add_0(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await state.set_state(AddLesson.day)
    await cb.message.edit_text("День:", reply_markup=days_kb("addday"))
    await cb.answer()

@dp.callback_query(AddLesson.day, F.data.startswith("addday:"))
async def add_1(cb: CallbackQuery, state: FSMContext):
    day = int(cb.data.split(":")[1])
    await state.update_data(day=day)
    await state.set_state(AddLesson.number)
    await cb.message.edit_text(f"*{DAYS[day]}*. Номер урока:", reply_markup=numbers_kb("addnum"), parse_mode="Markdown")
    await cb.answer()

@dp.callback_query(AddLesson.number, F.data.startswith("addnum:"))
async def add_2(cb: CallbackQuery, state: FSMContext):
    num = int(cb.data.split(":")[1])
    await state.update_data(number=num)
    await state.set_state(AddLesson.class_id)
    await cb.message.edit_text("Класс:", reply_markup=classes_kb("addcls"))
    await cb.answer()

@dp.callback_query(AddLesson.class_id, F.data.startswith("addcls:"))
async def add_3(cb: CallbackQuery, state: FSMContext):
    cid = int(cb.data.split(":")[1])
    await state.update_data(class_id=cid)
    await state.set_state(AddLesson.subject_id)
    await cb.message.edit_text("Предмет:", reply_markup=subjects_kb("addsbj"))
    await cb.answer()

@dp.callback_query(AddLesson.subject_id, F.data.startswith("addsbj:"))
async def add_4(cb: CallbackQuery, state: FSMContext):
    sid = int(cb.data.split(":")[1])
    await state.update_data(subject_id=sid)
    await state.set_state(AddLesson.room)
    await cb.message.edit_text("Кабинет (или `-`, чтобы пропустить):", parse_mode="Markdown")
    await cb.answer()

@dp.message(AddLesson.room)
async def add_5(m: Message, state: FSMContext):
    await state.update_data(room="" if m.text == "-" else m.text.strip())
    await state.set_state(AddLesson.topic)
    await m.answer("Тема урока (или `-`, чтобы пропустить):", parse_mode="Markdown")

@dp.message(AddLesson.topic)
async def add_6(m: Message, state: FSMContext):
    topic = "" if m.text == "-" else m.text.strip()
    d = await state.get_data()
    try:
        q("""INSERT INTO lessons (user_id, day, number, class_id, subject_id, room, topic)
             VALUES (?,?,?,?,?,?,?)""",
          (m.from_user.id, d["day"], d["number"], d["class_id"], d["subject_id"], d["room"], topic))
        await m.answer("✅ Урок добавлен.")
    except sqlite3.IntegrityError:
        await m.answer("⚠️ В этот день на этом номере уже есть урок.")
    await state.clear()
    await m.answer(fmt_week(m.from_user.id), parse_mode="Markdown", reply_markup=main_kb())

# ================= ИЗМЕНЕНИЕ =================
@dp.callback_query(F.data == "lesson:edit")
async def edit_0(cb: CallbackQuery):
    rows = lessons_week(cb.from_user.id)
    if not rows:
        await cb.answer("Сначала добавь уроки", show_alert=True); return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=f"{DAYS[day]} {num}. {subject_by_id(sid)} · {class_by_id(cid)}",
            callback_data=f"editpick:{lid}"
        )] for lid, day, num, cid, sid, room, topic in rows
    ])
    await cb.message.edit_text("Какой урок изменить?", reply_markup=kb)
    await cb.answer()

@dp.callback_query(F.data.startswith("editpick:"))
async def edit_1(cb: CallbackQuery, state: FSMContext):
    lid = int(cb.data.split(":")[1])
    l = lesson_by_id(lid)
    await state.update_data(lid=lid)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"Класс: {class_by_id(l[4])}", callback_data="editfield:class")],
        [InlineKeyboardButton(text=f"Предмет: {subject_by_id(l[5])}", callback_data="editfield:subject")],
        [InlineKeyboardButton(text=f"Кабинет: {l[6] or '—'}", callback_data="editfield:room")],
        [InlineKeyboardButton(text=f"Тема: {l[7] or '—'}", callback_data="editfield:topic")],
        [InlineKeyboardButton(text="⬅️ Отмена", callback_data="refresh")],
    ])
    await cb.message.edit_text("Что изменить?", reply_markup=kb)
    await cb.answer()

@dp.callback_query(F.data.startswith("editfield:"))
async def edit_2(cb: CallbackQuery, state: FSMContext):
    field = cb.data.split(":")[1]
    await state.update_data(field=field)
    if field == "class":
        await cb.message.edit_text("Новый класс:", reply_markup=classes_kb("setcls"))
    elif field == "subject":
        await cb.message.edit_text("Новый предмет:", reply_markup=subjects_kb("setsbj"))
    else:
        await state.set_state(EditLesson.value)
        await cb.message.edit_text(f"Новое значение для *{field}* (или `-` чтобы очистить):", parse_mode="Markdown")
    await cb.answer()

@dp.callback_query(F.data.startswith("setcls:"))
async def edit_class(cb: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    cid = int(cb.data.split(":")[1])
    q("UPDATE lessons SET class_id=? WHERE id=?", (cid, d["lid"]))
    await state.clear()
    await cb.message.edit_text(fmt_week(cb.from_user.id), parse_mode="Markdown", reply_markup=main_kb())
    await cb.answer()

@dp.callback_query(F.data.startswith("setsbj:"))
async def edit_subject(cb: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    sid = int(cb.data.split(":")[1])
    q("UPDATE lessons SET subject_id=? WHERE id=?", (sid, d["lid"]))
    await state.clear()
    await cb.message.edit_text(fmt_week(cb.from_user.id), parse_mode="Markdown", reply_markup=main_kb())
    await cb.answer()

@dp.message(EditLesson.value)
async def edit_value(m: Message, state: FSMContext):
    d = await state.get_data()
    val = "" if m.text == "-" else m.text.strip()
    q(f"UPDATE lessons SET {d['field']}=? WHERE id=?", (val, d["lid"]))
    await state.clear()
    await m.answer("✅ Обновлено.")
    await m.answer(fmt_week(m.from_user.id), parse_mode="Markdown", reply_markup=main_kb())

# ================= УДАЛЕНИЕ =================
@dp.callback_query(F.data == "lesson:del")
async def del_0(cb: CallbackQuery):
    rows = lessons_week(cb.from_user.id)
    if not rows:
        await cb.answer("Нечего удалять", show_alert=True); return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=f"{DAYS[day]} {num}. {subject_by_id(sid)} · {class_by_id(cid)}",
            callback_data=f"delpick:{lid}"
        )] for lid, day, num, cid, sid, room, topic in rows
    ])
    await cb.message.edit_text("Какой урок удалить?", reply_markup=kb)
    await cb.answer()

@dp.callback_query(F.data.startswith("delpick:"))
async def del_1(cb: CallbackQuery):
    lid = int(cb.data.split(":")[1])
    q("DELETE FROM lessons WHERE id=?", (lid,))
    await cb.message.edit_text(fmt_week(cb.from_user.id), parse_mode="Markdown", reply_markup=main_kb())
    await cb.answer("Удалено")

# ================= ЗАПУСК =================
async def main():
    db_init()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
