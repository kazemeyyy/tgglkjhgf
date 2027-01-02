import re
from decimal import ROUND_CEILING, Decimal
from html import escape

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message, User

from . import keyboards as kb
from .config import MAX_STARS, MIN_STARS, Config
from .cryptopay import CryptoPay, CryptoPayError
from .db import Database, what
from .panel import cost_per_star
from .payments import sync_orders

router = Router()
router.message.filter(F.chat.type == "private")

USERNAME_RE = re.compile(r"^@?([A-Za-z][A-Za-z0-9_]{3,31})$")
STATUS = {
    "created": "создан",
    "invoicing": "создаётся счёт",
    "pending": "ждёт оплаты",
    "paid": "оплачен",
    "processing": "выдаётся",
    "delivered": "выдан",
    "failed": "проблема, напишите в поддержку",
    "cancelled": "отменён",
}
WELCOME = "<b>SunrySe • Покупка звёзд</b> ⭐\n\nВыберите действие:"
CHOOSE = f"Сколько звёзд купить?\nНажмите кнопку или напишите число от {MIN_STARS} до {MAX_STARS}."


class Buy(StatesGroup):
    amount = State()
    recipient = State()


def total(price: Decimal, stars: int) -> Decimal:
    return (price * stars).quantize(Decimal("1"), rounding=ROUND_CEILING)


async def show(call: CallbackQuery, text: str, markup) -> None:
    await call.answer()
    await call.message.edit_text(text, reply_markup=markup)


@router.message(CommandStart())
async def start(message: Message, state: FSMContext, db: Database):
    await state.clear()
    await db.upsert_user(message.from_user.id, message.from_user.username)
    await message.answer(WELCOME, reply_markup=kb.main_menu())


