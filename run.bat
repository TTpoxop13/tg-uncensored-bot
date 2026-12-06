@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist .env (
    echo [!] Нет .env. Скопируй .env.example в .env и вставь токен.
    pause
    exit /b 1
)

if not exist .venv (
    echo [*] Первый запуск: создаю venv и ставлю зависимости...
    python -m venv .venv
    .venv\Scripts\python.exe -m pip install --upgrade pip
    .venv\Scripts\python.exe -m pip install -r requirements.txt
)

.venv\Scripts\python.exe bot.py
pause
