# TG Uncensored Bot

Telegram-бот с потоковым выводом ответов от любой LLM через OpenAI-совместимый API.
История на чат, свой системный промпт, смена модели и температуры прямо из Telegram.
Приложение ничего не фильтрует и не вставляет отказов: что ответит модель — то и уйдёт в чат.

«Без ограничений по морали» здесь обеспечивается не обходом чужого API, а тем, какая модель
подключена. С локальными весами (Ollama / llama.cpp / LM Studio) фильтров нет вообще.
У облачного провайдера действуют его правила и модерация — выбирай uncensored-модель,
но чужие ограничения приложение снять не может.

**Нужна работа 24/7 без твоего ПК?** Смотри [DEPLOY.md](DEPLOY.md): Render, Railway
или VPS + Docker. В облаке локальный Ollama недоступен, поэтому там нужен внешний
OpenAI-совместимый API. По умолчанию проект настроен на бесплатный Pollinations
(`openai-fast`, без ключа), а для uncensored-моделей — VseGPT или локальные веса.
На free-плане Render бот пингует свой `/healthz`, чтобы инстанс не засыпал.

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/TTpoxop13/tg-uncensored-bot)

## Что внутри

| Файл | Назначение |
|---|---|
| `bot.py` | aiogram 3, хендлеры, стриминг в сообщения, белый список |
| `llm.py` | клиент `/v1/chat/completions` с SSE-стримингом, без SDK |
| `storage.py` | SQLite: история чатов и настройки на чат |
| `config.py` | чтение `.env`, значения по умолчанию |
| `prompt_chat.md` | сокращённая версия `AGENTS.md` (~8.4k символов) под бесплатный лимит 16k |
| `health.py` | HTTP `/healthz` и self-ping для free-планов |
| `selftest.py` | офлайн-проверки: БД, нарезка сообщений, SSE, health |
| `Dockerfile`, `docker-compose.yml` | запуск на VPS и PaaS |
| `render.yaml` | Blueprint для Render |
| `DEPLOY.md` | пошаговый деплой без локального ПК |

## Быстрый старт

### 1. Зависимости

```powershell
cd tg-uncensored-bot
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Либо просто запустить `run.bat` — он сам создаст venv при первом старте.

### 2. Токен бота

1. В Telegram: `@BotFather` → `/newbot` → имя → username.
2. Скопировать `.env.example` в `.env`.
3. Вписать токен в `TELEGRAM_BOT_TOKEN`.

```powershell
Copy-Item .env.example .env
notepad .env
```

### 3. Локальная модель (Ollama)

1. Установить Ollama: https://ollama.com/download (Windows-инсталлятор).
2. Скачать uncensored-модель:

```powershell
ollama pull dolphin3:8b
ollama run dolphin3:8b "test"
```

`dolphin3:8b` — Dolphin 3.0 на базе Llama 3.1 8B, ~5 ГБ в Q4, без встроенной цензуры.
Если тег в библиотеке переехал — открой https://ollama.com/library и возьми любой
uncensored/abliterated вариант, затем укажи его имя в `LLM_MODEL`.

Ориентиры по железу: 8B Q4 — примерно 8 ГБ VRAM (или 16 ГБ RAM на CPU, медленно);
7B Q4 — от 6 ГБ VRAM. Точный тег и квант выбирай под свою видеокарту.

Ollama поднимает OpenAI-совместимый API на `http://127.0.0.1:11434/v1` — это и есть
значение `LLM_BASE_URL` по умолчанию.

Контекст: у Ollama по умолчанию может быть 4k токенов, а бот шлёт до `HISTORY_CHARS`
символов истории. Если модель «забывает» начало диалога — подними контекст:

```powershell
setx OLLAMA_CONTEXT_LENGTH 8192
```

и перезапусти Ollama (выйти из трея → запустить заново).

### 4. Запуск

```powershell
.venv\Scripts\python.exe bot.py
```

В логе должно появиться `Бот @username запущен`. Пиши боту в Telegram.

## Другие бэкенды

Бот работает с любым сервером, который отвечает в формате OpenAI chat completions:

- **LM Studio**: включить Local Server, `LLM_BASE_URL=http://127.0.0.1:1234/v1`,
  `LLM_MODEL` — идентификатор модели из LM Studio.
- **llama.cpp**: `llama-server -m model.gguf --port 8080`,
  `LLM_BASE_URL=http://127.0.0.1:8080/v1`.
- **vLLM / TGI / прокси**: свой URL и ключ.

Для llama.cpp и LM Studio ключ обычно не нужен, но поле `LLM_API_KEY` можно оставить пустым.

### Бесплатный Pollinations (без ключа)

```
LLM_BASE_URL=https://text.pollinations.ai/openai
LLM_MODEL=openai-fast
LLM_API_KEY=-
SYSTEM_PROMPT_FILE=prompt_chat.md
HISTORY_MESSAGES=8
HISTORY_CHARS=5000
```

`LLM_API_KEY=-` — это сигнал клиенту не отправлять заголовок `Authorization`.
Анонимный тариф: 1 запрос в 45 секунд на IP и до 16 000 символов на все
сообщения (промпт + история + запрос). Стриминг SSE работает. Бесплатный ключ
на `https://enter.pollinations.ai/` снимает лимит длины и повышает частоту.
Модель `openai-fast` — GPT-класса с модерацией провайдера; приложение своих
фильтров не добавляет, но и чужие не обходит. Для полностью uncensored нужны
локальные веса или платная abliterated-модель.

