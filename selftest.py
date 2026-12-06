import asyncio
import json
import tempfile
from contextlib import suppress
from pathlib import Path

import httpx

from bot import LiveReply, split_point
from health import keepalive_loop, keepalive_target, start_health_server
from llm import LLMClient
from storage import Storage


def test_storage() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        st = Storage(Path(tmp) / "t.sqlite3")
        st.init()
        for i in range(10):
            st.add_message(1, "user" if i % 2 == 0 else "assistant", f"msg{i}")

        ctx = st.context(1, limit=6, char_budget=10_000)
        assert [m.content for m in ctx] == [f"msg{i}" for i in range(4, 10)]

        ctx = st.context(1, limit=6, char_budget=5)
        assert [m.content for m in ctx] == ["msg9"]

        st.set_setting(1, "temperature", 0.5)
        st.set_setting(1, "model", "x")
        settings = st.get_settings(1)
        assert settings.temperature == 0.5 and settings.model == "x"

        st.set_setting(1, "system_prompt", None)
        assert st.get_settings(1).system_prompt is None

        st.clear_history(1)
        assert st.context(1, 10, 10_000) == []
    print("storage: ok")


def test_split() -> None:
    assert split_point("a" * 5000, 4000) == 4000
    spaced = "word " * 1000
    cut = split_point(spaced, 4000)
    assert 0 < cut <= 4000 and spaced[cut] == " "
    assert split_point("short", 4000) == 4000  # не должен резать короткий текст
    print("split: ok")


async def test_live_reply() -> None:
    class FakeMessage:
        def __init__(self, message_id: int, text: str) -> None:
            self.message_id = message_id
            self.text = text

    class FakeBot:
        def __init__(self) -> None:
            self.messages: dict[int, FakeMessage] = {}
            self._next_id = 1

        async def send_message(self, chat_id, text, reply_to_message_id=None):
            msg = FakeMessage(self._next_id, text)
            self.messages[self._next_id] = msg
            self._next_id += 1
            return msg

        async def edit_message_text(self, chat_id, message_id, text):
            self.messages[message_id].text = text

    class FakeSource:
        chat = type("Chat", (), {"id": 1})()
        message_id = 0

    bot = FakeBot()
    live = LiveReply(bot, FakeSource())  # type: ignore[arg-type]
    await live.start()

    text = "".join(f"строка {i:04d} " * 40 for i in range(20))
    for start in range(0, len(text), 7):
        await live.feed(text[start : start + 7])
    answer = await live.finish()

    assert answer == text
    joined = "".join(msg.text for _, msg in sorted(bot.messages.items()))
    assert joined == text, (len(joined), len(text))
    assert all(len(msg.text) <= 4096 for msg in bot.messages.values())
    assert len(bot.messages) >= 2
    print(f"live reply: ok ({len(bot.messages)} messages, {len(text)} chars)")


async def test_health() -> None:
    port = 18081
    runner = await start_health_server(port)
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(f"http://127.0.0.1:{port}/healthz")
            assert response.status_code == 200
            assert response.json() == {"status": "ok"}
    finally:
        await runner.cleanup()
    print("health server: ok")


async def test_keepalive() -> None:
    from aiohttp import web

    assert keepalive_target("https://x.onrender.com/") == "https://x.onrender.com/healthz"

    hits = 0

    async def handler(request: web.Request) -> web.Response:
        nonlocal hits
        hits += 1
        return web.json_response({"status": "ok"})

    app = web.Application()
    app.router.add_get("/healthz", handler)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 18082)
    await site.start()

    task = asyncio.create_task(keepalive_loop("http://127.0.0.1:18082", 0.05))
    try:
        await asyncio.sleep(0.25)
        assert hits >= 2, hits
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        await runner.cleanup()
    print(f"keepalive: ok ({hits} pings)")


async def test_llm() -> None:
    async def sse_body():
        for chunk in ["Hel", "lo", ", world"]:
            payload = json.dumps({"choices": [{"delta": {"content": chunk}}]})
            yield f"data: {payload}\n\n".encode()
        yield b"data: [DONE]\n\n"

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        body = json.loads(request.content)
        assert body["stream"] is True
        assert body["model"] == "test-model"
        assert body["messages"][0]["content"] == "hi"
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=sse_body(),
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        llm = LLMClient("http://stub/v1", "key", 30, client=http)
        parts = []
        async for delta in llm.stream_chat(
            [{"role": "user", "content": "hi"}],
            model="test-model",
            temperature=0.7,
            top_p=0.9,
            max_tokens=100,
        ):
            parts.append(delta)
        assert "".join(parts) == "Hello, world"
    print("llm streaming: ok")


async def test_llm_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "model not found"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        llm = LLMClient("http://stub/v1", "", 30, client=http)
        try:
            async for _ in llm.stream_chat(
                [{"role": "user", "content": "hi"}],
                model="bad",
                temperature=0.7,
                top_p=0.9,
                max_tokens=10,
            ):
                pass
        except Exception as exc:
            assert "HTTP 503" in str(exc), exc
            print("llm error handling: ok")
            return
    raise AssertionError("ожидалась ошибка HTTP 503")


async def amain() -> None:
    test_storage()
    test_split()
    await test_live_reply()
    await test_health()
    await test_keepalive()
    await test_llm()
    await test_llm_error()


if __name__ == "__main__":
    asyncio.run(amain())
    print("ALL SELFTESTS PASSED")
