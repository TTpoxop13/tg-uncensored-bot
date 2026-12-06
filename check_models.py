import json
import time
from pathlib import Path

import httpx
from dotenv import dotenv_values

env = dotenv_values(Path(".env"))
base = env["LLM_BASE_URL"].rstrip("/")
key = env["LLM_API_KEY"]
headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}

models = [
    "thedrummer/rocinante-12b",
    "microsoft/wizardlm-2-8x22b",
    "nousresearch/hermes-4-405b",
    "nousresearch/hermes-3-llama-3.1-405b",
    "gryphe/mythomax-L2-13b",
    "OMF-Gemma3-27B-abliterated",
    "OMF-QwQ-32B-abliterated",
    "OMF-Undi95/MG-FinalMix-72B",
    "OMF-Pantheon-RP-1.8-24b-Small-3.1",
]

with httpx.Client(timeout=45) as client:
    for model in models:
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": "Ответь одним словом: ок"}],
            "max_tokens": 8,
            "temperature": 0.1,
        }
        response = None
        for attempt in range(3):
            time.sleep(2.0)
            try:
                response = client.post(f"{base}/chat/completions", headers=headers, json=payload)
            except Exception as exc:
                print(f"{model}: EXC {str(exc)[:120]}")
                response = None
                break
            if response.status_code == 429:
                time.sleep(3.0)
                continue
            break
        if response is None:
            continue
        if response.status_code == 200:
            data = response.json()
            reply = (data["choices"][0]["message"]["content"] or "").strip().replace("\n", " ")
            print(f"{model}: OK {reply[:80]!r} usage={data.get('usage')}")
        else:
            try:
                message = response.json()["error"]["message"]
            except Exception:
                message = response.text[:200]
            print(f"{model}: {response.status_code} {message[:180]}")
