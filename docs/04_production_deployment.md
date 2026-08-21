# 4. Production deployment — чек-лист

## Перед запуском

- [ ] VPS (Ubuntu 22.04+) + Docker + Docker Compose v2
- [ ] Домен + A-запись на VPS; HTTPS-сертификаты (Let's Encrypt / certbot)
- [ ] `@BotFather`: бот создан, `BOT_TOKEN`, username, Menu Button → URL Mini App
- [ ] ЮKassa: магазин создан, `YOOKASSA_SHOP_ID` / `YOOKASSA_SECRET_KEY`, webhook URL
- [ ] ProxyMania: аккаунт + `PROXYMANIA_API_KEY` (личный кабинет → Профиль)

## Развёртывание

```bash
git clone <repo> && cd <repo>
cp .env.example .env
# заполнить ВСЕ секреты (см. .env.example)
# APP_ENV=production, PROVIDER_NAME=proxymania, PAYMENT_PROVIDER=yookassa
# APP_ENCRYPTION_KEY: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

# сертификаты в nginx/certs/{fullchain.pem,privkey.pem} + домен в nginx/nginx.conf
docker compose up -d --build
docker compose exec api alembic upgrade head

# проверить
curl -s https://<домен>/health
curl -s https://<домен>/ready    # database/redis/provider/payment = ok
```

## Telegram webhook

```bash
curl "https://api.telegram.org/bot<BOT_TOKEN>/setWebhook?url=https://<домен>/telegram/webhook/<BOT_TOKEN>"
```

## Мониторинг

| Что | Как |
|---|---|
| Liveness | `GET /health` (каждые 30 сек) |
| Readiness | `GET /ready` — PostgreSQL, Redis, ProxyMania (баланс), платёжка |
| Ошибки заказов | админка → Заказы → «Ошибки», или `GET /api/v1/admin/errors` |
| Зависшие закупки | `GET /api/v1/admin/errors` → `stuck_provider_orders` (status='buying' > 5 мин) |
| Баланс поставщика | админка → Дашборд / `GET /api/v1/admin/provider` |
| Логи | structured JSON в stdout → `docker compose logs -f api worker` |

## Бэкапы

- Тома: `pg_data`, `redis_data` (сохраняются при `docker compose down` без `-v`)
- Периодический дамп: `docker compose exec postgres pg_dump -U proxyshop proxyshop > backup.sql`
- Хранить дампы вне сервера (S3/внешний диск)

## Обновление

```bash
git pull
docker compose up -d --build
docker compose exec api alembic upgrade head
```

## Безопасность (повторение)

- [ ] Секреты только в `.env` (не в Git); `.env` в `.gitignore`
- [ ] `APP_ENCRYPTION_KEY` задан и не меняется после первого запуска (иначе пароли прокси не расшифруются)
- [ ] Webhook ЮKassa — только `https://<домен>/payments/yookassa`
- [ ] `ADMIN_IDS` содержит ваш Telegram ID
- [ ] `nginx/certs` не попадают в Git
