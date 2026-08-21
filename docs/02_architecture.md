# 2. Архитектура ProxyShop

## 2.1 Цели и не-цели

**Цели:** надёжность (идемпотентность, никаких двойных покупок), безопасность, скорость UX,
максимальная автоматизация, расширяемость (другие поставщики и платёжки без переписывания ядра).

**Не-цели:** симуляция неподдерживаемых API функций (mobile/ISP/residential через API не покупаем —
см. 01_research); «честная» выдача только после реального ответа поставщика.

## 2.2 Стек

| Слой | Технология |
|---|---|
| Backend | Python 3.12, FastAPI (REST + webhooks + админка), aiogram 3 (бот) |
| БД | PostgreSQL 16, SQLAlchemy 2 (async), Alembic (миграции) |
| Кэш/очередь | Redis (кэш, блокировки, очередь задач arq) |
| Worker | arq (asyncio background jobs: fulfillment, продления, sync, уведомления) |
| Интеграции | httpx (async), отдельные адаптеры под каждого поставщика/платёжку |
| Frontend | React 18 + TypeScript + Vite, Telegram Web App SDK, Telegram ThemeParams |
| Инфра | Docker Compose, Nginx (HTTPS), PostgreSQL, Redis |

## 2.3 Структура репозитория

```
proxy-shop/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI app factory
│   │   ├── core/                    # config (pydantic-settings), security, logging, exceptions, constants
│   │   ├── database/                # engine, session, base, redis, uow
│   │   ├── models/                  # SQLAlchemy ORM (все таблицы)
│   │   ├── schemas/                 # Pydantic v2 схемы (REST + админка)
│   │   ├── bot/                     # aiogram: handlers, keyboards, middlewares, FSM-стейты, тексты
│   │   ├── api/                     # роутеры: mini-app, admin, webhooks, health
│   │   ├── services/                # users, orders, cart, pricing, proxy_accounts, analytics, notifications
│   │   ├── payments/                # PaymentProvider ABC + реализации + webhook-обработка
│   │   ├── integrations/            # providers/ (ProviderInterface, ProxyManiaProvider, MockProvider, registry)
│   │   ├── workers/                 # arq jobs: fulfillment, renew, catalog_sync, payment_check, cleanup
│   │   ├── middleware/              # initData auth, rate-limit, RBAC, request-id
│   │   └── utils/                   # money (Decimal), idempotency, redacting filter
│   ├── alembic/                     # миграции
│   ├── tests/                       # unit / integration / e2e
│   ├── pyproject.toml
│   ├── Dockerfile
│   └── .env.example
├── frontend/                        # React + TS + Vite Mini App
│   └── src/{pages,components,hooks,api,store,styles,lib}
├── nginx/                           # конфиг reverse-proxy + TLS
├── docker-compose.yml
├── .env.example
└── README.md
```

## 2.4 Топология развёртывания

```
Telegram (Bot API / Mini App) ──► Nginx (HTTPS) ──► api (FastAPI + aiogram webhook)
                                                       │
                             ┌──────────────┬─────────┴──────────┐
                          PostgreSQL        Redis            worker (arq)
                                                               │
                                               ProxyMania API / Payment API
```
- Один FastAPI-процесс обслуживает REST (Mini App, админка) и принимает Telegram webhook (aiogram).
- Отдельный процесс `worker` выполняет фоновые задачи (закупка, продления, polling IPv6, sync каталога).
- Все внешние HTTP-вызовы (ProxyMania, платёжка) — только с сервера.

## 2.5 Воронка покупки (end-to-end)

```
1. /start → user создаётся/обновляется в БД (upsert по telegram_id), пишется event user_started
2. Каталог → данные из БД/кэша (sync worker наполняет из ProxyMania get_countries/get_freeproxys)
3. Выбор типа → страны → кол-во → срок → протокол → Корзина (Redis, TTL)
4. Checkout → создаётся Order(CREATED→PENDING_PAYMENT) + Payment (idempotency_key=UUID)
5. Оплата через провайдера (Mini App / invoice) → подтверждение ТОЛЬКО через серверный webhook/проверку
6. Webhook: проверка подписи → идемпотентная фиксация Payment(succeeded) → Order=PAID → кредит баланса (ledger) → enqueue fulfillment
7. Worker: Redis-lock + SELECT FOR UPDATE на order → ревалидация цены/наличия у поставщика →
   buy_proxies(comment=purchase_id) → poll get_proxies(filter=purchase_id) для IPv6 →
   сохранение proxy_accounts + provider_orders → Order=COMPLETED → уведомление пользователя + админа
8. Транзиентная ошибка → backoff retry (статус PROCESSING); перманентная → Order=FAILED → refund flow → уведомление
```

