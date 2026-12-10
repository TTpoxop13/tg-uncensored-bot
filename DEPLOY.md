# Автономная работа 24/7

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/TTpoxop13/tg-uncensored-bot)

BotFather выдаёт только токен — сам бот там не живёт. Чтобы он работал без твоего ПК,
процесс нужно поставить на хостинг, а модель — на внешний API: локальный Ollama
недоступен, когда компьютер выключен.

Схема одна для всех вариантов:

```
Telegram  ->  контейнер с ботом на хостинге  ->  OpenAI-совместимый API (Pollinations, VseGPT и т.п.)
```

Что нужно:

1. Токен бота у `@BotFather` — обязателен.
2. LLM-бэкенд. По умолчанию в проекте — бесплатный Pollinations:
   `https://text.pollinations.ai/openai`, модель `openai-fast`, `LLM_API_KEY=-`.
   Ключ не нужен, но анонимный тариф ограничен: 1 запрос в 45 секунд на IP и
   16 000 символов на промпт + историю + запрос. Для стабильной работы возьми
   бесплатный ключ на `https://enter.pollinations.ai/` и впиши его в `LLM_API_KEY`.
3. Если нужна uncensored-модель без модерации провайдера — VseGPT
   (`https://api.vsegpt.ru/v1`, оплата картой, abliterated-модели) или локальные
   веса на своём сервере. У бесплатных облачных моделей модерация провайдера
   остаётся; приложение своих фильтров не добавляет.
4. Точный ID модели из каталога провайдера. На VseGPT каталог:
   `https://vsegpt.ru/Docs/Models`. Наличие и цены меняются, проверяй каталог.

Дальше выбери один вариант.

| Вариант | Сложность | Цена, ориентир | Когда лучше |
|---|---|---|---|
| Render Blueprint | низкая, всё в браузере | free: $0 (750 ч/мес) | не хочешь трогать сервер |
| Railway | низкая | от ~$5/мес | удобные логи и деплой из GitHub |
| VPS + Docker | средняя | ~$3–5/мес | дешевле всего, полный контроль |

Цены и тарифы меняются — сверься с сайтом провайдера. Free-план Render засыпает
после 15 минут без входящего HTTP-трафика, а Telegram-бот общается с Telegram
исходящими запросами. Поэтому в боте есть self-ping: он раз в 10 минут дёргает
свой публичный `/healthz` через `RENDER_EXTERNAL_URL`, и Render видит входящий
запрос. Это расходует почти все 750 бесплатных часов в месяц (в месяце 744 ч),
так что второй free-сервис в том же workspace уже не поместится. Если Render
поменяет правила — внешний пингер (UptimeRobot) или план Starter.

---

## Вариант 1. Render Blueprint (браузер, без CLI)

1. Залей папку проекта в репозиторий GitHub. `.env` туда не коммить — в
   репозитории есть только `.env.example` и `.env.cloud.example`. Free-план
   Render не клонирует приватный репозиторий без GitHub App, поэтому проще
   публичный (секретов в нём нет).
2. Для бесплатного Pollinations ключ не нужен: в `render.yaml` уже стоят
   `LLM_BASE_URL`, `LLM_MODEL=openai-fast` и `LLM_API_KEY=-`. Для VseGPT
   поменяй эти три значения и добавь ключ.
3. Зайди на dashboard.render.com → **New +** → **Blueprint** → подключи GitHub →
   выбери репозиторий. Render прочитает `render.yaml`.
4. Render попросит значения секретов:
   - `TELEGRAM_BOT_TOKEN` — токен BotFather;
   - `ALLOWED_USER_IDS` — пока оставь пустым, впишешь после `/id`.
5. Нажми Apply/Deploy. Дождись в логах строк `Бот @username запущен` и
   `Системный промпт: ...`.
6. Открой бота в Telegram, отправь `/id`, получи свой user ID.
7. Вернись в Render → Environment → `ALLOWED_USER_IDS` = твой ID → Save.
   Сервис перезапустится. Теперь бот отвечает только тебе.

Промпт `prompt_chat.md` лежит в образе (Dockerfile копирует его), поэтому
Blueprint работает без secret file. Если хочешь полный `AGENTS.md`, загрузи
его на Render как secret file и поставь `SYSTEM_PROMPT_FILE=/etc/secrets/<имя>`
и `SYSTEM_PROMPT_FILE_B64=1` (файл в base64). Полный промпт 22.6k символов
не влезает в бесплатный лимит Pollinations 16k — для него нужен провайдер
без такого лимита (VseGPT/OpenRouter).

Render сам передаёт `PORT`; бот поднимает на нём `/healthz`, поэтому health-check
проходит. В `render.yaml` стоит `plan: free`, а бот пингует себя, чтобы инстанс
не засыпал (см. выше). История SQLite на free-плане эфемерная: переживает
перезапуск процесса, но не передеплой. Для постоянной истории — платный диск
Render или VPS с volume.

Обновление кода: `git push` в репозиторий, Render пересоберёт сам.

---

## Вариант 2. Railway

1. Залей проект в GitHub (или поставь Railway CLI и деплой из папки).
2. railway.app → **New Project** → **Deploy from GitHub repo** → выбери репозиторий.
   Railway сам найдёт `Dockerfile`.
