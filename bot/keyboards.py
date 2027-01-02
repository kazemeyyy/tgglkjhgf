from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def _kb(*rows: list[tuple[str, str]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=text, callback_data=data) for text, data in row]
        for row in rows
    ])


def main_menu() -> InlineKeyboardMarkup:
    return _kb(
        [("⭐ Купить звёзды", "buy"), ("🎁 Подарки", "gifts")],
        [("👤 Мой профиль", "profile"), ("🧾 История покупок", "history")],
        [("💬 Поддержка", "support"), ("ℹ️ О боте", "info")],
    )


def amounts() -> InlineKeyboardMarkup:
    return _kb(
        [("50 ⭐", "amount:50"), ("100 ⭐", "amount:100"), ("250 ⭐", "amount:250")],
        [("500 ⭐", "amount:500"), ("1000 ⭐", "amount:1000"), ("2500 ⭐", "amount:2500")],
        [("⬅️ Назад", "menu")],
    )


def recipient(has_username: bool) -> InlineKeyboardMarkup:
    rows = [[("🙋 Себе", "self")]] if has_username else []
    return _kb(*rows, [("⬅️ Назад", "buy")])


def pay(order_id: int) -> InlineKeyboardMarkup:
    return _kb([("💳 Оплатить USDT", f"pay:{order_id}")], [("⬅️ В меню", "menu")])


def invoice(order_id: int, url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Открыть счёт", url=url)],
        [InlineKeyboardButton(text="🔄 Проверить оплату", callback_data=f"check:{order_id}")],
        [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")],
    ])


def admin_order(order_id: int, status: str):
    if status == "paid":
        return _kb([("🛒 Беру в работу", f"adm:take:{order_id}")])
    if status == "processing":
        return _kb([("✅ Выдано", f"adm:done:{order_id}")], [("⚠️ Проблема", f"adm:fail:{order_id}")])
    if status == "failed":
        return _kb([("🔁 Вернуть в работу", f"adm:retry:{order_id}")])
    return None


def panel() -> InlineKeyboardMarkup:
    return _kb(
        [("📊 Статистика", "panel:stats"), ("👥 Пользователи", "panel:users")],
        [("🧾 Заказы", "panel:orders"), ("❗ Ошибки", "panel:errors")],
    )


def cancel(order_id: int) -> InlineKeyboardMarkup:
    return _kb([("✖️ Отменить заказ", f"cancel:{order_id}")])


def confirm_broadcast() -> InlineKeyboardMarkup:
    return _kb([("📨 Отправить", "send_broadcast")])


def gifts(items: list[tuple[str, str]]) -> InlineKeyboardMarkup:
    buttons = [(text, f"gift:{gift_id}") for text, gift_id in items]
    rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
    return _kb(*rows, [("⬅️ Назад", "menu")])


def back() -> InlineKeyboardMarkup:
    return _kb([("⬅️ В меню", "menu")])
