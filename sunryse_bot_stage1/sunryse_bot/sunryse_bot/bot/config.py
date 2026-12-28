import os
from dataclasses import dataclass
from decimal import Decimal

from dotenv import load_dotenv

MIN_STARS = 50  # минимальная покупка на Fragment
MAX_STARS = 100_000


@dataclass(frozen=True)
class Config:
    token: str
    admin_ids: frozenset[int]
    support: str
    default_price: Decimal
    db_path: str
    crypto_token: str
    testnet: bool


def load_config() -> Config:
    load_dotenv()
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("Не задан BOT_TOKEN в файле .env")
    price = Decimal(os.getenv("STAR_PRICE_RUB", "1.6"))
    if price <= 0:
        raise SystemExit("STAR_PRICE_RUB должна быть больше нуля")
    crypto = os.getenv("CRYPTO_PAY_TOKEN", "").strip()
    if not crypto:
        raise SystemExit("Не задан CRYPTO_PAY_TOKEN в файле .env")
    admins = os.getenv("ADMIN_IDS", "")
    return Config(
        token=token,
        admin_ids=frozenset(int(x) for x in admins.split(",") if x.strip()),
        support=os.getenv("SUPPORT_USERNAME", "").strip().lstrip("@"),
        default_price=price,
        db_path=os.getenv("DB_PATH", "data/bot.db"),
        crypto_token=crypto,
        testnet=os.getenv("CRYPTO_PAY_TESTNET", "true").strip().lower() != "false",
    )
