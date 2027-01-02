"""Админ-панель: статистика, пользователи, заказы, цены, рассылка, ошибки."""
import asyncio
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from html import escape

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramRetryAfter
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from . import keyboards as kb
from .admin import card, is_admin
from .db import Database, what

router = Router()
router.message.filter(F.chat.type == "private", is_admin)
router.callback_query.filter(is_admin)

HELP = ("🛠 <b>Админ-панель</b>\n\n"
        "/price 1.6 — цена звезды, ₽\n/rate 80 — курс доллара, ₽\n"
        "/markup 30 — наценка в %\n/order 5 — открыть заказ\n"
        "/orders — очередь на выдачу\n/broadcast текст — рассылка")


def number(text: str | None) -> Decimal | None:
    try:
        value = Decimal((text or "").strip().replace(",", "."))
    except InvalidOperation:
        return None
    return value if value.is_finite() and 0 < value < 100000 else None


async def cost_per_star(db: Database) -> Decimal | None:
    """1000 звёзд на Fragment = cost_usd_1000 долларов."""
    rate = await db.setting("usd_rub")
    if not rate:
        return None
    return Decimal(await db.setting("cost_usd_1000", "15")) * Decimal(rate) / 1000


async def price_report(db: Database) -> str:
    price, cost = await db.price(), await cost_per_star(db)
    if cost is None:
        return f"Цена: {price} ₽. Задайте курс командой /rate, чтобы считать прибыль."
    markup = (price / cost - 1) * 100
    text = f"Цена: {price} ₽\nСебестоимость: {cost:.4f} ₽\nНаценка: {markup:.1f}%"
    return text + ("\n⚠️ Цена ниже себестоимости!" if price < cost else "")


@router.message(Command("admin"))
async def admin_menu(message: Message, db: Database):
    await message.answer(f"{HELP}\n\n{await price_report(db)}", reply_markup=kb.panel())


@router.message(Command("price", "rate", "markup"))
async def money(message: Message, command: CommandObject, db: Database):
    value = number(command.args)
    if value is None:
        await message.answer("Укажите положительное число, например /price 1.6")
        return
    if command.command == "price":
        await db.set_setting("price_rub", str(value))
    elif command.command == "rate":
        await db.set_setting("usd_rub", str(value))
    else:
        cost = await cost_per_star(db)
        if cost is None:
            await message.answer("Сначала задайте курс: /rate 80")
            return
        price = (cost * (1 + value / 100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        await db.set_setting("price_rub", str(price))
    await message.answer(await price_report(db))


@router.callback_query(F.data.startswith("panel:"))
async def panel(call: CallbackQuery, db: Database):
    section = call.data.split(":")[1]
    if section == "stats":
        parts = ["📊 <b>Выданные заказы</b> (дата создания, UTC)"]
        for title, since in (("Сегодня", "start of day"), ("7 дней", "-7 days"), ("Всё время", "-100 years")):
            s = await db.stats(since)
            parts.append(f"\n<b>{title}</b>: {s['n']} шт., {s['stars']} ⭐\n"
                         f"Выручка: {s['revenue']:.2f} ₽\nПрибыль: {s['profit']:.2f} ₽"
                         + (f"\nБез себестоимости: {s['unknown']}" if s["unknown"] else ""))
        parts.append("\nКомиссии Crypto Pay и сети не учтены.")
        text = "\n".join(parts)
    elif section == "users":
        count, rows = await db.users()
        text = f"👥 Всего: {count}\n\n" + "\n".join(
            f"<code>{u['id']}</code> @{escape(u['username'] or '—')}" for u in rows)
    elif section == "orders":
        text = "🧾 <b>Последние заказы</b>\n\n" + ("\n".join(
            f"№{o['id']}: {what(o)}, {o['amount_rub']} ₽, {o['status']}"
            for o in await db.last_orders()) or "Пусто")
    else:
        text = "❗ <b>Последние ошибки</b>\n\n" + ("\n\n".join(
            f"{e['created_at']}\n{escape(e['message'][:250])}" for e in await db.errors()) or "Ошибок нет")
    await call.answer()
    await call.message.answer(text)


@router.message(Command("order"))
async def one_order(message: Message, command: CommandObject, db: Database):
    raw = (command.args or "").strip()
    order = await db.order_by_id(int(raw)) if raw.isdecimal() and len(raw) < 10 else None
    if not order:
        await message.answer("Заказ не найден. Пример: /order 5")
        return
    markup = kb.admin_order(order["id"], order["status"])
    if order["status"] == "created":  # счёта ещё нет, отменять безопасно
        markup = kb.cancel(order["id"])
    await message.answer(f"{card(order)}\nСтатус: {order['status']}", reply_markup=markup)


@router.callback_query(F.data.startswith("cancel:"))
async def cancel(call: CallbackQuery, db: Database):
    done = await db.move(int(call.data.split(":")[1]), "created", "cancelled")
    await call.answer("Заказ отменён" if done else "Отменить уже нельзя", show_alert=True)


@router.message(Command("broadcast"))
async def broadcast(message: Message, command: CommandObject, state: FSMContext):
    text = (command.args or "").strip()
    if not text:
        await message.answer("Пример: /broadcast Сегодня скидки!")
        return
    await state.update_data(broadcast=text)
    await message.answer(f"Отправить всем?\n\n{escape(text)}", reply_markup=kb.confirm_broadcast())


@router.callback_query(F.data == "send_broadcast")
async def send_broadcast(call: CallbackQuery, state: FSMContext, db: Database, bot: Bot):
    text = (await state.get_data()).get("broadcast")
    await state.update_data(broadcast=None)  # защита от двойной отправки
    if not text:
        await call.answer("Уже отправлено или устарело", show_alert=True)
        return
    await call.answer("Рассылка началась")
    sent = failed = 0
    for user_id in await db.user_ids():
        for attempt in range(2):
            try:
                await bot.send_message(user_id, text, parse_mode=None)
                sent += 1
                break
            except TelegramRetryAfter as e:
                if attempt:
                    failed += 1
                    break
                await asyncio.sleep(e.retry_after)
            except Exception:
                failed += 1
                break
        await asyncio.sleep(0.05)
    await call.message.answer(f"Рассылка завершена. Доставлено: {sent}, не доставлено: {failed}")
