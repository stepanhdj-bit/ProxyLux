# ProxyLux — Telegram Proxy Shop (ProxyMania)

Production-oriented Telegram-магазин прокси: **бот + Telegram Mini App + backend +
автоматическая закупка/выдача прокси** через официальный API ProxyMania.

---

## 1. Статус реализации

> **Документация:**
> [`docs/01_research_proxymania_api.md`](docs/01_research_proxymania_api.md) — API ProxyMania ·
> [`docs/02_architecture.md`](docs/02_architecture.md) — архитектура ·
> [`docs/03_plan_and_unknowns.md`](docs/03_plan_and_unknowns.md) — план ·
> [`docs/04_production_deployment.md`](docs/04_production_deployment.md) — production-чеклист

| Этап | Содержание | Статус |
|---|---|---|
| 0 | Анализ API ProxyMania + архитектура + план | ✅ |
| 1 | Каркас проекта (config, FastAPI, docker, .env.example) | ✅ |
| 2 | БД: 21 модель + Alembic-миграция | ✅ |
| 3 | Интеграция ProxyMania (ProviderInterface + ProxyManiaProvider + Mock + retry) | ✅ |
| 4 | Telegram-бот (aiogram 3): меню, каталог FSM, корзина, оплата, «Мои прокси», баланс+история, заказы+детали, рефералы, админ | ✅ |
| 4a | Оформление бота: стикерпак «ProxyLux 🦝» (4 шт., прозрачные), баннеры, прогресс-анимация закупки, экспорт прокси, продлить-все/автопродление, `/broadcast`, WebApp-кнопка, оповещение админа о новых пользователях | ✅ |
| 4b | Полнота бота: `/help` `/cancel` `/promo`, история баланса, детали заказа, продление двигает дату окончания, авто-истечение + предупреждения | ✅ |
| 5 | Telegram Mini App (React + TS + Vite): каталог/корзина/оплата/прокси/заказы/профиль | ✅ |
| 6 | Платежи: `PaymentProviderInterface` + ЮKassa + Mock + идемпотентный webhook | ✅ |
| 7 | Заказы: state machine (CAS-переходы), снапшоты цен | ✅ |
| 8 | Автовыдача: worker (arq), идемпотентная закупка, retry, polling IPv6, рефералы, автопродление | ✅ |
| 8a | Мультипровайдер: `ProviderInterface` + реестр, объединённый каталог, адаптер `Proxy6Provider` (проверен на живом proxy6.net), закупка каждой позиции своим поставщиком | ✅ |
| 9 | Админ-панель: REST (RBAC) + вкладка «Админ» в Mini App (дашборд/заказы/цены/промокоды) | ✅ |
| 10 | Рефералы + промокоды (управление из админки) | ✅ |
| 11 | Аналитика: конверсионная воронка, топ товаров/стран, выручка/прибыль/маржа | ✅ |
| 12 | Тесты: 82 шт., включая race conditions (конкурентная закупка, двойной webhook) + CI | ✅ |
| 13 | Docker: compose, nginx, TLS, бэкапы | ✅ |
| 14 | Production deployment: инструкция + чек-лист | ✅ |

**Тесты:** `114 passed` — включая двойной webhook, конкурентную двойную закупку (race),
retry, возврат, промокоды, рефералы, initData, RBAC админки, продление/продлить-все,
историю операций, деактивацию стран, истечение/уведомления, мультипровайдер, FX-конвертацию,
различение провайдеров в корзине, регрессию `/start` (новый пользователь + рефералка).

> **Реальный ключ ProxyMania подключён и проверен (2026-08-20)** — read-only методы работают,
> адаптер корректно парсит живые ответы. Баланс аккаунта `0 ₽` → для тестовой покупки нужно пополнение.
> Каталог живого API сейчас: **IPv4 — Россия (dedicated `r4` / shared `s4`) + Турция (`t4`); IPv6 — российские подсети** (см. `docs/01_research_proxymania_api.md`, §1.6).

---

## 2. Структура проекта

