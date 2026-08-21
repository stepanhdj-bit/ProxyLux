#!/usr/bin/env bash
# Резервное копирование PostgreSQL (ProxyShop).
# Запуск: ./scripts/backup.sh [путь_для_бэкапов]  (по умолчанию ./backups)
set -euo pipefail

BACKUP_DIR="${1:-backups}"
mkdir -p "$BACKUP_DIR"
STAMP="$(date +%Y%m%d_%H%M%S)"
FILE="$BACKUP_DIR/proxyshop_$STAMP.sql.gz"

docker compose exec -T postgres pg_dump -U proxyshop proxyshop | gzip > "$FILE"

echo "Backup: $FILE ($(du -h "$FILE" | cut -f1))"

# Ротация: храним последние 7 бэкапов
ls -1t "$BACKUP_DIR"/proxyshop_*.sql.gz 2>/dev/null | tail -n +8 | xargs -r rm -f
echo "Rotation done (keep 7)."
