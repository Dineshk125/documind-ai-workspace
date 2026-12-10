import io
import chromadb
from contextlib import asynccontextmanager
from datetime import datetime
from pypdf import PdfReader
from dotenv import load_dotenv
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from google import genai
from google.genai import types
from google.genai.errors import APIError
from fastapi.responses import FileResponse
from fastapi import Depends
from fastapi.responses import FileResponse, StreamingResponse
from auth_utils import (
    hash_password,
    verify_password,
    create_access_token,
    get_current_user,
)
from db_memory import create_user, get_user_by_email
from db_memory import (
    init_db,
    save_message,
    get_recent_history,
    clear_session_history,
    get_ui_history,
    list_sessions,
)

load_dotenv()
gemini_client = genai.Client()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    print("✅ DocuMind v2: SQLite Memory + ChromaDB Ready!")
    yield


app = FastAPI(title="DocuMind AI v2 - Persistent Full Stack Agent", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
async def serve_frontend():
    return FileResponse("capstone_frontend.html")


class AuthRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=6, max_length=100)


@app.post("/api/auth/signup")
async def signup(req: AuthRequest):
    hashed = hash_password(req.password)
    user = await create_user(req.email, hashed)
    if not user:
        raise HTTPException(status_code=400, detail="Ye email pehle se registered hai.")
    token = create_access_token(user["id"], user["email"])
    return {"access_token": token, "token_type": "bearer", "email": user["email"]}