@router.callback_query(F.data == "menu")
async def menu(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await show(call, WELCOME, kb.main_menu())


@router.callback_query(F.data == "buy")
async def buy(call: CallbackQuery, state: FSMContext):
    await state.set_state(Buy.amount)
    await show(call, CHOOSE, kb.amounts())


async def ask_recipient(user: User, state: FSMContext, db: Database, stars: int):
    cost = total(await db.price(), stars)
    await state.update_data(stars=stars, item=None)
    await state.set_state(Buy.recipient)
    text = (f"Звёзд: <b>{stars}</b>\nСтоимость: <b>{cost} ₽</b>\n\n"
            "Кому отправить? Напишите @username получателя.")
    return text, kb.recipient(bool(user.username))


async def regular_gifts(bot: Bot):
    """Обычные (нелимитированные) подарки, доступные сейчас."""
    result = await bot.get_available_gifts()
    return sorted((g for g in result.gifts if g.total_count is None), key=lambda g: g.star_count)


@router.callback_query(F.data == "gifts")
async def gifts(call: CallbackQuery, state: FSMContext, db: Database, bot: Bot):
    await state.clear()
    price = await db.price()
    items = [(f"{g.sticker.emoji or '🎁'} {total(price, g.star_count)} ₽", g.id)
             for g in await regular_gifts(bot)]
    text = "🎁 Выберите подарок:" if items else "Сейчас подарков нет."
    await show(call, text, kb.gifts(items))


@router.callback_query(F.data.startswith("gift:"))
async def gift(call: CallbackQuery, state: FSMContext, db: Database, bot: Bot):
    gift_id = call.data.split(":", 1)[1]
    found = next((g for g in await regular_gifts(bot) if g.id == gift_id), None)
    if not found:
        await call.answer("Этого подарка уже нет", show_alert=True)
        return
    emoji = found.sticker.emoji or "🎁"
    _, markup = await ask_recipient(call.from_user, state, db, found.star_count)
    await state.update_data(item=emoji)
    cost = total(await db.price(), found.star_count)
    await show(call, f"Подарок: {emoji}\nСтоимость: <b>{cost} ₽</b>\n\n"
                     "Кому отправить? Напишите @username получателя.", markup)


@router.callback_query(F.data.startswith("amount:"))
async def amount_button(call: CallbackQuery, state: FSMContext, db: Database):
    stars = int(call.data.split(":")[1])
    await show(call, *await ask_recipient(call.from_user, state, db, stars))


@router.message(Buy.amount)
async def amount_text(message: Message, state: FSMContext, db: Database):
    raw = (message.text or "").strip()
    if not (raw.isascii() and raw.isdigit() and MIN_STARS <= int(raw) <= MAX_STARS):
        await message.answer(f"Нужно целое число от {MIN_STARS} до {MAX_STARS}.")
        return
    text, markup = await ask_recipient(message.from_user, state, db, int(raw))
    await message.answer(text, reply_markup=markup)


async def summary(state: FSMContext, db: Database, user: User, username: str):
    data = await state.get_data()
    stars, item = data.get("stars"), data.get("item")
    await state.clear()
    if not stars:
        return "Начните заказ заново.", kb.back()
    await db.upsert_user(user.id, user.username)
    cost = total(await db.price(), stars)
    unit = await cost_per_star(db)
    spent = None if unit is None else f"{unit * stars:.2f}"
    order_id = await db.create_order(user.id, username, stars, str(cost), spent, item)
    text = (f"🧮 <b>Заказ №{order_id}</b>\nПолучатель: @{escape(username)}\n"
            f"{'Подарок: ' + item if item else 'Звёзд: ' + str(stars)}\nК оплате: <b>{cost} ₽</b> (в USDT по курсу Crypto Pay)")
    return text, kb.pay(order_id)


@router.callback_query(Buy.recipient, F.data == "self")
async def recipient_self(call: CallbackQuery, state: FSMContext, db: Database):
    if not call.from_user.username:
        await call.answer("У вас не задан username", show_alert=True)
        return
    await show(call, *await summary(state, db, call.from_user, call.from_user.username))


@router.message(Buy.recipient)
async def recipient_text(message: Message, state: FSMContext, db: Database):
    match = USERNAME_RE.match((message.text or "").strip())
    if not match:
        await message.answer("Это не похоже на username. Пример: @durov")
        return
    text, markup = await summary(state, db, message.from_user, match.group(1))
    await message.answer(text, reply_markup=markup)


@router.callback_query(F.data.startswith("pay:"))
async def pay(call: CallbackQuery, db: Database, crypto: CryptoPay):
    order_id = int(call.data.split(":")[1])
    order = await db.order(order_id, call.from_user.id)
    if not order or not await db.move(order_id, "created", "invoicing"):
        await call.answer("Счёт уже создан или заказ недоступен", show_alert=True)
        return
    try:
        inv = await crypto.create_invoice(order_id, order["amount_rub"], order["stars"])
        await db.set_invoice(order_id, inv["invoice_id"])
    except Exception:
        await db.move(order_id, "invoicing", "created")
        raise
    await show(call, f"Счёт по заказу №{order_id} действует 30 минут.",
               kb.invoice(order_id, inv["bot_invoice_url"]))


@router.callback_query(F.data.startswith("check:"))
async def check(call: CallbackQuery, db: Database, crypto: CryptoPay, config: Config):
    order_id = int(call.data.split(":")[1])
    order = await db.order(order_id, call.from_user.id)
    if not order:
        await call.answer("Заказ не найден", show_alert=True)
        return
    if order["status"] == "pending":
        try:
            await sync_orders([order], call.bot, db, crypto, config)
        except CryptoPayError:
            await call.answer("Платёжный сервис не отвечает, попробуйте позже", show_alert=True)
            return
        order = await db.order(order_id, call.from_user.id)
    await call.answer(f"Статус: {STATUS.get(order['status'], order['status'])}", show_alert=True)


@router.callback_query(F.data == "profile")
async def profile(call: CallbackQuery, db: Database):
    await db.upsert_user(call.from_user.id, call.from_user.username)
    row = await db.profile(call.from_user.id)
    await show(call, (f"👤 <b>Профиль</b>\nID: <code>{call.from_user.id}</code>\n"
                      f"С нами с: {row['created_at'][:10]}\n"
                      f"Покупок: {row['orders']}\nКуплено звёзд: {row['stars']}"), kb.back())


@router.callback_query(F.data == "history")
async def history(call: CallbackQuery, db: Database):
    lines = [
        f"№{o['id']}: {what(o)} для @{escape(o['recipient'])}, "
        f"{o['amount_rub']} ₽ ({STATUS.get(o['status'], o['status'])})"
        for o in await db.history(call.from_user.id)
    ]
    await show(call, "🧾 <b>История покупок</b>\n\n" + ("\n".join(lines) or "Покупок пока нет."), kb.back())


def support_text(config: Config) -> str:
    if config.support:
        return f"💬 Поддержка: @{escape(config.support)}"
    return "💬 Контакт поддержки пока не настроен."


@router.callback_query(F.data == "support")
async def support(call: CallbackQuery, config: Config):
    await show(call, support_text(config), kb.back())


@router.message(Command("support", "paysupport"))
async def support_command(message: Message, config: Config):
    await message.answer(support_text(config), reply_markup=kb.back())


@router.callback_query(F.data == "info")
async def info(call: CallbackQuery, db: Database):
    await show(call, (f"ℹ️ <b>О боте</b>\nПродажа Telegram Stars.\n"
                      f"Цена: {await db.price()} ₽ за 1 ⭐\nМинимум: {MIN_STARS} ⭐"), kb.back())


@router.callback_query()
async def stale(call: CallbackQuery):
    await call.answer("Кнопка устарела, отправьте /start", show_alert=True)


@router.message()
async def fallback(message: Message):
    await message.answer(WELCOME, reply_markup=kb.main_menu())
