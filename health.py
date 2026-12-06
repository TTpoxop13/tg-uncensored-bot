from __future__ import annotations

import asyncio
import logging

from aiohttp import ClientSession, ClientTimeout, web

log = logging.getLogger("health")

KEEPALIVE_PATH = "/healthz"


def keepalive_target(base_url: str) -> str:
    return base_url.rstrip("/") + KEEPALIVE_PATH


async def keepalive_loop(base_url: str, interval: float) -> None:
    """Пингует публичный /healthz, чтобы free-инстанс не считался простаивающим.

    Render усыпляет free-сервис после 15 минут без входящих HTTP-запросов.
    Опрос Telegram идёт исходящими, поэтому сам себя не будит.
    """

    target = keepalive_target(base_url)
    timeout = ClientTimeout(total=30.0)
    async with ClientSession(timeout=timeout) as session:
        while True:
            delay = interval
            try:
                async with session.get(target) as response:
                    log.debug("keepalive %s -> %s", target, response.status)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("keepalive %s: %s", target, exc)
                delay = min(interval, 60.0)
            await asyncio.sleep(delay)


async def start_health_server(port: int) -> web.AppRunner:
    """Минимальный HTTP-сервер для health-check хостингов (Render, Fly, k8s).

    Telegram-боту входящий порт не нужен, но часть платформ считает сервис
    живым только если он слушает PORT.
    """

    app = web.Application()

    async def healthz(request: web.Request) -> web.Response:
        return web.json_response({"status": "ok"})

    app.router.add_get("/", healthz)
    app.router.add_get("/healthz", healthz)

    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    log.info("Health-сервер слушает 0.0.0.0:%d", port)
    return runner
