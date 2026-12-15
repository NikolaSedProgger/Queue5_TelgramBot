# Student Queue Bot

Telegram-бот очередей для студенческих групп. Python + FastAPI + aiogram-compatible Telegram Bot API calls + Neon PostgreSQL + Telegram Mini App + Vercel Functions/Cron.

## Функциональность

- `/queue "Название" [5m]` — одна очередь; задержка по умолчанию 5 минут.
- `/queues "Название 1" "Название 2" [5m] [0|1]` — несколько очередей в одном сообщении; задержка по умолчанию 5 минут, флаг по умолчанию `0`.
- Поддерживаемые интервалы: `30s`, `5m`, `2h`.
- Mini App с записью в первую тройку, основную очередь и выходом.
- Первая тройка закрывается сразу после заполнения или по истечении 3 минут после открытия записи. Свободные места заполняются первыми участниками основной очереди.
- Флаг `1` запрещает одному человеку записываться в несколько очередей одного набора.
- `/shuffle` перемешивает основную очередь последнего `/queue`.
- `/shuffle "Физика"` перемешивает основную очередь указанной очереди из последнего `/queues`.
- Первые три места не перемешиваются.
- Новая команда `/queue` или `/queues` закрывает предыдущий активный набор очередей в этой группе.
- Состояние хранится в PostgreSQL.

## Структура

```text
api/index.py          FastAPI webhook, API и cron endpoint
public/miniapp/       Статические файлы Telegram Mini App
sql/schema.sql        SQL-схема
tests/                Базовые тесты парсинга и подписи
admins.json           Telegram ID администраторов
vercel.json           Конфигурация функций и Cron
.env.example          Пример переменных окружения
```

## 1. Создать Telegram-бота и Mini App

1. Создайте бота через [@BotFather](https://t.me/BotFather).
2. Сохраните токен.
3. В @BotFather создайте Mini App (Web App), задайте HTTPS URL `https://ВАШ-ДОМЕН/miniapp/`.
4. Укажите short name Mini App и внесите его в `MINI_APP_SHORT_NAME`.
5. Добавьте бота в группу. Для команд с параметрами в группах бот должен получать сообщения с командами; если включён privacy mode, Telegram обычно всё равно доставляет команды, адресованные боту. Для обычных сообщений отключать privacy mode не требуется.

Кнопка в сообщении — URL-кнопка на Telegram Direct Mini App Link:
`https://t.me/BOT_USERNAME/APP_SHORT_NAME?startapp=BATCH_UUID`

## 2. Создать базу Neon

1. Создайте PostgreSQL проект в Neon (можно через Vercel Marketplace).
2. Скопируйте pooled или direct connection string в `DATABASE_URL`.
3. Приложение автоматически создаёт таблицы при первом запросе. SQL-схема также лежит в `sql/schema.sql` и может быть применена вручную.

## 3. Настроить администраторов

Отредактируйте `admins.json`:

```json
{
  "admins": [123456789, 987654321]
}
```

Либо задайте переменную `ADMIN_IDS=123456789,987654321` в Vercel. Числа — Telegram user ID, не username. Команды `/queue`, `/queues`, `/shuffle` доступны только этим пользователям.

## 4. Переменные Vercel

Добавьте в Project → Settings → Environment Variables:

| Переменная | Значение |
|---|---|
| `BOT_TOKEN` | Токен от BotFather |
| `BOT_USERNAME` | Username бота без `@` |
| `MINI_APP_SHORT_NAME` | Short name Mini App из BotFather |
| `DATABASE_URL` | PostgreSQL connection string Neon |
| `WEBHOOK_SECRET` | Случайная строка для проверки webhook |
| `CRON_SECRET` | Случайная строка для защиты cron |
| `ADMIN_IDS` | Необязательно; ID через запятую |

Сгенерировать секреты можно командой `python -c "import secrets; print(secrets.token_urlsafe(32))"`.

## 5. Развернуть на Vercel

1. Распакуйте архив.
2. Загрузите проект в GitHub.
3. Импортируйте репозиторий в Vercel.
4. Добавьте переменные окружения.
5. Выполните Deploy.
6. Проверьте `https://ВАШ-ДОМЕН/api/health` — ожидается `{"ok":true}`.

Vercel Cron в `vercel.json` запускает `/api/cron` каждую минуту. На некоторых тарифах частота Cron ограничена; проверьте доступность расписания `* * * * *` для вашего тарифа. Для точного срабатывания по секундам используйте внешний scheduler (например, QStash).

## 6. Установить webhook

После успешного Deploy выполните (подставьте реальные значения):

```bash
curl -X POST "https://api.telegram.org/bot${BOT_TOKEN}/setWebhook" \
  -d "url=https://ВАШ-ДОМЕН/api/webhook" \
  -d "secret_token=${WEBHOOK_SECRET}" \
  -d "allowed_updates=[\"message\"]"
```

Проверить:

```bash
curl "https://api.telegram.org/bot${BOT_TOKEN}/getWebhookInfo"
```

Не публикуйте токен бота и секреты в GitHub.

## 7. Использование

Примеры команд:

```text
/queue
/queue "Лабораторная работа" 30s
/queues "Математика" "Физика" "История"
/queues "Математика" "Физика" 10m 1
/shuffle
/shuffle "Физика"
```

В `/queues` последний аргумент `0` или `1` распознаётся как флаг, предпоследний интервал — как задержка. Если аргументы не указаны, используются `5m` и `0`.

## Текущие ограничения и эксплуатационные замечания

- Telegram не предоставляет универсальной команды `@everyone` для групп. Бот отправляет отдельное объявление в группу, но фактическое push-уведомление зависит от настроек уведомлений участников. Упоминание всех участников возможно только при наличии списка их Telegram ID и генерации индивидуальных mention-ссылок; Telegram не позволяет боту получить список всех участников группы.
- Cron раз в минуту означает задержку автоматического заполнения первой тройки до примерно 60 секунд после трёхминутного срока. Для точности до секунды нужен внешний планировщик.
- Mini App проверяет подпись `initData` на сервере и не доверяет переданному с клиента Telegram ID.
- Данная сборка — deployable starter, но перед массовым использованием рекомендуется провести end-to-end проверку в тестовой группе: webhook, Direct Mini App Link на iOS/Android/Desktop, Neon connection pooling и тарифные ограничения Vercel Cron.
- Для production hardening следующей итерацией следует добавить идемпотентность Telegram update, структурированные логи/алерты, миграции Alembic и полноценные интеграционные тесты на конкурентную запись.

## Тесты

Локально:

```bash
python -m pip install -r requirements.txt
python -m pip install pytest
pytest -q
```

Тесты helper-функций не требуют активного подключения к PostgreSQL.
