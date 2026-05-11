import json
import sqlite3
import uuid
from datetime import datetime

from .schemas import ChatMessage

DEFAULT_TITLES = {"New Chat", "未命名对话", "New conversation"}


def _now() -> str:
    return datetime.utcnow().isoformat()


def _jsonable(value):
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    return value


def _compact_text(text: str, limit: int = 24) -> str:
    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    return compact[:limit].rstrip() + "…"


def _title_from_content(content_json: str) -> str | None:
    try:
        content = json.loads(content_json)
    except json.JSONDecodeError:
        return None

    if isinstance(content, str):
        return _compact_text(content) or None

    if isinstance(content, list):
        texts = []
        has_image = False
        has_audio = False
        for part in content:
            if not isinstance(part, dict):
                continue
            part_type = part.get("type")
            if part_type == "text" and part.get("text"):
                texts.append(str(part["text"]))
            elif part_type == "image_url":
                has_image = True
            elif part_type == "input_audio":
                has_audio = True

        if texts:
            return _compact_text(" ".join(texts)) or None
        if has_image and has_audio:
            return "图片和音频对话"
        if has_image:
            return "图片对话"
        if has_audio:
            return "音频对话"
    return None


class DB:
    def __init__(self, path: str):
        self.path = path
        self._init()
        self._normalize_default_titles()

    def _conn(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init(self):
        with self._conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    is_pinned INTEGER NOT NULL DEFAULT 0,
                    summary_text TEXT,
                    summary_upto_msg_created_at TEXT
                )
                """
            )
            # 兼容旧表结构
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(conversations)").fetchall()}
            if "summary_text" not in cols:
                conn.execute("ALTER TABLE conversations ADD COLUMN summary_text TEXT")
            if "summary_upto_msg_created_at" not in cols:
                conn.execute("ALTER TABLE conversations ADD COLUMN summary_upto_msg_created_at TEXT")
            if "is_pinned" not in cols:
                conn.execute("ALTER TABLE conversations ADD COLUMN is_pinned INTEGER NOT NULL DEFAULT 0")

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    kind TEXT NOT NULL CHECK (kind IN ('preference', 'fact', 'instruction')),
                    confidence REAL NOT NULL DEFAULT 0.8,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_used_at TEXT,
                    UNIQUE(user_id, key)
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_memories_user ON memories(user_id)")

    def _normalize_default_titles(self):
        with self._conn() as conn:
            rows = conn.execute("SELECT id FROM conversations WHERE title IN (?, ?, ?)", tuple(DEFAULT_TITLES)).fetchall()
            for row in rows:
                conv_id = row["id"]
                first_user_msg = conn.execute(
                    """
                    SELECT content_json
                    FROM messages
                    WHERE conversation_id = ? AND role = 'user'
                    ORDER BY created_at ASC
                    LIMIT 1
                    """,
                    (conv_id,),
                ).fetchone()
                if not first_user_msg:
                    continue
                title = _title_from_content(first_user_msg["content_json"])
                if title:
                    conn.execute(
                        "UPDATE conversations SET title = ? WHERE id = ?",
                        (title, conv_id),
                    )

    def create_conversation(self, title: str = "未命名对话") -> str:
        now = _now()
        conversation_id = str(uuid.uuid4())
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (conversation_id, title, now, now),
            )
        return conversation_id

    def list_conversations(self):
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT id, title, updated_at, is_pinned FROM conversations ORDER BY is_pinned DESC, updated_at DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_conversation(self, conversation_id: str):
        with self._conn() as conn:
            conv = conn.execute(
                "SELECT id, title, updated_at, is_pinned, summary_text, summary_upto_msg_created_at FROM conversations WHERE id = ?",
                (conversation_id,),
            ).fetchone()
            if not conv:
                return None
            msgs = conn.execute(
                "SELECT role, content_json, created_at FROM messages WHERE conversation_id = ? ORDER BY created_at ASC",
                (conversation_id,),
            ).fetchall()
        messages = [
            ChatMessage(role=r["role"], content=json.loads(r["content_json"])) for r in msgs
        ]
        return {
            "id": conv["id"],
            "title": conv["title"],
            "updated_at": conv["updated_at"],
            "is_pinned": bool(conv["is_pinned"]),
            "summary_text": conv["summary_text"] or "",
            "summary_upto_msg_created_at": conv["summary_upto_msg_created_at"],
            "messages": messages,
            "message_rows": [dict(r) for r in msgs],
        }

    def update_conversation_title(self, conversation_id: str, title: str) -> bool:
        clean_title = title.strip()
        if not clean_title:
            return False
        with self._conn() as conn:
            result = conn.execute(
                "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                (clean_title, _now(), conversation_id),
            )
            return result.rowcount > 0

    def update_conversation_pinned(self, conversation_id: str, is_pinned: bool) -> bool:
        with self._conn() as conn:
            result = conn.execute(
                "UPDATE conversations SET is_pinned = ? WHERE id = ?",
                (1 if is_pinned else 0, conversation_id),
            )
            return result.rowcount > 0

    def update_conversation_summary(self, conversation_id: str, summary_text: str, upto_created_at: str | None):
        with self._conn() as conn:
            conn.execute(
                "UPDATE conversations SET summary_text = ?, summary_upto_msg_created_at = ?, updated_at = ? WHERE id = ?",
                (summary_text, upto_created_at, _now(), conversation_id),
            )

    def delete_conversation(self, conversation_id: str) -> bool:
        with self._conn() as conn:
            conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
            result = conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
            return result.rowcount > 0

    def add_message(self, conversation_id: str, role: str, content):
        now = _now()
        message_id = str(uuid.uuid4())
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO messages (id, conversation_id, role, content_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (message_id, conversation_id, role, json.dumps(_jsonable(content), ensure_ascii=False), now),
            )
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id),
            )
        return message_id

    def update_message_content(self, message_id: str, content) -> bool:
        with self._conn() as conn:
            result = conn.execute(
                "UPDATE messages SET content_json = ? WHERE id = ?",
                (json.dumps(_jsonable(content), ensure_ascii=False), message_id),
            )
            return result.rowcount > 0

    def list_memories(self, user_id: str):
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT id, user_id, key, value, kind, confidence, created_at, updated_at, last_used_at
                FROM memories
                WHERE user_id = ?
                ORDER BY updated_at DESC
                """,
                (user_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def create_memory(self, user_id: str, key: str, value: str, kind: str, confidence: float):
        now = _now()
        memory_id = str(uuid.uuid4())
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO memories (id, user_id, key, value, kind, confidence, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, key)
                DO UPDATE SET
                    value = excluded.value,
                    kind = excluded.kind,
                    confidence = excluded.confidence,
                    updated_at = excluded.updated_at
                """,
                (memory_id, user_id, key.strip(), value.strip(), kind, confidence, now, now),
            )

    def update_memory(self, memory_id: str, key: str | None, value: str | None, kind: str | None, confidence: float | None):
        fields = []
        args = []
        if key is not None:
            fields.append("key = ?")
            args.append(key.strip())
        if value is not None:
            fields.append("value = ?")
            args.append(value.strip())
        if kind is not None:
            fields.append("kind = ?")
            args.append(kind)
        if confidence is not None:
            fields.append("confidence = ?")
            args.append(confidence)

        if not fields:
            return False

        fields.append("updated_at = ?")
        args.append(_now())
        args.append(memory_id)

        with self._conn() as conn:
            result = conn.execute(
                f"UPDATE memories SET {', '.join(fields)} WHERE id = ?",
                tuple(args),
            )
            return result.rowcount > 0

    def delete_memory(self, memory_id: str):
        with self._conn() as conn:
            result = conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            return result.rowcount > 0

    def touch_memories(self, memory_ids: list[str]):
        if not memory_ids:
            return
        now = _now()
        placeholders = ", ".join("?" for _ in memory_ids)
        with self._conn() as conn:
            conn.execute(
                f"UPDATE memories SET last_used_at = ?, updated_at = updated_at WHERE id IN ({placeholders})",
                (now, *memory_ids),
            )
