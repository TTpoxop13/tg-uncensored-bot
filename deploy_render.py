import sys
import time
from pathlib import Path

import httpx
from dotenv import dotenv_values

BASE = "https://api.render.com/v1"
NAME = "tg-uncensored-bot"
REPO = "https://github.com/TTpoxop13/tg-uncensored-bot"
BRANCH = "main"

env = dotenv_values(Path(".env"))


def need(key: str) -> str:
    value = (env.get(key) or "").strip()
    if not value:
        sys.exit(f"{key} не задан в .env")
    return value


api_key = need("RENDER_API_KEY")
bot_token = need("TELEGRAM_BOT_TOKEN")
llm_key = (env.get("LLM_API_KEY") or "").strip() or "-"
llm_base = need("LLM_BASE_URL")
llm_model = need("LLM_MODEL")


def value(name: str, default: str) -> str:
    return (env.get(name) or "").strip() or default


def flag(name: str) -> str:
    raw = (env.get(name) or "").strip().lower()
    return "1" if raw in {"1", "true", "yes", "on", "да"} else "0"

client = httpx.Client(
    base_url=BASE,
    headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
    timeout=60,
)


def call(method: str, path: str, **kwargs):
    response = client.request(method, path, **kwargs)
    if response.status_code >= 400:
        print(f"{method} {path} -> HTTP {response.status_code}")
        print(response.text[:4000])
        raise SystemExit(1)
    return response.json() if response.content else None


owners = call("GET", "/owners", params={"limit": 1})
if not owners:
    sys.exit("У API-ключа нет доступных workspace")
owner_id = owners[0]["owner"]["id"]
print("workspace:", owner_id)

services = call("GET", "/services", params={"limit": 100}) or []
existing = None
for item in services:
    service = item.get("service", item)
    if service.get("name") == NAME:
        existing = service
        break

env_vars = [
    {"key": "TELEGRAM_BOT_TOKEN", "value": bot_token},
    {"key": "LLM_BASE_URL", "value": llm_base},
    {"key": "LLM_API_KEY", "value": llm_key},
    {"key": "LLM_MODEL", "value": llm_model},
    {"key": "ALLOWED_USER_IDS", "value": (env.get("ALLOWED_USER_IDS") or "").strip()},
    {"key": "DB_PATH", "value": "/app/data/bot.sqlite3"},
    {"key": "KEEPALIVE_INTERVAL", "value": value("KEEPALIVE_INTERVAL", "600")},
    {"key": "MAX_TOKENS", "value": value("MAX_TOKENS", "2048")},
    {"key": "HISTORY_MESSAGES", "value": value("HISTORY_MESSAGES", "8")},
    {"key": "HISTORY_CHARS", "value": value("HISTORY_CHARS", "5000")},
    {"key": "STREAM", "value": flag("STREAM") if (env.get("STREAM") or "").strip() else "1"},
    {"key": "REQUEST_TIMEOUT", "value": value("REQUEST_TIMEOUT", "600")},
]

prompt_file = (env.get("SYSTEM_PROMPT_FILE") or "").strip()
if prompt_file:
    env_vars.append({"key": "SYSTEM_PROMPT_FILE", "value": prompt_file})
    env_vars.append(
        {"key": "SYSTEM_PROMPT_FILE_B64", "value": flag("SYSTEM_PROMPT_FILE_B64")}
    )
else:
    prompt = (env.get("SYSTEM_PROMPT") or "").strip()
    if prompt:
        env_vars.append({"key": "SYSTEM_PROMPT", "value": prompt})

if existing:
    service_id = existing["id"]
    print("service exists:", service_id)
    call("PUT", f"/services/{service_id}/env-vars", json=env_vars)
    deploy = call(
        "POST",
        f"/services/{service_id}/deploys",
        json={"clearCache": "do_not_clear"},
    )
    deploy_id = deploy.get("id") if isinstance(deploy, dict) else None
    print("service url:", existing.get("serviceDetails", {}).get("url", ""))
else:
    body = {
        "type": "web_service",
        "name": NAME,
        "ownerId": owner_id,
        "repo": REPO,
        "branch": BRANCH,
        "autoDeployTrigger": "commit",
        "envVars": env_vars,
        "serviceDetails": {
            "runtime": "docker",
            "plan": "free",
            "region": "frankfurt",
            "healthCheckPath": "/healthz",
            "envSpecificDetails": {
                "dockerfilePath": "./Dockerfile",
                "dockerContext": ".",
            },
        },
    }
    result = call("POST", "/services", json=body)
    service = result["service"]
    service_id = service["id"]
    deploy_id = result.get("deployId")
    print("service:", service_id)
    print("service url:", service.get("serviceDetails", {}).get("url", ""))

print("deploy:", deploy_id)

if deploy_id:
    terminal = {
        "live",
        "build_failed",
        "update_failed",
        "canceled",
        "pre_deploy_failed",
    }
    for attempt in range(90):
        time.sleep(10)
        deploy = call("GET", f"/services/{service_id}/deploys/{deploy_id}")
        status = deploy.get("status")
        print(f"status[{attempt}]: {status}")
        if status in terminal:
            break