## 2.6 Доменная модель и схема БД

UUID для `users/orders/order_items/payments/...`; `telegram_id`, `provider_proxy_id`, `purchase_id` — натуральные ключи.

| Таблица | Ключевые поля | Примечание |
|---|---|---|
| `users` | id UUID PK, telegram_id UNIQUE, username, name, language_code, balance DECIMAL, currency, referral_code UNIQUE, referrer_id FK, is_banned, created_at | баланс меняется только через ledger |
| `admins` | id, user_id FK UNIQUE, role (owner/admin/manager/support), created_at | RBAC |
| `countries` | id, provider_code UNIQUE (`r4`,`s4`,`ru`,…), iso2, name, proxy_type, is_shared, is_active | snapshot из get_countries |
| `products` | id, provider_key (`ipv4`,`ipv4_shared`,`ipv6`), name, description, type, icon, sort_order, is_active | динамический каталог |
| `product_prices` | id, product_id FK, country_id FK, period_days, tier_min, tier_max, base_price DECIMAL, updated_at | тир-сетка из get_countries |
| `price_overrides` | id, product_id, country_id, period_days, customer_price DECIMAL, is_active | фикс. цена товара (побеждает наценку) |
| `pricing_rules` | id, scope (global/product/category/country), product_id?, country_id?, rule_type (fixed_markup/percent_markup), value, priority, is_active | наценка |
| `orders` | id UUID PK, user_id FK, status ENUM, total_amount, base_cost, discount_amount, currency, promo_code_id?, created_at, paid_at, completed_at, failure_reason | индексы: user_id, status, created_at |
| `order_items` | id, order_id FK, product_id FK, country_id FK, period_days, count, protocol, unit_cost, unit_price, total_cost, total_price | снапшот цен на момент заказа |
| `proxy_accounts` | id, order_id FK, order_item_id FK, user_id FK, provider_proxy_id, ip, port, username, password_enc, protocol, type, country, comment, expire_at, status | пароль шифруется (Fernet, ключ из env) |
| `payments` | id UUID PK, user_id, order_id, provider, provider_payment_id, idempotency_key UNIQUE, amount, currency, status, payload JSONB | защита от повторной оплаты |
| `balance_transactions` | id, user_id, type (deposit/purchase/refund/referral_reward/auto_renew/admin_adjustment), amount, balance_after, order_id?, payment_id?, idempotency_key UNIQUE, created_at | ledger, «только append» |
| `referrals` | id, referrer_id FK, referred_id FK, UNIQUE(referrer_id, referred_id), reward_percent, status | |
| `referral_transactions` | id, referral_id FK, order_id FK, amount, status (pending/credited/revoked), created_at | начисления логируются |
| `promo_codes` | id, code UNIQUE, discount_type (percent/fixed), value, min_order, max_uses, used_count, expires_at, scope JSONB, is_active | |
| `promo_usages` | id, promo_code_id FK, user_id FK, order_id FK, discount_amount, created_at, UNIQUE(promo_code_id, order_id) | |
| `notifications` | id, user_id, type, title, body, data JSONB, is_read, created_at | |
| `audit_logs` | id, actor_user_id?, actor_admin_id?, action, entity_type, entity_id, before/after JSONB, ip, created_at | |
| `provider_orders` | id, order_id FK UNIQUE, provider, provider_order_id (purchase_id) UNIQUE(provider, provider_order_id), status, sum, raw JSONB | гарантия «1 заказ = 1 покупка» |
| `settings` | key PK, value JSONB, updated_at | глобальные настройки/наценки |
| `analytics_events` | id, user_id, event_name, properties JSONB, created_at | user_started…order_failed |

