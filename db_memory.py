import aiosqlite
from google.genai import types

DB_PATH = "chat_memory.db"


# 1. Server start hone par table create karna (agar pehle se nahi hai)
async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.commit()


# 2. Naya message (user ya model) database mein save karna
async def save_message(session_id: str, role: str, content: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)",
            (session_id, role, content),
        )
        await db.commit()


# 3. Kisi session_id ke aakhiri N messages nikalna (Gemini format mein)
async def get_recent_history(session_id: str, limit: int = 10) -> list[types.Content]:
    async with aiosqlite.connect(DB_PATH) as db:
        # Aakhiri 'limit' messages nikal kar unhe sahi order (purane se naye) mein sort karna
        cursor = await db.execute(
            """
            SELECT role, content FROM (
                SELECT id, role, content FROM messages
                WHERE session_id = ?
                ORDER BY id DESC
                LIMIT ?
            ) ORDER BY id ASC
        """,
            (session_id, limit),
        )
        rows = await cursor.fetchall()

    # SQLite rows ko Gemini ke types.Content objects mein convert karna
    return [
        types.Content(role=role, parts=[types.Part.from_text(text=text)])
        for role, text in rows
    ]


# 4. Kisi session ki poori history delete karna
async def clear_session_history(session_id: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
        await db.commit()


# 5. Frontend UI par purani chat reload karne ke liye (simple dict list)
async def get_ui_history(session_id: str) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT role, content FROM messages WHERE session_id = ? ORDER BY id ASC",
            (session_id,),
        )
        rows = await cursor.fetchall()
    return [{"role": role, "content": content} for role, content in rows]


# 6. Sabhi chat sessions ki list nikalna (Sidebar ke liye)
async def list_sessions() -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("""
            SELECT session_id,
                   MIN(CASE WHEN role = 'user' THEN content END) AS title,
                   MAX(id) AS last_msg_id
            FROM messages
            GROUP BY session_id
            ORDER BY last_msg_id DESC
        """)
        rows = await cursor.fetchall()

    sessions = []
    for session_id, title, _ in rows:
        clean_title = (title or "New Chat").strip()
        if len(clean_title) > 32:
            clean_title = clean_title[:32] + "..."
        sessions.append({"session_id": session_id, "title": clean_title})
    return sessions