3. В **Variables** добавь:
   - `TELEGRAM_BOT_TOKEN`
   - `LLM_BASE_URL` = `https://text.pollinations.ai/openai`
   - `LLM_API_KEY` = `-` (без ключа) или ключ Pollinations
   - `LLM_MODEL` = `openai-fast`
   - `SYSTEM_PROMPT_FILE` = `prompt_chat.md`
   - `HISTORY_MESSAGES` = `8`, `HISTORY_CHARS` = `5000`
   - `ALLOWED_USER_IDS` = пусто на первый запуск
   Для VseGPT/OpenRouter поменяй URL, ключ и модель.
4. Deploy. В логах должно быть `Бот @username запущен`.
5. `/id` в Telegram → добавь ID в `ALLOWED_USER_IDS` → перезапуск.

История чатов в SQLite живёт в контейнере и теряется при передеплое. Если нужна
постоянная — добавь Volume с mount path `/app/data` (это платная функция Railway).

---

## Вариант 3. VPS + Docker (самый дешёвый)

Подойдёт любой Ubuntu 22.04/24.04 с 1 ГБ RAM: бот почти не ест ресурсы, вся
нагрузка на LLM-провайдере.

```bash
# на сервере
curl -fsSL https://get.docker.com | sh

# загрузи папку проекта, например со своего ПК:
# scp -r tg-uncensored-bot user@SERVER_IP:/opt/
cd /opt/tg-uncensored-bot

cp .env.cloud.example .env
nano .env        # токен, ключ API, ID модели

docker compose up -d --build
docker compose logs -f
```

Проверка:

```bash
curl http://127.0.0.1:8080/healthz     # {"status": "ok"}
```

Порт 8080 наружу открывать не нужно: бот сам ходит в Telegram и к LLM API,
входящие соединения ему не требуются. Файрвол можно оставить закрытым.

Обновление:

```bash
git pull
docker compose up -d --build
```

История хранится в named volume `bot_data` и переживает перезапуск и пересборку.
`docker compose down -v` удалит её вместе с volume.

---

## Переменные для облака

| Переменная | Значение |
|---|---|
| `TELEGRAM_BOT_TOKEN` | токен BotFather |
| `LLM_BASE_URL` | `https://text.pollinations.ai/openai` (free) или `https://api.vsegpt.ru/v1` |
| `LLM_API_KEY` | `-` = не отправлять Authorization (Pollinations без ключа); иначе ключ провайдера |
| `LLM_MODEL` | `openai-fast` для Pollinations; точный ID для другого провайдера |
| `ALLOWED_USER_IDS` | твой user ID (узнать: `/id`), можно несколько через запятую |
| `DB_PATH` | `/app/data/bot.sqlite3` в контейнере |
| `HEALTH_PORT` / `PORT` | Render задаёт сам; в compose задан `8080` |
| `SYSTEM_PROMPT` | необязательно, пусто = встроенный |
| `SYSTEM_PROMPT_FILE` | `prompt_chat.md` (в образе) или `/etc/secrets/agents.b64` (secret file); приоритет выше `SYSTEM_PROMPT` |
| `SYSTEM_PROMPT_FILE_B64` | `1`, если файл содержит base64 от UTF-8 текста |
| `HISTORY_MESSAGES`, `HISTORY_CHARS` | для Pollinations держи `8` / `5000`, иначе 16k-лимит |
| `MAX_TOKENS`, `TEMPERATURE`, `STREAM` | по желанию |
| `LLM_SMOKE_TEST` | `1` = при старте один пробный запрос к LLM с записью результата в лог; после проверки верни `0` |

API-ключ и токен храни только в секретах хостинга. Не коммить `.env`.

---

## Диагностика

- **`Telegram отклонил токен`** — токен с пробелом/кавычками или отозван в BotFather.
- **`HTTP 401`** от LLM — неверный `LLM_API_KEY`; для Pollinations без ключа поставь `-`.
- **`HTTP 402` / `FREE_LIMIT`** — бесплатный лимит Pollinations: 1 запрос в 45 секунд
  на IP. Подожди или возьми бесплатный ключ.
- **`HTTP 413` / `PAYLOAD_TOO_LARGE`** — промпт + история + запрос длиннее 16 000
  символов. Сократи историю (`HISTORY_CHARS`) или подключи ключ Pollinations.
- **`HTTP 402`** — закончились кредиты платного провайдера.
- **`HTTP 404 model not found`** — `LLM_MODEL` не совпадает с ID в каталоге.
- **`409 Conflict` в логах** — запущено два экземпляра бота с одним токеном.
  Оставь один репозиторий/сервис, второй останови.
- **Render free: бот молчит** — проверь в логах строку `Keep-alive: ...`; если её
  нет, не задан `RENDER_EXTERNAL_URL` (задай `KEEPALIVE_URL` вручную). Если
  self-ping не помогает — внешний пингер на `/healthz` каждые 10 минут, план
  Starter или другой хостинг. Ещё вариант: исчерпаны 750 free-часов в месяц.
- **Бот отвечает, но пусто** — модель не поддерживает выбранный режим; проверь
  `STREAM=true/false` и лог ответа бэкенда.
- **История исчезла после деплоя** — SQLite был на эфемерном диске. Добавь volume
  на `/app/data` (Railway/Fly/VPS) или диск (Render, платно).

## Что проверить после первого деплоя

1. `/start` отвечает.
2. `/id` возвращает твой user ID.
3. Обычный вопрос приходит потоком и сохраняется в контексте.
4. В логах хостинга нет ошибок LLM.
5. После перезапуска сервиса бот снова отвечает (проверка автоперезапуска).
