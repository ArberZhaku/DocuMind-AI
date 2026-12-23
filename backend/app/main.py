
import os
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from app.documents import router as documents_router, sync_chroma_documents

# Load environment variables from backend/.env
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

APP_NAME = os.getenv("APP_NAME", "DocuMind")
OLLAMA_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
CHAT_MODEL = os.getenv("CHAT_MODEL", "qwen2.5:3b")


@asynccontextmanager
async def lifespan(_: FastAPI):
    sync_chroma_documents()
    yield


app = FastAPI(title=APP_NAME, lifespan=lifespan)
app.include_router(documents_router)

# Allow the React frontend to communicate with Python
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:5174",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def home():
    return {
        "message": "Welcome to DocuMind API",
        "status": "running"
    }


@app.get("/api/health")
def health():
    return {
        "status": "healthy",
        "application": APP_NAME
    }


@app.get("/api/test-ollama")
async def test_ollama():
    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": CHAT_MODEL,
                    "messages": [
                        {
                            "role": "user",
                            "content": "Introduce yourself in one short sentence."
                        }
                    ],
                    "stream": False
                }
            )

        response.raise_for_status()
        result = response.json()

        return {
            "status": "success",
            "model": CHAT_MODEL,
            "response": result["message"]["content"]
        }

    except httpx.HTTPError as error:
        raise HTTPException(
            status_code=503,
            detail=f"Could not connect to Ollama: {str(error)}"
        )
 