## Команды в Telegram

| Команда | Действие |
|---|---|
| `/start`, `/help` | справка |
| `/reset` | очистить историю этого чата |
| `/system` | показать текущий системный промпт |
| `/system <текст>` | задать свой промпт для чата |
| `/system reset` | вернуть промпт по умолчанию |
| `/model` | показать модель |
| `/model <имя>` | сменить модель для чата |
| `/temp` | показать температуру |
| `/temp 0.9` | задать температуру (0..2) |
| `/id` | показать твой user ID и chat ID |

Обычный текст — запрос к модели. Ответ редактируется на месте по мере генерации;
длинные ответы автоматически продолжаются в следующих сообщениях.

## Настройки `.env`

| Переменная | По умолчанию | Смысл |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | — | токен BotFather, обязателен |
| `LLM_BASE_URL` | `http://127.0.0.1:11434/v1` | корень OpenAI-совместимого API |
| `LLM_API_KEY` | `ollama` | Bearer-токен; `-` = не отправлять заголовок (Pollinations без ключа) |
| `LLM_MODEL` | `dolphin3:8b` | модель по умолчанию |
| `SYSTEM_PROMPT` | встроенный | пусто = промпт из `config.py` |
| `SYSTEM_PROMPT_FILE` | — | путь к файлу с промптом; приоритет выше `SYSTEM_PROMPT` |
| `SYSTEM_PROMPT_FILE_B64` | `0` | `1`, если файл содержит base64 от UTF-8 текста |
| `TEMPERATURE` | `0.8` | температура по умолчанию |
| `TOP_P` | `0.95` | top_p |
| `MAX_TOKENS` | `2048` | лимит ответа, 0 = не передавать |
| `HISTORY_MESSAGES` | `40` | сколько последних сообщений слать (для Pollinations: `8`) |
| `HISTORY_CHARS` | `24000` | суммарный лимит символов истории (для Pollinations: `5000`) |
| `ALLOWED_USER_IDS` | пусто | белый список ID; пусто = доступ всем |
| `DB_PATH` | `data/bot.sqlite3` | файл SQLite |
| `STREAM` | `true` | потоковый вывод; `false` = одним куском |
| `REQUEST_TIMEOUT` | `600` | таймаут чтения, секунды |
| `LLM_SMOKE_TEST` | `0` | `1` = один пробный запрос к LLM при старте (диагностика) |
| `HEALTH_PORT` / `PORT` | `0` | порт `/healthz`; `0` = выключено, Render задаёт `PORT` сам |

**Белый список.** Публичный бот с локальной моделью — это бесплатный генератор текста
для всех, кто его найдёт. На хостинге — ещё и расход твоего API-ключа. Отправь боту
`/id` и впиши полученный ID в `ALLOWED_USER_IDS`, например
`ALLOWED_USER_IDS=123456789,987654321`.

## Проверки без Telegram

```powershell
.venv\Scripts\python.exe selftest.py
```

Проверяет SQLite (история, лимиты, настройки), нарезку длинных сообщений, SSE-парсер,
обработку HTTP-ошибок и health-сервер. Сеть и токен не нужны.

Быстрая проверка, что бэкенд жив и модель загружена:

```powershell
ollama list
```

## Диагностика

- **`⚠️ Бэкенд недоступен: Нет связи...`** — Ollama не запущен или неверный `LLM_BASE_URL`.
  Проверь `ollama list` и что в трее висит Ollama.
- **`HTTP 404 ... model not found`** — имя в `LLM_MODEL` не совпадает с загруженным.
  Возьми точное имя из `ollama list` (например, `dolphin3:8b`).
- **Ответ обрывается на полуслове** — сработал `MAX_TOKENS` или контекст Ollama.
  Подними `MAX_TOKENS` / `OLLAMA_CONTEXT_LENGTH`.
- **Модель игнорирует старую историю** — превышен контекст. Уменьши `HISTORY_CHARS`
  или подними контекст бэкенда.
- **`Telegram отклонил токен`** — токен с лишними пробелами/кавычками либо отозван
  через BotFather.
- **`Долгие ответы`** — правки сообщений идут не чаще раза в 1.3 с; при флуд-лимите
  бот ждёт `retry_after` и продолжает.
- **`402 FREE_LIMIT`** — бесплатный Pollinations: 1 запрос в 45 секунд на IP.
  Подожди или возьми бесплатный ключ на `https://enter.pollinations.ai/`.
- **`413 PAYLOAD_TOO_LARGE`** — промпт + история + запрос длиннее 16 000 символов.
  Уменьши `HISTORY_CHARS`/`HISTORY_MESSAGES` или подключи ключ Pollinations.

## Ограничения

- Понимает только текст (фото/файлы/голос не обрабатываются).
- Один запрос на чат одновременно, остальные ждут в очереди.
- История хранится в SQLite в открытом виде — не отправляй туда секреты, если диск
  не под твоим контролем.
- Стриминг зависит от бэкенда: если сервер не умеет SSE, поставь `STREAM=false`.
- Для работы без твоего ПК нужен хостинг и внешний LLM API: см. [DEPLOY.md](DEPLOY.md).