Индексы (обязательно): `user_id`, `order_id`, `payment_id`, `provider_order_id`, `status`, `created_at` — в перечисленных таблицах.

Корзина — в Redis (`cart:{user_id}`, TTL ~24 ч); в БД фиксируется только при checkout.

## 2.7 State machine заказов

Состояния: `CREATED → PENDING_PAYMENT → PAID → PROCESSING → PURCHASING → COMPLETED`,
`…→ FAILED → REFUND_PENDING → REFUNDED`, `PENDING_PAYMENT → CANCELLED`.

Разрешённые переходы (single source of truth в коде + guard-функция, запрет «в обратную сторону»):

| Из \ В | CREATED | PENDING_PAYMENT | PAID | PROCESSING | PURCHASING | COMPLETED | FAILED | REFUND_PENDING | REFUNDED | CANCELLED |
|---|---|---|---|---|---|---|---|---|---|---|
| CREATED | — | ✅ (checkout) | | | | | | | | ✅ (expire/user) |
| PENDING_PAYMENT | | — | ✅ (webhook OK) | | | | | ✅ (ручной до закупки) | | ✅ |
| PAID | | | — | ✅ (worker взял) | | | | ✅ | | |
| PROCESSING | | | | — | ✅ (цена/наличие OK) | | ✅ (перманентная) | | | |
| PURCHASING | | | | ✅ (retry транзиентной) | — | ✅ (выдано) | ✅ | | | |
| FAILED | | | | ✅ (ручной повтор) | | | — | ✅ (авто/ручной) | | |
| REFUND_PENDING | | | | | | | | — | ✅ | | |

Терминальные: `COMPLETED`, `REFUNDED`, `CANCELLED`. Любой иной переход — exception + audit_log.

## 2.8 Ценообразование

- **Себестоимость** — из тир-сетки `get_countries` (перезапрос перед покупкой).
- **Наценка** — правила `pricing_rules` с приоритетом (чем специфичнее, тем выше):
  `price_overrides` (товар/страна/срок) → правило страны → правило категории → правило товара → глобальное.
  Типы: `PERCENT_MARKUP` (`цена = себестоимость × (1 + p/100)`) и `FIXED_MARKUP` (`цена = себестоимость + F`).
- Все деньги — `Decimal` (в БД NUMERIC(18,4) для цен / NUMERIC(18,2) для баланса), округление копеек вверх, флор = `себестоимость + минимальная маржа` (защита от отрицательной маржи).
- Снапшот цен фиксируется в `order_items` на момент заказа; перед покупкой у поставщика цена **перепроверяется** — при расхождении сверх допуска (напр. 5%) заказ переводится в FAILED с уведомлением (не покупаем вслепую).

## 2.9 Абстракция поставщика

```python
class ProviderInterface(Protocol):
    name: str
    async def get_balance(self) -> Decimal
    async def list_countries(self, type: str) -> list[CountryInfo]
    async def get_availability(self, country: str) -> int
    async def estimate_price(self, country: str, type: str, count: int, period: int) -> Decimal
    async def buy(self, *, country, type, count, period, protocol, comment) -> PurchaseResult
    async def list_proxies(self, filter: str | None = None, extended: bool = True) -> list[ProxyInfo]
    async def renew(self, ids: list[str], *, type, country, period) -> RenewResult
    async def set_comment(self, ids, *, type, comment) -> None
    async def replace_proxies(self, ids) -> None      # IPv6 only
    async def set_ip_auth(self, ids, *, type, status, ip) -> None
```
- `ProxyManiaProvider` — реализация строго по `/devapi` (см. 01_research §1.4).
- `Proxy6Provider` — реализация по реальному API proxy6.net (широкая география, USD).
- `MockProvider` / `MockWideProvider` — для тестов/dev с инъекцией отказов (та же сигнатура).
- `ProviderRegistry` (мультипровайдер): `configured_providers()` возвращает всех
  провайдеров из env `PROVIDERS`; каталог объединяет их позиции, каждая позиция
  закупается своим поставщиком (`OrderItem.provider`).
