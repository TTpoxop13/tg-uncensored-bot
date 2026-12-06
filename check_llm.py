import json
import time
from pathlib import Path

import httpx
from dotenv import dotenv_values

env = dotenv_values(Path(".env"))
base = env["LLM_BASE_URL"].rstrip("/")
key = env["LLM_API_KEY"]
model = env["LLM_MODEL"]
headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}


def ask(stream: bool) -> None:
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "Ответь одним словом: работает"}],
        "max_tokens": 20,
        "temperature": 0.2,
    }
    if not stream:
        with httpx.Client(timeout=120) as client:
            response = client.post(f"{base}/chat/completions", headers=headers, json=payload)
            print("stream=false status:", response.status_code)
            if response.status_code == 200:
                data = response.json()
                print("model:", data.get("model"))
                print("reply:", (data["choices"][0]["message"]["content"] or "")[:200])
                print("usage:", data.get("usage"))
            else:
                print("body:", response.text[:600])
        return

    payload["stream"] = True
    with httpx.Client(timeout=120) as client:
        with client.stream("POST", f"{base}/chat/completions", headers=headers, json=payload) as response:
            print("stream=true status:", response.status_code)
            if response.status_code != 200:
                print("body:", response.read().decode(errors="replace")[:600])
                return
            parts: list[str] = []
            for line in response.iter_lines():
                if not line.startswith("data: "):
                    continue
                chunk = line[6:].strip()
                if chunk == "[DONE]":
                    break
                try:
                    data = json.loads(chunk)
                    delta = data["choices"][0]["delta"].get("content")
                    if delta:
                        parts.append(delta)
                except Exception:
                    continue
            print("stream reply:", "".join(parts)[:200])


ask(False)
time.sleep(2.5)
ask(True)
