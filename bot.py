from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
from contextlib import suppress
from typing import Any

from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramRetryAfter,
    TelegramUnauthorizedError,
)
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, TelegramObject

from config import Config
from health import keepalive_loop, start_health_server
from llm import LLMClient, LLMError
from storage import Storage

log = logging.getLogger("tg-bot")
router = Router()

PLACEHOLDER = "⏳"
EDIT_INTERVAL = 1.3  # секунд между правками одного сообщения, чтобы не ловить flood
SEGMENT_LIMIT = 4000  # запас до лимита Telegram в 4096 символов
MODEL_RE = re.compile(r"^[A-Za-z0-9._:/@+-]{1,120}$")


class AccessMiddleware(BaseMiddleware):
    """Белый список user ID. Пустой список — доступ открыт всем."""

    def __init__(self, allowed: set[int]) -> None:
        self.allowed = allowed

    async def __call__(self, handler, event: TelegramObject, data: dict[str, Any]):
        if self.allowed:
            user = getattr(event, "from_user", None)
            if user is None or user.id not in self.allowed:
                if isinstance(event, Message):
                    uid = user.id if user else "неизвестен"
                    await event.answer(
                        f"⛔ Доступ только для владельца.\nТвой user ID: {uid}"
                    )
                return None
        return await handler(event, data)


def friendly_llm_error(exc: LLMError) -> str:
    raw = str(exc)
    if "402" in raw and "FREE_LIMIT" in raw:
        return (
            "⏳ Бесплатный лимит Pollinations: один запрос в 45 секунд. "
            "Подожди немного и повтори."
        )
    if "413" in raw:
        return (
            "⚠️ Слишком длинный запрос: бесплатный лимит 16 000 символов "
            "(промпт + история + сообщение). Сократи текст или подключи "
            "API-ключ Pollinations."
        )
    return f"⚠️ Бэкенд недоступен: {raw}"


def split_point(text: str, limit: int) -> int:
    """Ищет место разреза ближе к limit: перевод строки, затем пробел."""
    cut = text.rfind("\n", 0, limit)
    if cut < limit // 2:
        cut = text.rfind(" ", 0, limit)
    if cut < limit // 2:
        cut = limit
    return cut


class LiveReply:
    """Постепенно выводит поток токенов в сообщения Telegram.

    Держит инвариант: _active — текст текущего сообщения, _message — оно само.
    При переполнении сегмента сообщение «запечатывается» и открывается новое.
    """

    def __init__(self, bot: Bot, source: Message) -> None:
        self.bot = bot
        self.chat_id = source.chat.id
        self.source = source
        self._message: Message | None = None
        self._active = ""
        self._full = ""
        self._last_edit = 0.0

    async def start(self) -> None:
        await self._ensure_message()

    async def _ensure_message(self) -> None:
        if self._message is not None:
            return
        text = self._active[:SEGMENT_LIMIT] or PLACEHOLDER
        self._message = await self.bot.send_message(
            self.chat_id, text, reply_to_message_id=self.source.message_id
        )
        self._last_edit = time.monotonic()

    async def _edit(self, text: str) -> None:
        if self._message is None:
            return
        text = text[:SEGMENT_LIMIT] or PLACEHOLDER
        try:
            await self.bot.edit_message_text(
                chat_id=self.chat_id,
                message_id=self._message.message_id,
                text=text,
            )
        except TelegramRetryAfter as exc:
            await asyncio.sleep(exc.retry_after + 1)
            with suppress(TelegramBadRequest, TelegramRetryAfter):
                await self.bot.edit_message_text(
                    chat_id=self.chat_id,
                    message_id=self._message.message_id,
                    text=text,
                )
        except TelegramBadRequest:
            # "message is not modified" и прочие не критичны для стрима
            pass
        self._last_edit = time.monotonic()

    async def feed(self, delta: str) -> None:
        self._full += delta
        self._active += delta

        while len(self._active) > SEGMENT_LIMIT:
            cut = split_point(self._active, SEGMENT_LIMIT)
            head, self._active = self._active[:cut], self._active[cut:]
            await self._ensure_message()
            await self._edit(head)
            self._message = None  # сегмент запечатан
            if self._active:
                await self._ensure_message()

        if self._active and time.monotonic() - self._last_edit >= EDIT_INTERVAL:
            await self._edit(self._active)

    async def finish(self) -> str:
        if not self._full.strip():
            await self._ensure_message()
            await self._edit("⚠️ Модель вернула пустой ответ.")
            return ""
        if self._active:
            await self._ensure_message()
            await self._edit(self._active)
        return self._full

    async def fail(self, text: str) -> None:
        if not self._full.strip():
            await self._ensure_message()
            await self._edit(text)
        else:
            await self.bot.send_message(
                self.chat_id, text, reply_to_message_id=self.source.message_id
            )


