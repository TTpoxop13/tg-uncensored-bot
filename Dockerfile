FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY bot.py config.py llm.py storage.py health.py prompt_chat.md ./

RUN mkdir -p /app/data
ENV DB_PATH=/app/data/bot.sqlite3

EXPOSE 8080

CMD ["python", "bot.py"]
