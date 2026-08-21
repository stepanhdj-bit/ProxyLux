"""Тексты бота (RU/EN)."""
from __future__ import annotations

TEXTS: dict[str, dict[str, str]] = {
    "ru": {
        "welcome": "👋 Привет, <b>{name}</b>!\n\n"
                   "Добро пожаловать в <b>⚡ {brand}</b> — премиум-магазин прокси с мгновенной выдачей.\n\n"
                   "⚡️ Выдача за пару секунд\n"
                   "🌍 Реальные IP — Россия, Турция и другие страны\n"
                   "🔒 Приватные, shared и IPv6 прокси\n"
                   "💳 Оплата картой или с баланса\n"
                   "🎁 Реферальная программа +{ref}%\n\n"
                   "Выберите раздел 👇",
        "menu": "🏠 Главное меню",
        "buy": "🛒 Купить прокси",
        "my_proxies": "📦 Мои прокси",
        "balance": "💳 Баланс",
        "orders": "🧾 История заказов",
        "referrals": "🎁 Реферальная программа",
        "support": "🆘 Поддержка",
        "settings": "⚙️ Настройки",
        "choose_type": "Выберите тип прокси:",
        "choose_country": "Выберите страну:",
        "choose_period": "Выберите срок аренды:",
        "choose_count": "Выберите количество (или введите число):",
        "choose_protocol": "Выберите протокол:",
        "period_days": "{n} дн.",
        "months": "{n} мес.",
        "in_stock": "✅ {n} шт.",
        "in_stock_any": "✅ В наличии",
        "out_of_stock": "❌ Нет в наличии",
        "item_preview": "🧾 <b>{name}</b>\n"
                        "Страна: {country}\n"
                        "Срок: {period}\n"
                        "Количество: {count}\n"
                        "Протокол: {protocol}\n\n"
                        "Цена: <b>{price} ₽</b>",
        "add_to_cart": "➕ В корзину",
        "buy_now": "⚡ Купить сейчас",
        "back": "↩️ Назад",
        "cart": "🛒 <b>Корзина</b>\n\n{items}\nИтого: <b>{total} ₽</b>",
        "cart_empty": "Корзина пуста.",
        "cart_line": "{i}. {name} · {country} · {count} шт · {period} · {price} ₽",
        "checkout": "💳 <b>Оформление заказа</b>\n\n{summary}\n"
                    "Скидка: {discount} ₽\n"
                    "Итого: <b>{total} ₽</b>\n\n"
                    "Выберите способ оплаты:",
        "pay_card": "💳 Карта (ЮKassa)",
        "pay_crypto": "🪙 Крипта (CryptoBot)",
        "pay_balance": "💰 С баланса",
        "loading_catalog": "⏳ Загружаю каталог…\n(первый запуск — синхронизация с поставщиками)",
        "promo": "🎟 Промокод",
        "promo_prompt": "Введите промокод:",
        "promo_ok": "✅ Промокод применён: скидка {discount} ₽",
        "promo_fail": "⚠️ {msg}",
        "no_promo": "Промокод не применён",
        "pay_processing": "⏳ Заказ оплачен. Получаем прокси…",
        "payment_link": "💳 Для оплаты перейдите по ссылке:",
        "insufficient_balance": "❌ Недостаточно средств на балансе. Пополните баланс.",
        "order_done": "🎉 Заказ #{oid} выполнен!\nПрокси доступны в «📦 Мои прокси».",
        "order_failed": "⚠️ Не удалось автоматически получить прокси.\n"
                        "Ваш платёж в безопасности — мы уже обрабатываем заказ.",
        "my_proxies_title": "📦 <b>Мои прокси</b>",
        "no_proxies": "У вас пока нет прокси.",
        "proxy_line": "<code>{conn}</code>\nСтрана: {country} · {type}\nДо: {expire}",
        "copy": "📋 Скопировать",
        "renew": "🔄 Продлить",
        "details": "ℹ️ Подробнее",
        "balance_title": "💳 <b>Баланс</b>\n\nТекущий баланс: <b>{balance} ₽</b>",
        "topup": "➕ Пополнить",
        "history": "🧾 История операций",
        "topup_prompt": "Введите сумму пополнения (₽):",
        "topup_created": "💳 Платёж создан. Перейдите по ссылке:",
        "tx_history": "🧾 <b>История операций</b>",
        "tx_empty": "Операций пока нет.",
        "tx_line": "{date} · {type} · {amount} ₽",
        "orders_title": "🧾 <b>История заказов</b>",
        "no_orders": "Заказов пока нет.",
        "order_line": "#{oid} · {status} · {total} ₽ · {date}",
        "order_detail": "🧾 <b>Заказ #{oid}</b>\n\n"
                        "Статус: {status}\n"
                        "Сумма: <b>{total} ₽</b>\n"
                        "Скидка: {discount} ₽\n"
                        "Дата: {date}\n"
                        "{items}\n"
                        "{reason}",
        "order_items_title": "\n📦 Позиции:\n",
        "order_item_line": "• {count} шт · {period} дн · {protocol} — {price} ₽",
        "order_reason": "\n⚠️ Причина: {reason}",
        "webapp_open": "🌐 Открыть магазин",
        "export": "📄 Экспорт",
        "autorenew_on": "🔄 Автопродление: ✅",
        "autorenew_off": "🔄 Автопродление: ❌",
        "renew_all": "🔄 Продлить все",
        "renew_all_done": "🔄 Продлено прокси: {count}. Стоимость: {total} ₽",
        "renew_all_empty": "Нет активных прокси для продления.",
        "new_user_admin": "🆕 <b>Новый пользователь!</b>\n\n"
                           "ID: <code>{telegram_id}</code>\n"
                           "Имя: {name}\n"
                           "Юзернейм: @{username}\n"
                           "Всего пользователей: {total}",
        "referrals_title": "🎁 <b>Реферальная программа</b>\n\n"
                           "Ваша ссылка:\n<code>{link}</code>\n\n"
                           "👥 Приглашено: {invited}\n"
                           "💰 Заработано: {earned} ₽",
        "support_text": "🆘 <b>Поддержка</b>\n\nПо любым вопросам пишите: {contact}",
        "settings_title": "⚙️ <b>Настройки</b>\n\nЯзык: {language}",
        "lang_ru": "🇷🇺 Русский",
        "lang_en": "🇬🇧 English",
        "admin_stats": "📊 <b>Статистика</b>\n\nВыручка сегодня: {revenue_today} ₽\n"
                       "Выручка за неделю: {revenue_week} ₽\n"
                       "Заказов: {orders}\nПользователей: {users}\n"
                       "Баланс поставщика: {provider_balance} ₽",
        "cancel": "Отменено.",
        "error": "⚠️ Что-то пошло не так. Попробуйте ещё раз.",
        "help": "ℹ️ <b>Команды</b>\n\n"
                "/start — главное меню\n"
                "/menu — меню\n"
                "/cancel — отменить текущее действие\n\n"
                "🛒 Купить прокси — выбор типа, страны, срока и количества.\n"
                "📦 Мои прокси — список, продление, экспорт.\n"
                "💳 Баланс — пополнение и история операций.",
    },
    "en": {
        "welcome": "👋 Hi, <b>{name}</b>!\n\n"
                   "Welcome to <b>⚡ {brand}</b> — premium proxy store with instant delivery.\n\n"
                   "⚡️ Delivery in seconds\n"
                   "🌍 Real IPs — Russia, Turkey and more\n"
                   "🔒 Private, shared and IPv6 proxies\n"
                   "💳 Pay by card or from balance\n"
                   "🎁 Referral program +{ref}%\n\n"
                   "Choose a section 👇",
        "menu": "🏠 Main menu",
        "buy": "🛒 Buy proxies",
        "my_proxies": "📦 My proxies",
        "balance": "💳 Balance",
        "orders": "🧾 Order history",
        "referrals": "🎁 Referral program",
        "support": "🆘 Support",
        "settings": "⚙️ Settings",
        "choose_type": "Choose proxy type:",
        "choose_country": "Choose country:",
        "choose_period": "Choose rental period:",
        "choose_count": "Choose quantity (or type a number):",
        "choose_protocol": "Choose protocol:",
        "period_days": "{n} days",
        "months": "{n} mo.",
        "in_stock": "✅ {n} pcs.",
        "in_stock_any": "✅ In stock",
        "out_of_stock": "❌ Out of stock",
        "item_preview": "🧾 <b>{name}</b>\n"
                        "Country: {country}\n"
                        "Period: {period}\n"
                        "Count: {count}\n"
                        "Protocol: {protocol}\n\n"
                        "Price: <b>{price} ₽</b>",
        "add_to_cart": "➕ Add to cart",
        "buy_now": "⚡ Buy now",
        "back": "↩️ Back",
        "cart": "🛒 <b>Cart</b>\n\n{items}\nTotal: <b>{total} ₽</b>",
        "cart_empty": "Cart is empty.",
        "cart_line": "{i}. {name} · {country} · {count} pcs · {period} · {price} ₽",
        "checkout": "💳 <b>Checkout</b>\n\n{summary}\n"
                    "Discount: {discount} ₽\n"
                    "Total: <b>{total} ₽</b>\n\n"
                    "Choose payment method:",
        "pay_card": "💳 Card (YooKassa)",
        "pay_crypto": "🪙 Crypto (CryptoBot)",
        "pay_balance": "💰 From balance",
        "loading_catalog": "⏳ Loading catalog…\n(first run — syncing with providers)",
        "promo": "🎟 Promo code",
        "promo_prompt": "Enter promo code:",
        "promo_ok": "✅ Promo applied: -{discount} ₽",
        "promo_fail": "⚠️ {msg}",
        "no_promo": "No promo code",
        "pay_processing": "⏳ Paid. Getting your proxies…",
        "payment_link": "💳 Follow the link to pay:",
        "insufficient_balance": "❌ Insufficient balance. Please top up.",
        "order_done": "🎉 Order #{oid} completed!\nProxies are in «📦 My proxies».",
        "order_failed": "⚠️ Could not get proxies automatically.\n"
                        "Your payment is safe — we are on it.",
        "my_proxies_title": "📦 <b>My proxies</b>",
        "no_proxies": "You have no proxies yet.",
        "proxy_line": "<code>{conn}</code>\nCountry: {country} · {type}\nUntil: {expire}",
        "copy": "📋 Copy",
        "renew": "🔄 Renew",
        "details": "ℹ️ Details",
        "balance_title": "💳 <b>Balance</b>\n\nCurrent balance: <b>{balance} ₽</b>",
        "topup": "➕ Top up",
        "history": "🧾 Transactions",
        "topup_prompt": "Enter top-up amount (₽):",
        "topup_created": "💳 Payment created. Follow the link:",
        "tx_history": "🧾 <b>Transactions</b>",
        "tx_empty": "No transactions yet.",
        "tx_line": "{date} · {type} · {amount} ₽",
        "orders_title": "🧾 <b>Order history</b>",
        "no_orders": "No orders yet.",
        "order_line": "#{oid} · {status} · {total} ₽ · {date}",
        "order_detail": "🧾 <b>Order #{oid}</b>\n\n"
                        "Status: {status}\n"
                        "Total: <b>{total} ₽</b>\n"
                        "Discount: {discount} ₽\n"
                        "Date: {date}\n"
                        "{items}\n"
                        "{reason}",
        "order_items_title": "\n📦 Items:\n",
        "order_item_line": "• {count} pcs · {period} days · {protocol} — {price} ₽",
        "order_reason": "\n⚠️ Reason: {reason}",
        "webapp_open": "🌐 Open store",
        "export": "📄 Export",
        "autorenew_on": "🔄 Auto-renew: ✅",
        "autorenew_off": "🔄 Auto-renew: ❌",
        "renew_all": "🔄 Renew all",
        "renew_all_done": "🔄 Renewed proxies: {count}. Cost: {total} ₽",
        "renew_all_empty": "No active proxies to renew.",
        "new_user_admin": "🆕 <b>New user!</b>\n\n"
                           "ID: <code>{telegram_id}</code>\n"
                           "Name: {name}\n"
                           "Username: @{username}\n"
                           "Total users: {total}",
        "referrals_title": "🎁 <b>Referral program</b>\n\n"
                           "Your link:\n<code>{link}</code>\n\n"
                           "👥 Invited: {invited}\n"
                           "💰 Earned: {earned} ₽",
        "support_text": "🆘 <b>Support</b>\n\nContact us: {contact}",
        "settings_title": "⚙️ <b>Settings</b>\n\nLanguage: {language}",
        "lang_ru": "🇷🇺 Русский",
        "lang_en": "🇬🇧 English",
        "admin_stats": "📊 <b>Stats</b>\n\nRevenue today: {revenue_today} ₽\n"
                       "Revenue this week: {revenue_week} ₽\n"
                       "Orders: {orders}\nUsers: {users}\n"
                       "Provider balance: {provider_balance} ₽",
        "cancel": "Canceled.",
        "error": "⚠️ Something went wrong. Try again.",
        "help": "ℹ️ <b>Commands</b>\n\n"
                "/start — main menu\n"
                "/menu — menu\n"
                "/cancel — cancel current action\n\n"
                "🛒 Buy proxies — choose type, country, period, quantity.\n"
                "📦 My proxies — list, renew, export.\n"
                "💳 Balance — top-up and transaction history.",
    },
}


def t(lang: str, key: str, **kwargs) -> str:
    table = TEXTS.get(lang, TEXTS["ru"])
    return table.get(key, TEXTS["ru"].get(key, key)).format(**kwargs)
