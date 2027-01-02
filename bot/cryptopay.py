"""Клиент официального Crypto Pay API (@CryptoBot)."""
from decimal import Decimal

import aiohttp


class CryptoPayError(Exception):
    pass


class CryptoPay:
    def __init__(self, token: str, testnet: bool):
        host = "testnet-pay.crypt.bot" if testnet else "pay.crypt.bot"
        self.base = f"https://{host}/api/"
        self.session = aiohttp.ClientSession(
            headers={"Crypto-Pay-API-Token": token},
            timeout=aiohttp.ClientTimeout(total=20),
        )

    async def _call(self, method: str, **params):
        try:
            async with self.session.post(self.base + method, json=params) as resp:
                data = await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as e:
            raise CryptoPayError(f"{method}: {type(e).__name__}") from e
        if not isinstance(data, dict) or not data.get("ok"):
            raise CryptoPayError(f"{method}: {data.get('error') if isinstance(data, dict) else data}")
        return data["result"]

    async def check_token(self):
        return await self._call("getMe")

    async def create_invoice(self, order_id: int, amount_rub: str, stars: int) -> dict:
        return await self._call(
            "createInvoice",
            currency_type="fiat",
            fiat="RUB",
            accepted_assets="USDT",
            amount=str(Decimal(amount_rub)),
            description=f"Заказ №{order_id} ({stars} Stars)",
            payload=str(order_id),
            expires_in=1800,
        )

    async def invoices(self, ids: list[int]) -> list[dict]:
        result = await self._call("getInvoices", invoice_ids=",".join(map(str, ids)), count=len(ids))
        return result["items"]

    async def close(self) -> None:
        await self.session.close()
