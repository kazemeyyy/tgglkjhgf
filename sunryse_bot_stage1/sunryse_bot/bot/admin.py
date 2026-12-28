"""Ручная выдача звёзд администратором."""
import logging
from html import escape

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from . import keyboards as kb
from .config import Config
from .db import Database

log = logging.getLogger("admin")
router = Router()


def is_admin(event: Message | CallbackQuery, config: Config) -> bool:
    return event.from_user.id in config.admin_ids


router.message.filter(F.chat.type == "private", is_admin)
router.callback_query.filter(is_admin)


def card(order) -> str:
    return (f"Заказ №{order['id']}\nПолучатель: @{escape(order['recipient'])}\n"
            f"Звёзд: <b>{order['stars']}</b>\nОплачено: {order['amount_rub']} ₽")


@router.message(Command("orders"))
async def orders(message: Message, db: Database):
    rows = await db.open_orders()
    if not rows:
        await message.answer("Оплаченных невыданных заказов нет.")
    for o in rows:
        await message.answer(card(o), reply_markup=kb.admin_order(o["id"], o["status"]))


@router.callback_query(F.data.startswith("adm:"))
async def action(call: CallbackQuery, db: Database, bot: Bot):
    _, act, raw_id = call.data.split(":")
    order_id = int(raw_id)
    moves = {"take": ("paid", "processing"), "done": ("processing", "delivered"),
             "fail": ("processing", "failed"), "retry": ("failed", "processing")}
    old, new = moves[act]
    # переход выполнится только один раз: повторное нажатие ничего не сделает
    if not await db.move(order_id, old, new):
        await call.answer("Статус уже изменён. Откройте /orders", show_alert=True)
        return
    order = await db.order_by_id(order_id)
    log.info("Админ %s: заказ %s %s -> %s", call.from_user.id, order_id, old, new)
    await call.answer()
    await call.message.edit_text(card(order), reply_markup=kb.admin_order(order_id, new))
    texts = {
        "delivered": f"🎉 Заказ №{order_id} выполнен: {order['stars']} ⭐ отправлены @{escape(order['recipient'])}.",
        "failed": f"⚠️ По заказу №{order_id} возникла проблема. Напишите в поддержку: /support",
    }
    if new in texts:
        try:
            await bot.send_message(order["user_id"], texts[new])
        except Exception:
            log.exception("Не удалось уведомить покупателя, заказ %s", order_id)
            await call.message.answer("Статус сохранён, но покупателю сообщение не дошло.")
