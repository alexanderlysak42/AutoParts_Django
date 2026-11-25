# Резервное копирование и восстановление базы

Скрипты в `scripts/` берут параметры подключения из `.env` (`DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`).

## Создание копии

```bash
scripts/backup_db.sh
```

- Формат — `pg_dump --format=custom`; файл `ИмяБазы_ГГГГММДДччммсс.dump` в каталоге `BACKUP_DIR` (по умолчанию `/var/backups/autoparts`).
- Копии старше `BACKUP_RETENTION_DAYS` дней (по умолчанию 30) удаляются автоматически.
- Расписание (ежедневно в 03:00, пользователь, под которым работает приложение):

  ```cron
  0 3 * * * /srv/autoparts/scripts/backup_db.sh >> /var/log/autoparts-backup.log 2>&1
  ```

- Копии должны храниться отдельно от рабочего сервера (ТЗ, п. 3.3): настройте копирование `BACKUP_DIR` на другой носитель или сервер.

## Восстановление

```bash
scripts/restore_db.sh /var/backups/autoparts/AutoParts_20261120030000.dump
.venv/bin/python manage.py migrate
```

Скрипт требует ввести слово `RESTORE`: все текущие данные базы будут заменены содержимым копии. После восстановления выполните `manage.py migrate`, если копия старше последних миграций, и `manage.py sync_roles`.

Проверяйте восстановление хотя бы раз в квартал на отдельной базе, а не на рабочей.