@app.post("/api/auth/login")
async def login(req: AuthRequest):
    user = await get_user_by_email(req.email)
    if not user or not verify_password(req.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Galat email ya password.")
    token = create_access_token(user["id"], user["email"])
    return {"access_token": token, "token_type": "bearer", "email": user["email"]}


@app.get("/api/auth/me")
async def get_me(current_user: dict = Depends(get_current_user)):
    """Test endpoint: Sirf valid JWT token wale user ko hi access milega."""
    return {"logged_in_as": current_user}


# --- 1. CHROMADB SETUP ---
chroma_client = chromadb.PersistentClient(path="./capstone_chroma_db")
COLLECTION_NAME = "workspace_docs"


def extract_text_from_bytes(pdf_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    pages = []
    for idx, page in enumerate(reader.pages, start=1):
        txt = page.extract_text()
        if txt and txt.strip():
            pages.append(f"[Page {idx}]\n{txt.strip()}")
    return "\n\n".join(pages)


def chunk_text(text: str, chunk_size: int = 600, overlap: int = 100) -> list[str]:
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        start += chunk_size - overlap
    return chunks


async def get_embedding_async(text: str) -> list[float]:
    res = await gemini_client.aio.models.embed_content(
        model="gemini-embedding-001",
        contents=text,
    )
    return res.embeddings[0].values


# --- 2. HYBRID TOOLS ---
async def search_uploaded_pdf(query: str) -> dict:
    """Uploaded PDF document mein se user ke sawal se jude relevant paragraphs search karta hai.

    Args:
        query: Wo topic ya sawal jo PDF mein dhundhna hai.
    """
    try:
        collection = chroma_client.get_collection(name=COLLECTION_NAME)
        if collection.count() == 0:
            return {
                "status": "empty",
                "message": "Abhi koi PDF upload nahi ki gayi hai.",
            }
    except Exception:
        return {"status": "empty", "message": "Abhi koi PDF upload nahi ki gayi hai."}

    query_vec = await get_embedding_async(query)
    results = collection.query(
        query_embeddings=[query_vec],
        n_results=min(3, collection.count()),
    )
    return {"status": "success", "matched_chunks": results["documents"][0]}


async def get_current_datetime() -> dict:
    """Aaj ki exact date, din, aur current time return karta hai."""
    now = datetime.now()
    return {
        "date": now.strftime("%Y-%m-%d"),
        "day": now.strftime("%A"),
        "time": now.strftime("%I:%M %p"),
    }


# --- 3. PYDANTIC SCHEMAS ---
class ChatRequest(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=100)
    message: str = Field(..., min_length=1, max_length=50000)


class ChatResponse(BaseModel):
    reply: str
    model_used: str
    tools_used: list[str]


# --- 4. ENDPOINTS ---
@app.post("/api/upload-pdf")
async def upload_pdf(
    file: UploadFile = File(...), current_user: dict = Depends(get_current_user)
):
    # ... (baaki PDF upload code bilkul same rahega) ...
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Sirf .pdf file hi upload karein.")

    raw_text = extract_text_from_bytes(await file.read())
    if not raw_text.strip():
        raise HTTPException(status_code=400, detail="PDF se text extract nahi ho paya.")

    chunks = chunk_text(raw_text)
    try:
        chroma_client.delete_collection(name=COLLECTION_NAME)
    except Exception:
        pass
    collection = chroma_client.get_or_create_collection(name=COLLECTION_NAME)

    embeddings = [await get_embedding_async(c) for c in chunks]
    collection.add(
        ids=[f"chunk_{i}" for i in range(len(chunks))],
        documents=chunks,
        embeddings=embeddings,
    )
    return {"message": f"'{file.filename}' ready hai ({len(chunks)} chunks indexed)!"}


@app.get("/api/sessions")
async def get_all_sessions(current_user: dict = Depends(get_current_user)):
    return {"sessions": await list_sessions(current_user["user_id"])}


@app.get("/api/chat/{session_id}/history")
async def fetch_history(
    session_id: str, current_user: dict = Depends(get_current_user)
):
    messages = await get_ui_history(current_user["user_id"], session_id)
    return {"session_id": session_id, "messages": messages}


@app.post("/api/chat", response_model=ChatResponse)
async def workspace_chat(
    request: ChatRequest, current_user: dict = Depends(get_current_user)
):
    uid = current_user["user_id"]
    await save_message(uid, request.session_id, "user", request.message)
    recent_history = await get_recent_history(uid, request.session_id, limit=10)

    config = types.GenerateContentConfig(
        system_instruction=(
            "Tu 'DocuMind AI' hai — ek smart Full Stack Workspace Assistant. "
            "PDF ke sawalon ke liye 'search_uploaded_pdf' aur date/time ke liye 'get_current_datetime' use kar. "
            "Hinglish mein crisp aur factual jawab de. Document ke baare mein kabhi andaza mat laga."
        ),
        tools=[search_uploaded_pdf, get_current_datetime],
        temperature=0.0,
    )

    for model_name in ["gemini-2.5-flash", "gemini-2.5-flash-lite"]:
        try:
            response = await gemini_client.aio.models.generate_content(
                model=model_name,
                contents=recent_history,
                config=config,
            )
            reply_text = response.text or "No response generated."
            await save_message(uid, request.session_id, "model", reply_text)

            used_tools = []
            if response.automatic_function_calling_history:
                for content in response.automatic_function_calling_history:
                    for part in content.parts or []:
                        if part.function_call:
                            used_tools.append(part.function_call.name)

            return ChatResponse(
                reply=reply_text,
                model_used=model_name,
                tools_used=used_tools,
            )
        except APIError:
            continue

    raise HTTPException(status_code=503, detail="AI models abhi busy hain.")


@app.delete("/api/chat/{session_id}")
async def reset_memory(session_id: str, current_user: dict = Depends(get_current_user)):
    await clear_session_history(current_user["user_id"], session_id)
    return {"status": "cleared"}


@app.post("/api/chat/stream")
async def workspace_chat_stream(
    request: ChatRequest, current_user: dict = Depends(get_current_user)
):
    uid = current_user["user_id"]
    await save_message(uid, request.session_id, "user", request.message)
    recent_history = await get_recent_history(uid, request.session_id, limit=10)

    config = types.GenerateContentConfig(
        system_instruction=(
            "Tu 'DocuMind AI' hai — ek smart Full Stack Workspace Assistant. "
            "PDF ke sawalon ke liye 'search_uploaded_pdf' aur date/time ke liye 'get_current_datetime' use kar. "
            "Hinglish mein crisp aur factual jawab de. Document ke baare mein kabhi andaza mat laga."
        ),
        tools=[search_uploaded_pdf, get_current_datetime],
        temperature=0.0,
    )

    async def event_generator():
        full_reply = ""
        try:
            stream = await gemini_client.aio.models.generate_content_stream(
                model="gemini-2.5-flash",
                contents=recent_history,
                config=config,
            )
            async for chunk in stream:
                if chunk.text:
                    full_reply += chunk.text
                    yield chunk.text
        except APIError as e:
            err_msg = f"\n\n❌ Model error: {e.message}"
            full_reply += err_msg
            yield err_msg
        finally:
            if full_reply.strip():
                await save_message(uid, request.session_id, "model", full_reply)

    return StreamingResponse(event_generator(), media_type="text/plain")