```
proxy-shop/
├── backend/
│   ├── app/
│   │   ├── core/            # config (pydantic-settings), security (initData HMAC), structured logging
│   │   ├── database/        # async engine, session, redis, Base (AsyncAttrs + naming convention)
│   │   ├── models/          # 21 модель + enums + FSM-переходы
│   │   ├── integrations/providers/  # ProviderInterface, ProxyManiaProvider (по /devapi), MockProvider, registry
│   │   ├── payments/        # PaymentProviderInterface, YooKassaProvider, MockPaymentProvider, registry
│   │   ├── services/        # users, catalog, pricing, cart, checkout, orders, payments, balance,
│   │   │                    # fulfillment, proxies, promo, referrals, notifications, analytics, dispatch
│   │   ├── bot/             # aiogram: handlers, keyboards, texts (RU/EN), states, middlewares
│   │   ├── api/             # REST v1 (Mini App), webhook'и, deps (initData auth, RBAC, rate limit)
│   │   ├── workers/         # arq: fulfill_order, sync_catalog, auto_renew + cron
│   │   └── main.py          # FastAPI app factory
│   ├── alembic/versions/0001_initial.py
│   ├── tests/               # 72 теста (unit + integration + API)
│   ├── pyproject.toml / Dockerfile
├── frontend/                # React 18 + TS + Vite (Mini App)
│   └── src/{pages,telegram.ts,api.ts,store.tsx,types.ts,styles.css}
├── nginx/nginx.conf         # reverse-proxy + TLS
├── docker-compose.yml
├── .env.example
└── docs/
```

---

## 3. Архитектура

```
Telegram ──► bot (aiogram, long-polling)          Telegram Mini App ──► Nginx (HTTPS)
                                                                          │
              ┌───────────────────────────┬──────────────────────────────┤
          PostgreSQL                  Redis                           api (FastAPI)
                                                                          │
              worker (arq) ───────────────────────────────────────────────┤
                                                                          │
                                    ProxyMania / proxy6 / … API  +  ЮKassa API
```

- **`api`** (FastAPI): REST для Mini App/админки + webhook оплаты.
- **`bot`** (aiogram, long-polling): весь флоу покупки в Telegram.
- **`worker`** (arq): закупка/выдача, синк каталога, автопродление, истечения.
- Все внешние вызовы (провайдеры, ЮKassa) — **только с сервера**.

### Воронка покупки
`/start` → каталог (БД/снапшот) → тип/страна/срок/кол-во/протокол → корзина (Redis) →
checkout (PENDING_PAYMENT) → оплата → **только серверное подтверждение** (webhook + check_payment) →
PAID → dispatch → worker: ревалидация цены/наличия → `buy` (placeholder в БД до вызова!) →
выдача прокси → COMPLETED → уведомление.

### Защита от двойной покупки (слои)
1. CAS-переходы статусов заказа (`UPDATE … WHERE status=…`) — единственная точка входа PAID→PROCESSING.
2. `provider_orders` (unique `order_item_id`) создаётся **до** вызова `buy` и коммитится (outbox).
3. `UNIQUE (provider, provider_order_id)` — глобальный backstop.
4. Проверка уже выданных `proxy_accounts` перед закупкой (retry-safe).
5. Прокси помечаются `set_comment("order:{id}")` — восстановление после краша.

---

## 4. Реально используемые endpoints ProxyMania (по https://proxymania.su/devapi)

| Метод магазина | Endpoint |
|---|---|
| Баланс | `GET /api/get_balance/{key}/` |
| Каталог/цены | `GET /api/get_countries/{key}?type=ipv4\|ipv6` |
| Наличие | `GET /api/get_freeproxys/{key}?country=…` (именно с «s») |
| Покупка | `GET /api/buy_proxies/{key}?country=&count=&type=&period=&protocol=` |
| Выдача/список | `GET /api/get_proxies/{key}/?filter=purchase_id&extended=1` |
| Продление | `POST /api/renew/{key}?type=&period=…` + form `proxy_ids=` |
| Метка заказа | `POST /api/set_comment/{key}?type=&comment=…` + form `proxy_ids=` |
| Замена (IPv6) | `POST /api/replace_proxies/{key}` |
| IP-auth | `POST /api/set_ipauth/{key}?type=&status=…` |

Ограничения учтены: через API покупаются только **IPv4 (вкл. shared `s4`) и IPv6**;
возврата/отмены и webhook'ов у поставщика нет; rate limits не задокументированы → throttle.

---

## 3.1 Мультипровайдер (добавление поставщиков)

Магазин поддерживает **несколько поставщиков одновременно**. Каталог объединяет
позиции всех провайдеров из env `PROVIDERS` (JSON); каждая позиция закупается
своим поставщиком. Готовые адаптеры: `proxymania`, `proxy6` (формат API
proxy6.net / proxy-store.com — широкая география), `mock`, `mockwide` (демо).