@router.message(CommandStart())
async def cmd_start(message: Message, cfg: Config) -> None:
    await message.answer(
        "Привет. Я Telegram-обёртка над LLM через OpenAI-совместимый API.\n\n"
        "Просто пиши запрос — ответ придёт потоком.\n\n"
        "Команды:\n"
        "/reset — очистить контекст этого чата\n"
        "/system — показать или задать системный промпт\n"
        "/model — показать или сменить модель\n"
        "/temp — показать или задать температуру\n"
        "/id — показать твой user ID\n\n"
        f"Модель по умолчанию: {cfg.llm_model}"
    )


@router.message(Command("help"))
async def cmd_help(message: Message, cfg: Config) -> None:
    await cmd_start(message, cfg)


@router.message(Command("reset"))
async def cmd_reset(message: Message, storage: Storage) -> None:
    storage.clear_history(message.chat.id)
    await message.answer("🧹 Контекст этого чата очищен.")


@router.message(Command("id"))
async def cmd_id(message: Message) -> None:
    user_id = message.from_user.id if message.from_user else "неизвестен"
    await message.answer(f"Твой user ID: {user_id}\nChat ID: {message.chat.id}")


@router.message(Command("system"))
async def cmd_system(message: Message, cfg: Config, storage: Storage) -> None:
    raw = (message.text or "").partition(" ")[2].strip()
    settings = storage.get_settings(message.chat.id)

    if not raw:
        custom = settings.system_prompt is not None
        prompt = settings.system_prompt if custom else cfg.system_prompt
        source = "свой" if custom else "по умолчанию"
        await message.answer(
            f"Системный промпт ({source}):\n\n{prompt[:3500]}\n\n"
            "Задать: /system <текст>\nСбросить: /system reset"
        )
        return

    if raw.lower() == "reset":
        storage.set_setting(message.chat.id, "system_prompt", None)
        await message.answer("Системный промпт сброшен на значение по умолчанию.")
        return

    if len(raw) > 3000:
        await message.answer("⚠️ Слишком длинный промпт, максимум 3000 символов.")
        return

    storage.set_setting(message.chat.id, "system_prompt", raw)
    await message.answer("✅ Системный промпт обновлён для этого чата.")


@router.message(Command("model"))
async def cmd_model(message: Message, cfg: Config, storage: Storage) -> None:
    raw = (message.text or "").partition(" ")[2].strip()
    settings = storage.get_settings(message.chat.id)

    if not raw:
        current = settings.model or cfg.llm_model
        source = "свой" if settings.model else "по умолчанию"
        await message.answer(
            f"Модель ({source}): {current}\n\n"
            "Сменить: /model <имя>\nСбросить: /model reset"
        )
        return

    if raw.lower() == "reset":
        storage.set_setting(message.chat.id, "model", None)
        await message.answer(f"Модель сброшена на значение по умолчанию: {cfg.llm_model}")
        return

    if not MODEL_RE.match(raw):
        await message.answer(
            "⚠️ Недопустимое имя модели. Разрешены латиница, цифры и символы . _ : / @ + -\n"
            "Пример: /model dolphin3:8b"
        )
        return

    storage.set_setting(message.chat.id, "model", raw)
    await message.answer(f"✅ Модель для этого чата: {raw}")


@router.message(Command("temp"))
async def cmd_temp(message: Message, cfg: Config, storage: Storage) -> None:
    raw = (message.text or "").partition(" ")[2].strip()
    settings = storage.get_settings(message.chat.id)

    if not raw:
        current = settings.temperature if settings.temperature is not None else cfg.temperature
        source = "свой" if settings.temperature is not None else "по умолчанию"
        await message.answer(
            f"Температура ({source}): {current}\n\n"
            "Задать: /temp 0.9 (диапазон 0..2)\nСбросить: /temp reset"
        )
        return

    if raw.lower() == "reset":
        storage.set_setting(message.chat.id, "temperature", None)
        await message.answer(f"Температура сброшена на значение по умолчанию: {cfg.temperature}")
        return

    try:
        value = float(raw.replace(",", "."))
    except ValueError:
        await message.answer("⚠️ Нужно число от 0 до 2, например /temp 0.7")
        return

    if not 0.0 <= value <= 2.0:
        await message.answer("⚠️ Температура должна быть в диапазоне 0..2.")
        return

    storage.set_setting(message.chat.id, "temperature", value)
    await message.answer(f"✅ Температура для этого чата: {value}")