- **FX:** у провайдера есть `currency`; суммы конвертируются в `DEFAULT_CURRENCY`
  через `PROVIDER_FX_RATES` (utils.money.convert_to_base) в checkout, ре-валидации
  цены и продлении.

## 2.10 Платежи

```python
class PaymentProviderInterface(Protocol):
    async def create_payment(order, amount, currency, description) -> PaymentIntent
    async def check_payment(payment) -> PaymentStatus
    async def handle_webhook(payload, signature) -> WebhookResult   # проверка подписи обязательна
    async def refund_payment(payment, amount) -> RefundResult
```
- Статус `PAID` присваивается **только** после серверной проверки (webhook с проверкой подписи или `check_payment` по API). Клиентское «нажал оплатить» ничего не подтверждает.
- Идемпотентность: `payments.idempotency_key UNIQUE` + `balance_transactions.idempotency_key UNIQUE` + guard на статусе order.
- Выбор провайдера (ЮKassa / CryptoBot / RoboKassa / …) — через конфиг; конкретную реализацию подключаем после вашего ответа (см. вопросы).

## 2.11 Безопасность

- **Telegram initData** валидируется на сервере (HMAC-SHA256 по `BOT_TOKEN`), `auth_date` не старше N сек; бот-handler'ы доверяют только проверенным данным.
- **Webhook платежей:** проверка подписи (HMAC/secret), допуск только IP провайдера (опционально), idempotency-key.
- **RBAC:** `admins.role` + dependency-проверка на каждом админ-эндпоинте; audit_log на чувствительных действиях.
- **Secrets:** только environment; `.env` в `.gitignore`; ключ ProxyMania в URL → только серверные вызовы, ключ вырезается из логов ред-фильтром.
- **Данные прокси:** пароли шифруются при хранении (Fernet, ключ в env), не логируются; выдача — только владельцу после проверки `user_id`.
- **Rate limiting** (Redis sliding window) на API Mini App и на публичные эндпоинты; anti-abuse лимиты на покупки/промокоды.
- SQLAlchemy-параметризация (защита от SQLi), вывод экранирован во фронте (XSS), CORS закрыт.

## 2.12 Кэширование и фоновые задачи

Кэш (Redis, TTL): страны/типы (10 мин), цены (10 мин), наличие (60–120 сек — часто меняется), настройки (5 мин).
**Перед покупкой** — обязательный живой перезапрос цены/наличия (требование ТЗ).

Worker (arq), по cron/событиям:
- `fulfill_order` (по событию оплаты) — закупка + выдача, retry с exponential backoff;
- `poll_ipv6_delivery` — polling `get_proxies?filter=purchase_id`;
- `catalog_sync` — периодическая синхронизация каталога/цен/наличия;
- `auto_renew` — автопродления (проверка баланса → уведомление → `renew`);
- `payment_reconcile` — проверка зависших платежей;
- `cleanup` / `analytics_rollup`.

## 2.13 Логирование и мониторинг

- Structured logging (JSON): `order_id, user_id, payment_id, provider_order_id, timestamp, status` — контекст на каждый заказ.
- Ошибки API: `endpoint, status_code, provider_code, request_id` — **без** ключей и паролей (redacting filter).
- Эндпоинты: `/health` (liveness), `/ready` (PostgreSQL + Redis + ProxyMania `get_balance` + платёжка).

## 2.14 Брендинг и дизайн-система

- Название/лого/цвета — в конфиге (`BRAND_NAME` и т.д.), код не привязан к бренду. Дефолт-бренд: **ProxyLux** (можно сменить).
- Mini App: dark/light из `Telegram.ThemeParams`, glassmorphism умеренно, skeleton-loading, toast'ы, микроанимации, safe-areas, кнопки ≥44px.

## 2.15 Принятые решения и компромиссы

1. **Каталог = только то, что покупается по API** (IPv4 / IPv4 Shared / IPv6). Mobile/ISP/Residential/MTProto не имитируем.
2. **Автопродление — на нашей стороне** (у поставщика параметра auto-prolong в API нет).
3. **Возвраты — на уровне нашего магазина** (у поставщика отмены нет).
4. **Webhook'ов поставщика нет** → polling для IPv6.
5. **Деньги — Decimal, тир-цены — с перезапросом перед покупкой.**
