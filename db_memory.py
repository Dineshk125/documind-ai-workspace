import os
import asyncpg
from google.genai import types

DATABASE_URL = os.getenv("DATABASE_URL")


async def get_conn():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL environment variable set nahi hai!")
    return await asyncpg.connect(DATABASE_URL)


# 1. Server start hone par PostgreSQL table create karna
async def init_db():
    conn = await get_conn()
    try:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id SERIAL PRIMARY KEY,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
    finally:
        await conn.close()


# 2. Naya message save karna (PostgreSQL mein '?' ki jagah $1, $2, $3 use hota hai)
async def save_message(session_id: str, role: str, content: str):
    conn = await get_conn()
    try:
        await conn.execute(
            "INSERT INTO messages (session_id, role, content) VALUES ($1, $2, $3)",
            session_id,
            role,
            content,
        )
    finally:
        await conn.close()


# 3. Gemini context ke liye aakhiri N messages nikalna
async def get_recent_history(session_id: str, limit: int = 10) -> list[types.Content]:
    conn = await get_conn()
    try:
        rows = await conn.fetch(
            """
            SELECT role, content FROM (
                SELECT id, role, content FROM messages
                WHERE session_id = $1
                ORDER BY id DESC
                LIMIT $2
            ) AS sub
            ORDER BY id ASC
        """,
            session_id,
            limit,
        )
    finally:
        await conn.close()

    return [
        types.Content(
            role=row["role"], parts=[types.Part.from_text(text=row["content"])]
        )
        for row in rows
    ]


# 4. Kisi session ki history delete karna
async def clear_session_history(session_id: str):
    conn = await get_conn()
    try:
        await conn.execute("DELETE FROM messages WHERE session_id = $1", session_id)
    finally:
        await conn.close()


# 5. Frontend UI par purani chat reload karne ke liye
async def get_ui_history(session_id: str) -> list[dict]:
    conn = await get_conn()
    try:
        rows = await conn.fetch(
            "SELECT role, content FROM messages WHERE session_id = $1 ORDER BY id ASC",
            session_id,
        )
    finally:
        await conn.close()

    return [{"role": row["role"], "content": row["content"]} for row in rows]


# 6. Sidebar ke liye sabhi unique chat sessions ki list nikalna
async def list_sessions() -> list[dict]:
    conn = await get_conn()
    try:
        rows = await conn.fetch("""
            SELECT session_id,
                   MIN(CASE WHEN role = 'user' THEN content END) AS title,
                   MAX(id) AS last_msg_id
            FROM messages
            GROUP BY session_id
            ORDER BY last_msg_id DESC
        """)
    finally:
        await conn.close()

    sessions = []
    for row in rows:
        clean_title = (row["title"] or "New Chat").strip()
        if len(clean_title) > 32:
            clean_title = clean_title[:32] + "..."
        sessions.append({"session_id": row["session_id"], "title": clean_title})
    return sessions