@router.message(F.text)
async def on_text(
    message: Message,
    bot: Bot,
    cfg: Config,
    storage: Storage,
    llm: LLMClient,
    chat_locks: dict[int, asyncio.Lock],
) -> None:
    text = (message.text or "").strip()
    if not text:
        return

    chat_id = message.chat.id
    lock = chat_locks.setdefault(chat_id, asyncio.Lock())

    async with lock:
        settings = storage.get_settings(chat_id)
        model = settings.model or cfg.llm_model
        system_prompt = (
            settings.system_prompt
            if settings.system_prompt is not None
            else cfg.system_prompt
        )
        temperature = (
            settings.temperature
            if settings.temperature is not None
            else cfg.temperature
        )

        history = storage.context(chat_id, cfg.history_messages, cfg.history_chars)
        messages = [{"role": "system", "content": system_prompt}]
        messages += [{"role": item.role, "content": item.content} for item in history]
        messages.append({"role": "user", "content": text})

        log.info(
            "Запрос: chat=%s model=%s history=%d prompt_chars=%d",
            chat_id,
            model,
            len(history),
            len(text),
        )

        live = LiveReply(bot, message)
        await live.start()

        async def generate(msgs: list[dict[str, str]]) -> None:
            if cfg.stream:
                async for delta in llm.stream_chat(
                    msgs,
                    model=model,
                    temperature=temperature,
                    top_p=cfg.top_p,
                    max_tokens=cfg.max_tokens,
                ):
                    await live.feed(delta)
            else:
                answer_text = await llm.chat(
                    msgs,
                    model=model,
                    temperature=temperature,
                    top_p=cfg.top_p,
                    max_tokens=cfg.max_tokens,
                )
                await live.feed(answer_text)

        try:
            await bot.send_chat_action(chat_id, "typing")
            try:
                await generate(messages)
            except LLMError as exc:
                if "413" not in str(exc) or len(messages) <= 2:
                    raise
                log.warning("LLM 413: повторяю без истории")
                await generate([messages[0], messages[-1]])
        except asyncio.CancelledError:
            raise
        except LLMError as exc:
            log.warning("LLM error: %s", exc)
            await live.fail(friendly_llm_error(exc))
            return
        except Exception:
            log.exception("Неожиданная ошибка генерации")
            await live.fail("⚠️ Внутренняя ошибка, подробности в логе.")
            return

        answer = await live.finish()
        if answer.strip():
            storage.add_message(chat_id, "user", text)
            storage.add_message(chat_id, "assistant", answer)
            log.info("Ответ: chat=%s chars=%d", chat_id, len(answer))


@router.message()
async def on_other(message: Message) -> None:
    await message.answer("Пока понимаю только текст.")


async def main() -> None:
    cfg = Config.load()
    storage = Storage(cfg.db_path)
    storage.init()
    llm = LLMClient(cfg.llm_base_url, cfg.llm_api_key, cfg.request_timeout)
    bot = Bot(cfg.token)
    dispatcher = Dispatcher()
    router.message.middleware(AccessMiddleware(set(cfg.allowed_user_ids)))
    dispatcher.include_router(router)
    health_runner = None
    keepalive_task: asyncio.Task[None] | None = None

    try:
        if cfg.health_port:
            health_runner = await start_health_server(cfg.health_port)

        if cfg.keepalive_url:
            if not cfg.health_port:
                log.warning(
                    "KEEPALIVE_URL задан, но health-сервер выключен: пинг не запускаю."
                )
            else:
                keepalive_task = asyncio.create_task(
                    keepalive_loop(cfg.keepalive_url, cfg.keepalive_interval),
                    name="keepalive",
                )
                log.info(
                    "Keep-alive: %s/healthz каждые %.0f с",
                    cfg.keepalive_url,
                    cfg.keepalive_interval,
                )

        try:
            me = await bot.get_me()
        except TelegramUnauthorizedError:
            log.error("Telegram отклонил токен. Проверь TELEGRAM_BOT_TOKEN.")
            return

        if cfg.smoke_test:
            try:
                probe = await llm.chat(
                    [
                        {"role": "system", "content": cfg.system_prompt},
                        {"role": "user", "content": "Ответь одним словом: ок"},
                    ],
                    model=cfg.llm_model,
                    temperature=0.0,
                    top_p=1.0,
                    max_tokens=16,
                )
                log.info(
                    "LLM smoke test: OK (%d chars): %s",
                    len(probe),
                    probe[:80].replace("\n", " "),
                )
            except Exception as exc:
                log.error("LLM smoke test FAILED: %s", exc)

        await bot.delete_webhook(drop_pending_updates=False)
        prompt_digest = hashlib.sha256(cfg.system_prompt.encode("utf-8")).hexdigest()[:12]
        log.info(
            "Бот @%s запущен. Модель: %s, база: %s, стрим: %s",
            me.username,
            cfg.llm_model,
            cfg.llm_base_url,
            cfg.stream,
        )
        log.info(
            "Системный промпт: %d символов, sha256:%s",
            len(cfg.system_prompt),
            prompt_digest,
        )
        await dispatcher.start_polling(
            bot, cfg=cfg, storage=storage, llm=llm, chat_locks={}
        )
    finally:
        if keepalive_task is not None:
            keepalive_task.cancel()
            with suppress(asyncio.CancelledError):
                await keepalive_task
        if health_runner is not None:
            await health_runner.cleanup()
        await llm.aclose()
        await bot.session.close()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
