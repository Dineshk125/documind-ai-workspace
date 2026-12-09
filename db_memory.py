import os
import asyncpg
from dotenv import load_dotenv
from google.genai import types

load_dotenv()  # Ye ensure karega ki .env file pehle load ho


async def get_conn():
    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        raise RuntimeError("DATABASE_URL environment variable set nahi hai!")
    return await asyncpg.connect(db_url)


# 1. Server start hone par PostgreSQL table create karna
async def init_db():
    conn = await get_conn()
    try:
        await conn.execute("""
            ALTER TABLE messages
            ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users(id) ON DELETE CASCADE
        """)

    finally:
        await conn.close()


# 2. Naya message save karna (PostgreSQL mein '?' ki jagah $1, $2, $3 use hota hai)
async def save_message(user_id: int, session_id: str, role: str, content: str):
    conn = await get_conn()
    try:
        await conn.execute(
            "INSERT INTO messages (user_id, session_id, role, content) VALUES ($1, $2, $3, $4)",
            user_id,
            session_id,
            role,
            content,
        )
    finally:
        await conn.close()


# 3. Gemini context ke liye aakhiri N messages nikalna
async def get_recent_history(
    user_id: int, session_id: str, limit: int = 10
) -> list[types.Content]:
    conn = await get_conn()
    try:
        rows = await conn.fetch(
            """
            SELECT role, content FROM (
                SELECT id, role, content FROM messages
                WHERE user_id = $1 AND session_id = $2
                ORDER BY id DESC
                LIMIT $3
            ) AS sub
            ORDER BY id ASC
        """,
            user_id,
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
async def clear_session_history(user_id: int, session_id: str):
    conn = await get_conn()
    try:
        await conn.execute(
            "DELETE FROM messages WHERE user_id = $1 AND session_id = $2",
            user_id,
            session_id,
        )
    finally:
        await conn.close()


async def get_ui_history(user_id: int, session_id: str) -> list[dict]:
    conn = await get_conn()
    try:
        rows = await conn.fetch(
            "SELECT role, content FROM messages WHERE user_id = $1 AND session_id = $2 ORDER BY id ASC",
            user_id,
            session_id,
        )
    finally:
        await conn.close()

    return [{"role": row["role"], "content": row["content"]} for row in rows]


# 6. Sidebar ke liye sabhi unique chat sessions ki list nikalna
async def list_sessions(user_id: int) -> list[dict]:
    conn = await get_conn()
    try:
        rows = await conn.fetch(
            """
            SELECT session_id,
                   MIN(CASE WHEN role = 'user' THEN content END) AS title,
                   MAX(id) AS last_msg_id
            FROM messages
            WHERE user_id = $1
            GROUP BY session_id
            ORDER BY last_msg_id DESC
        """,
            user_id,
        )
    finally:
        await conn.close()

    sessions = []
    for row in rows:
        clean_title = (row["title"] or "New Chat").strip()
        if len(clean_title) > 32:
            clean_title = clean_title[:32] + "..."
        sessions.append({"session_id": row["session_id"], "title": clean_title})
    return sessions


async def create_user(email: str, password_hash: str) -> dict | None:
    conn = await get_conn()
    try:
        row = await conn.fetchrow(
            "INSERT INTO users (email, password_hash) VALUES ($1, $2) RETURNING id, email",
            email.lower().strip(),
            password_hash,
        )
        return {"id": row["id"], "email": row["email"]}
    except asyncpg.UniqueViolationError:
        return None  # Email pehle se registered hai
    finally:
        await conn.close()


async def get_user_by_email(email: str) -> dict | None:
    conn = await get_conn()
    try:
        row = await conn.fetchrow(
            "SELECT id, email, password_hash FROM users WHERE email = $1",
            email.lower().strip(),
        )
        return dict(row) if row else None
    finally:
        await conn.close()
