import datetime
import re
import sqlite3
import threading
from pathlib import Path

MEMORY_DIR = Path(__file__).resolve().parent
DB_PATH = MEMORY_DIR / "episodic.db"
PERSONA_PATH = MEMORY_DIR.parent / "docs" / "01_SOUL_AND_PERSONA.md"

_STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "am", "be", "to", "of", "in",
    "on", "at", "for", "with", "about", "what", "when", "where", "who", "why",
    "how", "do", "does", "did", "can", "could", "would", "should", "you", "your",
    "me", "my", "i", "we", "our", "it", "this", "that", "keta", "remember",
    "recall", "know", "tell", "please", "hey", "hi", "hello", "and", "or",
}


class MemoryStore:
    """Thread-safe local SQLite + FTS5 persistent memory for Keta (0 MB VRAM)."""

    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS facts (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    category TEXT DEFAULT 'general',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS episodes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_text TEXT NOT NULL,
                    assistant_text TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE VIRTUAL TABLE IF NOT EXISTS episodes_fts USING fts5(
                    user_text,
                    assistant_text,
                    content='episodes',
                    content_rowid='id'
                );

                CREATE TRIGGER IF NOT EXISTS episodes_ai AFTER INSERT ON episodes BEGIN
                    INSERT INTO episodes_fts(rowid, user_text, assistant_text)
                    VALUES (new.id, new.user_text, new.assistant_text);
                END;

                CREATE TRIGGER IF NOT EXISTS episodes_ad AFTER DELETE ON episodes BEGIN
                    INSERT INTO episodes_fts(episodes_fts, rowid, user_text, assistant_text)
                    VALUES ('delete', old.id, old.user_text, old.assistant_text);
                END;
                """
            )

    def save_fact(self, key: str, value: str, category: str = "general") -> str:
        clean_key = re.sub(r"\s+", "_", key.strip().lower())[:60]
        clean_val = value.strip()[:300]
        if not clean_key or not clean_val:
            return "Skipped empty memory."
        now = datetime.datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO facts (key, value, category, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    category = excluded.category,
                    updated_at = excluded.updated_at
                """,
                (clean_key, clean_val, category.strip().lower() or "general", now),
            )
        return f"Remembered {clean_key}: {clean_val}"

    def delete_fact(self, key: str) -> str:
        clean_key = re.sub(r"\s+", "_", key.strip().lower())
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM facts WHERE key = ?", (clean_key,))
        return f"Forgot {clean_key}." if cur.rowcount else f"No saved fact named {clean_key}."

    def list_facts(self, limit: int = 12) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT key, value, category FROM facts ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def format_core_facts(self, limit: int = 12) -> str:
        facts = self.list_facts(limit=limit)
        if not facts:
            return ""
        lines = [f"- {f['key'].replace('_', ' ')}: {f['value']}" for f in facts]
        return "\n\n## Known Facts About Yash\n" + "\n".join(lines) + "\n"

    def add_episode(self, user_text: str, assistant_text: str) -> None:
        u = user_text.strip()
        a = assistant_text.strip()
        if not u or not a:
            return
        now = datetime.datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO episodes (user_text, assistant_text, created_at) VALUES (?, ?, ?)",
                (u, a, now),
            )

    def get_recent_messages(self, turns: int = 2) -> list[dict]:
        """Returns the last N turns as Ollama message dicts for seamless restarts."""
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT user_text, assistant_text FROM episodes ORDER BY id DESC LIMIT ?",
                (turns,),
            ).fetchall()
        messages: list[dict] = []
        for row in reversed(rows):
            messages.append({"role": "user", "content": row["user_text"]})
            messages.append({"role": "assistant", "content": row["assistant_text"]})
        return messages

    def search_memories(self, query: str, limit: int = 3) -> list[str]:
        """Searches both saved facts and FTS5 past conversations safely."""
        tokens = [
            t.lower()
            for t in re.findall(r"[A-Za-z0-9]+", query)
            if len(t) >= 3 and t.lower() not in _STOPWORDS
        ]
        if not tokens:
            return []

        results: list[str] = []
        seen: set[str] = set()

        with self._lock, self._connect() as conn:
            # 1. Check structured facts first
            for tok in tokens[:5]:
                like = f"%{tok}%"
                rows = conn.execute(
                    "SELECT key, value FROM facts WHERE key LIKE ? OR value LIKE ? LIMIT ?",
                    (like, like, limit),
                ).fetchall()
                for r in rows:
                    entry = f"Fact ({r['key'].replace('_', ' ')}): {r['value']}"
                    if entry not in seen:
                        seen.add(entry)
                        results.append(entry)

            # 2. Full-text search across past episodes
            fts_query = " OR ".join(f'"{t}"' for t in tokens[:6])
            try:
                rows = conn.execute(
                    """
                    SELECT e.user_text, e.assistant_text, e.created_at
                    FROM episodes_fts f
                    JOIN episodes e ON e.id = f.rowid
                    WHERE episodes_fts MATCH ?
                    ORDER BY bm25(episodes_fts)
                    LIMIT ?
                    """,
                    (fts_query, limit),
                ).fetchall()
                for r in rows:
                    date_str = r["created_at"][:10]
                    entry = (
                        f"Past chat ({date_str}): Yash said '{r['user_text'][:90]}' "
                        f"-> Keta replied '{r['assistant_text'][:90]}'"
                    )
                    if entry not in seen:
                        seen.add(entry)
                        results.append(entry)
            except sqlite3.OperationalError:
                pass

        return results[:limit]

    def append_evolution_note(self, note: str) -> str:
        """Appends a concise self-evolution entry to 01_SOUL_AND_PERSONA.md."""
        clean = note.strip()
        if not clean or not PERSONA_PATH.exists():
            return "Could not update persona log."
        stamp = datetime.datetime.now().strftime("%Y-%m-%d")
        with self._lock:
            with PERSONA_PATH.open("a", encoding="utf-8") as f:
                f.write(f"- [{stamp}] {clean}\n")
        return f"Logged to persona: {clean}"


_STORE: MemoryStore | None = None


def get_memory_store() -> MemoryStore:
    global _STORE
    if _STORE is None:
        _STORE = MemoryStore()
    return _STORE