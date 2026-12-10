# DocuMind AI — Full-Stack Multi-User RAG & Agent Workspace

A production-deployed, multi-user AI document and agent workspace built with **FastAPI**, **Google Gemini 2.5 Flash**, **ChromaDB**, and **Neon Cloud PostgreSQL**. Users can securely authenticate, upload PDFs for semantic Retrieval-Augmented Generation (RAG), and interact with a streaming AI agent equipped with autonomous tool-calling and persistent multi-session memory.

**Live Demo:** [https://documind-ai-workspace-twrf.onrender.com](https://documind-ai-workspace-twrf.onrender.com)

## Key Features
- **Real-Time Streaming Chat (SSE):** Word-by-word response streaming using `StreamingResponse` and browser `ReadableStream` with safe Markdown rendering (`marked.js` + `DOMPurify`).
- **PDF Knowledge Base (RAG):** Extracts text from uploaded PDFs (`pypdf`), splits into overlapping chunks, generates vector embeddings (`gemini-embedding-001`), and indexes them in **ChromaDB**.
- **Autonomous Hybrid Tools:** Gemini dynamically invokes `search_uploaded_pdf` for document queries and `get_current_datetime` for live temporal queries.
- **JWT Authentication & Multi-Session Memory:** Secure Signup/Login using `PyJWT` and `bcrypt` password hashing, backed by **Neon Cloud PostgreSQL (`asyncpg`)** for persistent, user-isolated chat history and ChatGPT-style session switching.

## Tech Stack
- **Backend:** Python, FastAPI (Async), Uvicorn, Pydantic
- **AI & Vector Store:** Google GenAI SDK (`gemini-2.5-flash`, `gemini-embedding-001`), ChromaDB, PyPDF
- **Database & Auth:** Neon PostgreSQL (`asyncpg`), PyJWT, Bcrypt
- **Frontend:** HTML5, Tailwind CSS, Vanilla JavaScript (`marked.js`, `DOMPurify`)
- **Deployment:** Render (Cloud Web Service)

## Local Setup

1. **Clone the repository**
   ```bash
   git clone [https://github.com/Dineshk125/documind-ai-workspace.git](https://github.com/Dineshk125/documind-ai-workspace.git)
   cd documind-ai-workspace
