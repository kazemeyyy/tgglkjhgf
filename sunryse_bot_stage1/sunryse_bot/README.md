# SunrySe: этап 1 (меню, профиль, история, расчёт цены)

## Запуск на Windows 11
1. Установите Python 3.11+ с python.org (отметьте "Add Python to PATH").
2. Распакуйте архив, откройте PowerShell в папке sunryse_bot.
3. Выполните:

       py -m venv .venv
       .venv\Scripts\python -m pip install -r requirements.txt
       copy .env.example .env
       notepad .env

4. Токен: @BotFather -> /mybots -> ваш бот -> API Token. Никому его не показывайте.
5. Запуск:  .venv\Scripts\python -m bot.main

STAR_PRICE_RUB используется только при первом запуске, дальше цена хранится в базе.

## Оплата (этап 2)
Добавьте в .env строки CRYPTO_PAY_TOKEN и CRYPTO_PAY_TESTNET=true.
Токен: @CryptoTestnetBot -> Crypto Pay -> Create App.

## Выдача (этап 3)
Оплаченный заказ приходит админу: «Беру в работу» -> купить на fragment.com -> «Выдано».
Команда /orders показывает все невыданные заказы.

## Админ-панель (этап 4)
/admin — меню и команды. Сначала задайте курс: /rate (рублей за доллар).
Себестоимость считается из 15 $ за 1000 звёзд; если цена Fragment изменится,
поменяйте настройку cost_usd_1000 в таблице settings.

## Этапы
2. Оплата USDT через Crypto Pay, проверка платежа, защита от повторной оплаты.
3. Выдача звёзд и защита от повторной выдачи.
4. Админ-панель: пользователи, заказы, цены, наценка, статистика, рассылка, ошибки.
