import asyncio
import logging
from html import escape

from aiogram import Bot

from . import keyboards as kb
from .config import Config
from .cryptopay import CryptoPay
from .db import Database, what

log = logging.getLogger("payments")


async def _notify(bot: Bot, chat_id: int, text: str, markup=None) -> None:
    try:
        await bot.send_message(chat_id, text, reply_markup=markup)
    except Exception:
        log.exception("Не удалось отправить сообщение %s", chat_id)


async def sync_orders(orders: list, bot: Bot, db: Database, crypto: CryptoPay, config: Config) -> None:
    """Сверяет ожидающие заказы со счетами Crypto Pay."""
    if not orders:
        return
    by_invoice = {o["invoice_id"]: o for o in orders}
    for inv in await crypto.invoices(list(by_invoice)):
        order = by_invoice.get(inv["invoice_id"])
        if not order or inv.get("payload") != str(order["id"]):
            continue
        if inv["status"] == "paid":
            # move() вернёт True только один раз, поэтому повторной обработки нет
            if await db.move(order["id"], "pending", "paid"):
                log.info("Заказ %s оплачен", order["id"])
                await _notify(bot, order["user_id"],
                              f"✅ Заказ №{order['id']} оплачен и ждёт выдачи.")
                for admin in config.admin_ids:
                    await _notify(bot, admin,
                                  f"💰 Оплачен заказ №{order['id']}: {what(order)} "
                                  f"для @{escape(order['recipient'])}, {order['amount_rub']} ₽",
                                  kb.admin_order(order["id"], "paid"))
        elif inv["status"] == "expired":
            if await db.move(order["id"], "pending", "cancelled"):
                await _notify(bot, order["user_id"],
                              f"⌛ Счёт по заказу №{order['id']} истёк, заказ отменён.")


async def watch_payments(bot: Bot, db: Database, crypto: CryptoPay, config: Config) -> None:
    while True:
        try:
            orders = await db.pending()
            for i in range(0, len(orders), 100):
                await sync_orders(orders[i:i + 100], bot, db, crypto, config)
        except Exception as e:
            log.exception("Ошибка проверки платежей")
            await db.log_error(repr(e))
        await asyncio.sleep(15)