```bash
# Пример: ProxyMania + proxy6.net (оба РЕАЛЬНЫЕ, проверено)
PROVIDERS='[{"name":"proxymania","api_key":"..."},{"name":"proxy6","base_url":"https://proxy6.net/api","api_key":"..."}]'
```

- Новый поставщик добавляется реализацией `ProviderInterface` + регистрацией в
  `registry.build_provider` — без переписывания магазина.
- ProxyMania через developer API продаёт только свой сток (Россия + Турция, RUB);
  proxy6.net даёт широкую географию (64 страны IPv4 + shared + IPv6, USD).
  Объединённый каталог: **92 позиции**.
- **Валюта/FX:** магазин ведёт расчёт в `DEFAULT_CURRENCY` (RUB). proxy6 котирует в USD —
  цены автоматически конвертируются через `PROVIDER_FX_RATES` (JSON: `{"USD": 90.0}`).
  Конвертация применяется к себестоимости при оформлении заказа, ре-валидации цены
  и продлении прокси. Балансы и валюта каждого провайдера видны в админке
  (`/admin`, `/api/v1/admin/provider`).

## 4.0 Команды бота

- **Пользователь:** `/start` (реф. глубокие ссылки `?start=ref_XXX`), `/menu`, `/help`, `/cancel`.
- **Админ:** `/admin` (статистика), `/give N` (тестовое пополнение), `/provider` (ресинк всех
  поставщиков), `/promo КОД 20 [лимит]` (создать промокод), `/broadcast Текст` (рассылка).

## 4.1 Админ-панель

- **В Mini App:** вкладка «🛠 Админ» (видна только админам, `is_admin` в `/me`).
  Разделы: Дашборд (выручка день/неделя/месяц, прибыль, расходы, маржа, средний чек,
  конверсионная воронка, топ товаров/стран, баланс поставщика), Заказы (повтор/возврат,
  ошибки, зависшие закупки), Цены (глобальная/страновая/товарная наценка + индивидуальные
  цены), Промокоды (создание/вкл-выкл/удаление).
- **REST:** `/api/v1/admin/*` (см. `backend/app/api/admin.py`) — RBAC через `require_admin`.
- **В боте:** команда `/admin` — краткая статистика.

---

## 5. Схема БД (21 таблица)

`users, admins, countries, products, product_prices, price_overrides, pricing_rules,
settings, orders, order_items, payments, proxy_accounts, provider_orders, referrals,
referral_transactions, promo_codes, promo_usages, notifications, audit_logs,
analytics_events, balance_transactions`.

Индексы: `user_id, order_id, payment_id, provider_order_id, status, created_at`.
UUID-первичные ключи; деньги — NUMERIC/Decimal; пароли прокси шифруются Fernet (`APP_ENCRYPTION_KEY`).

---

## 6. Быстрый старт (разработка)

```bash
# Backend
cd backend
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
cp ../.env.example ../.env            # заполните BOT_TOKEN и пр.
.venv/bin/python -m pytest -q         # 72 теста
.venv/bin/uvicorn app.main:app --reload          # API: http://127.0.0.1:8000/health
.venv/bin/python -m app.bot                       # бот (long polling)

# Frontend
cd ../frontend
npm install && npm run dev             # http://localhost:5173 (проксирует /api на :8000)
```

## 7. Запуск полного стека (Docker)

Сервисы: `postgres`, `redis`, **`api`** (FastAPI: REST Mini App + админка + webhook оплаты),
**`bot`** (aiogram, long-polling — webhook не нужен), **`worker`** (arq: закупка/выдача/синк/автопродление),
`frontend` (статика Mini App), `nginx` (HTTPS reverse-proxy).

```bash
# 1. Конфиг
cp .env.example .env                  # заполнить секреты (см. §12)
nano .env                             # BOT_TOKEN, ADMIN_IDS, PROVIDERS, APP_ENCRYPTION_KEY, ...

# 2. Старт (api сам дождётся БД и применит миграции через entrypoint)
docker compose up -d --build

# 3. Проверка
docker compose ps                     # все сервисы — healthy/running
curl -s http://localhost:8000/health  # {"status":"ok",...}
docker compose logs -f bot worker api # живые логи
```

Полезные команды (`make`): `make up/down`, `make logs`, `make migrate`, `make backup`, `make shell`.

---

## 8. Настройка Telegram-бота

