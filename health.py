from __future__ import annotations

import logging

from aiohttp import web

log = logging.getLogger("health")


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
