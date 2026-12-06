from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator


@dataclass(slots=True)
class StoredMessage:
    role: str
    content: str


@dataclass(slots=True)
class ChatSettings:
    system_prompt: str | None = None
    model: str | None = None
    temperature: float | None = None


SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id    INTEGER NOT NULL,
    role       TEXT    NOT NULL,
    content    TEXT    NOT NULL,
    created_at INTEGER NOT NULL DEFAULT (unixepoch())
);
CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages(chat_id, id);

CREATE TABLE IF NOT EXISTS settings (
    chat_id       INTEGER PRIMARY KEY,
    system_prompt TEXT,
    model         TEXT,
    temperature   REAL
);
"""

SETTING_FIELDS = frozenset({"system_prompt", "model", "temperature"})
KEEP_MESSAGES = 400


class Storage:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path)
        try:
            connection.execute("PRAGMA journal_mode=WAL")
            yield connection
            connection.commit()
        finally:
            connection.close()

    def init(self) -> None:
        with self._db() as db:
            db.executescript(SCHEMA)

    def add_message(self, chat_id: int, role: str, content: str) -> None:
        with self._db() as db:
            db.execute(
                "INSERT INTO messages(chat_id, role, content) VALUES (?, ?, ?)",
                (chat_id, role, content),
            )
            db.execute(
                "DELETE FROM messages WHERE chat_id = ? AND id NOT IN "
                "(SELECT id FROM messages WHERE chat_id = ? ORDER BY id DESC LIMIT ?)",
                (chat_id, chat_id, KEEP_MESSAGES),
            )

    def context(self, chat_id: int, limit: int, char_budget: int) -> list[StoredMessage]:
        with self._db() as db:
            rows = db.execute(
                "SELECT role, content FROM messages WHERE chat_id = ? "
                "ORDER BY id DESC LIMIT ?",
                (chat_id, max(1, limit)),
            ).fetchall()
        history = [StoredMessage(role=role, content=content) for role, content in reversed(rows)]
        while history and sum(len(item.content) for item in history) > char_budget:
            history.pop(0)
        return history

    def clear_history(self, chat_id: int) -> None:
        with self._db() as db:
            db.execute("DELETE FROM messages WHERE chat_id = ?", (chat_id,))

    def get_settings(self, chat_id: int) -> ChatSettings:
        with self._db() as db:
            row = db.execute(
                "SELECT system_prompt, model, temperature FROM settings WHERE chat_id = ?",
                (chat_id,),
            ).fetchone()
        if row is None:
            return ChatSettings()
        return ChatSettings(system_prompt=row[0], model=row[1], temperature=row[2])

    def set_setting(self, chat_id: int, field: str, value: object) -> None:
        if field not in SETTING_FIELDS:
            raise ValueError(f"Неизвестное поле настроек: {field}")
        with self._db() as db:
            db.execute(
                f"INSERT INTO settings(chat_id, {field}) VALUES (?, ?) "
                f"ON CONFLICT(chat_id) DO UPDATE SET {field} = excluded.{field}",
                (chat_id, value),
            )