1. `@BotFather` → `/newbot` → получить `BOT_TOKEN`.
2. Записать в `.env`: `BOT_TOKEN=…`, `BOT_USERNAME=…`, `ADMIN_IDS=[ваш_id]`.
3. Mini App: `/mybots` → Bot Settings → Menu Button → URL = `https://<домен>/` (HTTPS обязателен).
4. **Webhook не требуется** — бот работает через long-polling в сервисе `bot` (docker compose).
   (Опционально: route `/telegram/webhook/{token}` есть в API для webhook-режима.)
5. Для разработки — long polling: `.venv/bin/python -m app.bot`.

## 9. Настройка Mini App

- Сборка: `npm run build` (статика `dist/`, раздаётся nginx).
- Дизайн-система: темы берутся из `Telegram.ThemeParams` (dark/light), safe-areas учтены.
- Аутентификация: каждый запрос подписан `initData`, проверяется на сервере (HMAC-SHA256 по `BOT_TOKEN`).

## 10. Настройка платежей (ЮKassa)

1. Личный кабинет ЮKassa → создать магазин → `YOOKASSA_SHOP_ID`, `YOOKASSA_SECRET_KEY`.
2. `.env`: `PAYMENT_PROVIDER=yookassa`.
3. Webhook в кабинете ЮKassa: `https://<домен>/payments/yookassa`.
4. Оплата подтверждается **только** серверно: webhook → `check_payment` по API (тело webhook не считается достоверным).

## 11. Production deployment (по шагам)

1. **VPS** с Docker + Docker Compose v2, домен с A-записью на сервер.
2. `cp .env.example .env` и заполнить: `BOT_TOKEN`, `BOT_USERNAME`, `ADMIN_IDS`,
   `PROVIDERS` (JSON с ключами поставщиков), `PROVIDER_FX_RATES`, `APP_ENCRYPTION_KEY`,
   `PAYMENT_PROVIDER=yookassa` + `YOOKASSA_*`, `WEBAPP_URL=https://<домен>`, `APP_ENV=production`.
   Ключ шифрования:
   `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
3. Сертификаты в `nginx/certs/fullchain.pem` и `privkey.pem` (certbot/Let's Encrypt),
   заменить `shop.example.com` в `nginx/nginx.conf` на свой домен.
4. `docker compose up -d --build` — миграции применятся автоматически (entrypoint api).
5. Мини-апп в BotFather: Menu Button → `https://<домен>/`.
6. Webhook ЮKassa в кабинете: `https://<домен>/payments/yookassa`.
7. Проверить: `curl https://<домен>/health`, `curl https://<домен>/ready`.
8. Бэкапы: тома `pg_data`, `redis_data` + `scripts/backup.sh` в cron.

---

## 12. Environment variables (см. `.env.example`)

`APP_NAME, APP_ENV, DEBUG, BOT_TOKEN, BOT_USERNAME, ADMIN_IDS, WEBAPP_URL, API_BASE_URL,
DATABASE_URL, REDIS_URL, PROVIDER_NAME, PROVIDERS, PROVIDER_FX_RATES,
PROXYMANIA_API_KEY, PROXYMANIA_BASE_URL, PROVIDER_TIMEOUT_SECONDS, PROVIDER_RATE_LIMIT_PER_SECOND,
PAYMENT_PROVIDER, YOOKASSA_SHOP_ID, YOOKASSA_SECRET_KEY, WEBHOOK_SECRET, APP_ENCRYPTION_KEY,
DEFAULT_CURRENCY, DEFAULT_MARKUP_PERCENT, PRICE_CHANGE_TOLERANCE_PERCENT,
REFERRAL_REWARD_PERCENT`.

---

## 13. Известные ограничения

1. **Краш между ответом `buy` и сохранением `purchase_id`** (окно ~миллисекунды) не устраним
   без idempotency-ключа на стороне ProxyMania; смягчено outbox-placeholder + меткой
   `set_comment("order:{id}")` + алертом в админке по «зависшим» `buying`-строкам.
2. Mobile/ISP/Residential/MTProto через API не закупаются — не показываются как покупаемые.
3. Автопродление реализовано на нашей стороне (у API поставщика нет auto-prolong).
4. Rate limits ProxyMania не задокументированы → консервативный throttle (2 req/s), при
   подключении реального ключа проверить фактические лимиты.
5. Админ-панель (веб UI) и аналитический дашборд — следующий этап; сейчас доступны
   `/api/v1/admin/stats` (RBAC) и команда бота `/admin`.
