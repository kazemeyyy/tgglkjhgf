from decimal import Decimal
from pathlib import Path

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY,
    username TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS orders(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    recipient TEXT NOT NULL,
    stars INTEGER NOT NULL CHECK(stars > 0),
    amount_rub TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'created',
    invoice_id INTEGER UNIQUE,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS errors(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


def what(order) -> str:
    """Что купили: звёзды или подарок."""
    if order["item"]:
        return f"🎁 {order['item']} ({order['stars']} ⭐)"
    return f"{order['stars']} ⭐"


class Database:
    def __init__(self, path: str):
        self.path = path

    async def connect(self, default_price: Decimal) -> None:
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = await aiosqlite.connect(self.path)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.execute("PRAGMA foreign_keys = ON")
        await self.conn.executescript(SCHEMA)
        columns = [r["name"] for r in await (await self.conn.execute("PRAGMA table_info(orders)")).fetchall()]
        if "cost_rub" not in columns:  # обновление старой базы
            await self.conn.execute("ALTER TABLE orders ADD COLUMN cost_rub TEXT")
        if "item" not in columns:
            await self.conn.execute("ALTER TABLE orders ADD COLUMN item TEXT")
        await self.conn.execute(
            "INSERT OR IGNORE INTO settings VALUES('price_rub', ?)", (str(default_price),)
        )
        # если бот выключили во время создания счёта, разрешаем повторить
        await self.conn.execute("UPDATE orders SET status = 'created' WHERE status = 'invoicing'")
        await self.conn.commit()

    async def setting(self, key: str, default: str | None = None) -> str | None:
        row = await self._one("SELECT value FROM settings WHERE key = ?", (key,))
        return row["value"] if row else default

    async def set_setting(self, key: str, value: str) -> None:
        await self.conn.execute(
            "INSERT INTO settings VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        await self.conn.commit()

    async def _all(self, sql: str, args: tuple = ()):
        async with self.conn.execute(sql, args) as cur:
            return await cur.fetchall()

    async def users(self):
        count = (await self._one("SELECT COUNT(*) AS n FROM users"))["n"]
        return count, await self._all("SELECT * FROM users ORDER BY created_at DESC LIMIT 15")

    async def user_ids(self) -> list[int]:
        return [r["id"] for r in await self._all("SELECT id FROM users")]

    async def last_orders(self):
        return await self._all("SELECT * FROM orders ORDER BY id DESC LIMIT 15")

    async def errors(self):
        return await self._all("SELECT * FROM errors ORDER BY id DESC LIMIT 10")

    async def stats(self, since: str):
        return await self._one(
            "SELECT COUNT(*) AS n, COALESCE(SUM(stars), 0) AS stars, "
            "COALESCE(SUM(CAST(amount_rub AS REAL)), 0) AS revenue, "
            "COALESCE(SUM(CAST(amount_rub AS REAL) - CAST(cost_rub AS REAL)), 0) AS profit, "
            "COALESCE(SUM(cost_rub IS NULL), 0) AS unknown "
            "FROM orders WHERE status = 'delivered' AND created_at >= datetime('now', ?)",
            (since,),
        )

    async def close(self) -> None:
        await self.conn.close()

    async def _one(self, sql: str, args: tuple = ()):
        async with self.conn.execute(sql, args) as cur:
            return await cur.fetchone()

    async def upsert_user(self, user_id: int, username: str | None) -> None:
        await self.conn.execute(
            "INSERT INTO users(id, username) VALUES(?, ?) "
            "ON CONFLICT(id) DO UPDATE SET username = excluded.username",
            (user_id, username),
        )
        await self.conn.commit()

    async def price(self) -> Decimal:
        row = await self._one("SELECT value FROM settings WHERE key = 'price_rub'")
        return Decimal(row["value"])

    async def profile(self, user_id: int):
        return await self._one(
            "SELECT u.created_at, COUNT(o.id) AS orders, COALESCE(SUM(o.stars), 0) AS stars "
            "FROM users u LEFT JOIN orders o ON o.user_id = u.id AND o.status = 'delivered' "
            "WHERE u.id = ? GROUP BY u.id",
            (user_id,),
        )

    async def history(self, user_id: int):
        async with self.conn.execute(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT 10", (user_id,)
        ) as cur:
            return await cur.fetchall()

    async def create_order(self, user_id: int, recipient: str, stars: int, amount: str, cost: str | None, item: str | None = None) -> int:
        cur = await self.conn.execute(
            "INSERT INTO orders(user_id, recipient, stars, amount_rub, cost_rub, item) VALUES(?, ?, ?, ?, ?, ?)",
            (user_id, recipient, stars, amount, cost, item),
        )
        await self.conn.commit()
        return cur.lastrowid

    async def order(self, order_id: int, user_id: int):
        return await self._one("SELECT * FROM orders WHERE id = ? AND user_id = ?", (order_id, user_id))

    async def move(self, order_id: int, old: str, new: str) -> bool:
        cur = await self.conn.execute(
            "UPDATE orders SET status = ? WHERE id = ? AND status = ?", (new, order_id, old)
        )
        await self.conn.commit()
        return cur.rowcount == 1

    async def set_invoice(self, order_id: int, invoice_id: int) -> None:
        await self.conn.execute(
            "UPDATE orders SET invoice_id = ?, status = 'pending' WHERE id = ? AND status = 'invoicing'",
            (invoice_id, order_id),
        )
        await self.conn.commit()

    async def pending(self):
        async with self.conn.execute("SELECT * FROM orders WHERE status = 'pending'") as cur:
            return await cur.fetchall()

    async def order_by_id(self, order_id: int):
        return await self._one("SELECT * FROM orders WHERE id = ?", (order_id,))

    async def open_orders(self):
        async with self.conn.execute(
            "SELECT * FROM orders WHERE status IN ('paid', 'processing', 'failed') ORDER BY id"
        ) as cur:
            return await cur.fetchall()

    async def log_error(self, message: str) -> None:
        await self.conn.execute("INSERT INTO errors(message) VALUES(?)", (message[:1000],))
        await self.conn.commit()
