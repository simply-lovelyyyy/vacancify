#!/bin/sh
# Ежедневный бэкап PostgreSQL (сервис backup в docker-compose.prod.yml).
#
#   backup.sh        — работать бесконечно: дамп раз в сутки в BACKUP_HOUR (UTC)
#   backup.sh now    — один дамп сейчас и выйти (make prod-backup)
#
# Дампы — в /backups (на сервере ./backups), формат pg_dump -Fc: восстанавливается через
# pg_restore (make prod-restore FILE=...). Старше BACKUP_KEEP_DAYS дней удаляются.
# Подключение — стандартные переменные PGHOST, PGUSER, PGPASSWORD, PGDATABASE.
set -eu

KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
HOUR="${BACKUP_HOUR:-3}"
DIR=/backups

dump() {
	name="$DIR/${PGDATABASE}-$(date -u +%Y%m%d-%H%M%S).dump"
	# сначала во временный файл: оборванный дамп не должен выглядеть как готовый
	pg_dump --format=custom --no-owner --file="$name.part"
	mv "$name.part" "$name"
	find "$DIR" -name "${PGDATABASE}-*.dump" -mtime +"$KEEP_DAYS" -delete
	echo "$(date -u '+%F %T') бэкап готов: $name ($(du -h "$name" | cut -f1))"
}

if [ "${1:-}" = "now" ]; then
	dump
	exit 0
fi

while true; do
	now=$(date -u +%s)
	wait=$(( (HOUR * 3600 - now % 86400 + 86400) % 86400 ))
	[ "$wait" -eq 0 ] && wait=86400
	echo "следующий бэкап через $((wait / 3600)) ч $((wait % 3600 / 60)) мин"
	sleep "$wait"
	# ошибка одного дампа (например, БД перезапускалась) не должна останавливать расписание
	dump || echo "$(date -u '+%F %T') ОШИБКА бэкапа" >&2
done
