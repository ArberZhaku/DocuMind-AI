import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx
from dotenv import load_dotenv
from docx import Document
from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from pypdf import PdfReader

from app.chunker import chunk_text
from app.database import (
    add_document,
    delete_document_record,
    get_document,
    get_statistics,
    list_documents,
    log_question,
)
from app.embeddings import generate_embedding
from app.vector_db import (
    add_chunks,
    delete_document_chunks,
    get_all_document_chunks,
    get_document_chunks,
    restore_document_chunks,
    search_chunks,
)

router = APIRouter(prefix="/api/documents", tags=["Documents"])
logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

OLLAMA_URL = os.getenv(
    "OLLAMA_BASE_URL",
    "http://localhost:11434"
).rstrip("/")

CHAT_MODEL = os.getenv(
    "CHAT_MODEL",
    "qwen2.5:3b"
)
DOCUMENTS_DIR = BASE_DIR / "data" / "documents"

DOCUMENTS_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}
MAX_FILE_SIZE = 20 * 1024 * 1024


def extract_pdf(file_path: Path):
    try:
        reader = PdfReader(str(file_path))
        if reader.is_encrypted:
            raise HTTPException(
                status_code=422,
                detail="Encrypted PDF files are not supported."
            )

        return [
            {"page": page_number, "text": page.extract_text() or ""}
            for page_number, page in enumerate(reader.pages, start=1)
        ]
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(
            status_code=422,
            detail=f"Could not read the PDF document: {error}"
        ) from error


def extract_docx(file_path: Path):
    try:
        document = Document(str(file_path))
        text_parts = [
            paragraph.text for paragraph in document.paragraphs
            if paragraph.text.strip()
        ]
        return [{"page": None, "text": "\n".join(text_parts)}]
    except Exception as error:
        raise HTTPException(
            status_code=422,
            detail=f"Could not read the DOCX document: {error}"
        ) from error


def extract_txt(file_path: Path):
    try:
        text = file_path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = file_path.read_text(encoding="cp1252")
        except UnicodeDecodeError as error:
            raise HTTPException(
                status_code=422,
                detail="The text file uses an unsupported character encoding."
            ) from error

    return [{
        "page": None,
        "text": text
    }]


def _cleanup_upload(document_id: str, paths: list[Path]) -> list[str]:
    failures = []
    try:
        delete_document_record(document_id)
    except Exception as error:
        failures.append(f"SQLite metadata: {error}")
    try:
        delete_document_chunks(document_id)
    except Exception as error:
        failures.append(f"ChromaDB chunks: {error}")
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError as error:
            failures.append(f"{path.name}: {error}")
    return failures


def sync_chroma_documents():
    existing_ids = {document["id"] for document in list_documents()}
    stored_chunks = get_all_document_chunks()
    recovered = {}

    for chunk, metadata in zip(
        stored_chunks.get("documents") or [],
        stored_chunks.get("metadatas") or [],
    ):
        document_id = metadata.get("document_id")
        if not isinstance(document_id, str) or not document_id:
            logger.warning("Skipping a ChromaDB chunk without a document ID.")
            continue

        entry = recovered.setdefault(
            document_id,
            {"filename": metadata.get("filename"), "chunks": [], "pages": []}
        )
        entry["chunks"].append(chunk or "")
        page_number = metadata.get("page_number")
        if isinstance(page_number, int):
            entry["pages"].append(page_number)

    synced = 0
    for document_id, entry in recovered.items():
        if document_id in existing_ids:
            continue

        try:
            uuid.UUID(document_id)
        except ValueError:
            logger.warning(
                "Skipping ChromaDB metadata with an invalid document ID: %s",
                document_id
            )
            continue

        filename = Path(entry["filename"] or f"Recovered-{document_id}").name
        extension = Path(filename).suffix.lower()
        if extension not in ALLOWED_EXTENSIONS:
            extension = ".unknown"

        original_path = DOCUMENTS_DIR / f"{document_id}{extension}"
        extracted_path = DOCUMENTS_DIR / f"{document_id}.extracted.txt"
        legacy_text_path = DOCUMENTS_DIR / f"{document_id}.txt"
        if extracted_path.is_file():
            text_path = extracted_path
        elif extension != ".txt" and legacy_text_path.is_file():
            text_path = legacy_text_path
        elif extension == ".txt" and original_path.is_file():
            text_path = original_path
        else:
            text_path = None

        try:
            character_count = (
                len(text_path.read_text(encoding="utf-8", errors="replace"))
                if text_path is not None
                else sum(len(chunk) for chunk in entry["chunks"])
            )
            file_size = original_path.stat().st_size if original_path.is_file() else 0
            uploaded_at = (
                datetime.fromtimestamp(
                    original_path.stat().st_birthtime,
                    timezone.utc
                ).isoformat()
                if original_path.is_file()
                else datetime.now(timezone.utc).isoformat()
            )
        except OSError as error:
            logger.error(
                "Could not read local files for recovered document %s: %s",
                document_id,
                error
            )
            continue

        add_document(
            document_id=document_id,
            filename=filename,
            file_type=extension,
            file_size=file_size,
            character_count=character_count,
            page_count=max(entry["pages"]) if entry["pages"] else None,
            chunks_count=len(entry["chunks"]),
            uploaded_at=uploaded_at,
        )
        existing_ids.add(document_id)
        synced += 1

    if synced:
        logger.info("Recovered metadata for %s ChromaDB document(s).", synced)


@router.post("/upload")
async def upload_document(file: UploadFile = File(...)):
    original_name = Path(file.filename or "document").name
    extension = Path(original_name).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Only PDF, DOCX and TXT files are supported."
        )

    file_content = await file.read(MAX_FILE_SIZE + 1)

    if not file_content:
        raise HTTPException(
            status_code=400,
            detail="The uploaded file is empty."
        )

    if len(file_content) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="File size cannot exceed 20 MB."
        )

    document_id = str(uuid.uuid4())
    file_path = DOCUMENTS_DIR / f"{document_id}{extension}"
    text_path = DOCUMENTS_DIR / f"{document_id}.extracted.txt"

    try:
        file_path.write_bytes(file_content)

        if extension == ".pdf":
            pages = extract_pdf(file_path)
        elif extension == ".docx":
            pages = extract_docx(file_path)
        else:
            pages = extract_txt(file_path)

        extracted_text = "\n\n".join(
            page["text"] for page in pages
        )

        if not extracted_text.strip():
            raise HTTPException(
                status_code=422,
                detail="No readable text found in this document."
            )

        text_path.write_text(
            extracted_text,
            encoding="utf-8"
        )

        chunks = []
        page_numbers = []

        for page in pages:
            page_chunks = chunk_text(page["text"])

            for chunk in page_chunks:
                chunks.append(chunk)
                page_numbers.append(page["page"])

        if not chunks:
            raise HTTPException(
                status_code=422,
                detail="Could not create document chunks."
            )

        embeddings = []

        for chunk in chunks:
            embedding = await generate_embedding(chunk)
            embeddings.append(embedding)

        stored_count = add_chunks(
            document_id=document_id,
            filename=original_name,
            chunks=chunks,
            embeddings=embeddings,
            page_numbers=page_numbers
        )

        if stored_count != len(chunks):
            raise RuntimeError(
                f"Expected to store {len(chunks)} chunks, stored {stored_count}."
            )

        add_document(
            document_id=document_id,
            filename=original_name,
            file_type=extension,
            file_size=len(file_content),
            character_count=len(extracted_text),
            page_count=len(pages) if extension == ".pdf" else None,
            chunks_count=stored_count,
        )

        return {
            "status": "success",
            "message": "Document processed and stored successfully.",
            "document_id": document_id,
            "filename": original_name,
            "file_type": extension,
            "character_count": len(extracted_text),
            "page_count": len(pages) if extension == ".pdf" else None,
            "chunks_created": len(chunks),
            "embeddings_created": len(embeddings),
            "chunks_stored": stored_count,
            "text_preview": extracted_text[:1000]
        }

    except HTTPException as error:
        failures = _cleanup_upload(document_id, [file_path, text_path])
        if failures:
            raise HTTPException(
                status_code=500,
                detail=f"{error.detail} Cleanup also failed: {'; '.join(failures)}"
            ) from error
        raise

    except httpx.HTTPError as error:
        failures = _cleanup_upload(document_id, [file_path, text_path])
        detail = f"Could not connect to Ollama while creating embeddings: {error}"
        if failures:
            detail += f" Cleanup also failed: {'; '.join(failures)}"
        raise HTTPException(status_code=503, detail=detail) from error

    except Exception as error:
        failures = _cleanup_upload(document_id, [file_path, text_path])
        detail = f"Could not process document: {error}"
        if failures:
            detail += f" Cleanup also failed: {'; '.join(failures)}"
        raise HTTPException(status_code=500, detail=detail) from error

    finally:
        await file.close()


@router.get("")
def get_documents():
    return {"documents": list_documents()}


@router.get("/stats")
def get_document_statistics():
    return get_statistics()


@router.delete("/{document_id}")
def remove_document(document_id: str):
    document = get_document(document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")

    original_path = DOCUMENTS_DIR / f"{document_id}{document['file_type']}"
    extracted_path = DOCUMENTS_DIR / f"{document_id}.extracted.txt"
    paths = [original_path, extracted_path]
    if document["file_type"] != ".txt":
        paths.append(DOCUMENTS_DIR / f"{document_id}.txt")

    try:
        file_backups = {
            path: path.read_bytes()
            for path in paths
            if path.is_file()
        }
        vector_backup = get_document_chunks(document_id)
    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Could not prepare document deletion: {error}"
        ) from error

    try:
        delete_document_chunks(document_id)
        for path in paths:
            path.unlink(missing_ok=True)

        if not delete_document_record(document_id):
            raise RuntimeError("The document metadata could not be deleted.")
    except Exception as error:
        rollback_failures = []
        try:
            restore_document_chunks(vector_backup)
        except Exception as rollback_error:
            rollback_failures.append(f"ChromaDB restore: {rollback_error}")
        for path, content in file_backups.items():
            try:
                if not path.exists():
                    path.write_bytes(content)
            except OSError as rollback_error:
                rollback_failures.append(f"{path.name} restore: {rollback_error}")

        detail = f"Could not delete document: {error}"
        if rollback_failures:
            detail += f" Rollback also failed: {'; '.join(rollback_failures)}"
        raise HTTPException(status_code=500, detail=detail) from error

    return {"status": "success", "document_id": document_id}


class SearchRequest(BaseModel):
    query: str
    top_k: int = Field(default=5, ge=1, le=10)


@router.post("/search")
async def search_documents(request: SearchRequest):
    query = request.query.strip()

    if not query:
        raise HTTPException(
            status_code=400,
            detail="Search query cannot be empty."
        )

    try:
        # 1. Convert the question into an embedding
        query_embedding = await generate_embedding(query)

        # 2. Search ChromaDB
        results = search_chunks(
            query_embedding=query_embedding,
            n_results=request.top_k
        )

        # 3. Prepare the results
        matches = []

        documents = results.get("documents", [[]])[0]
        metadatas = results.get("metadatas", [[]])[0]
        distances = results.get("distances", [[]])[0]

        for content, metadata, distance in zip(documents, metadatas, distances):
            matches.append({
                "content": content,
                "filename": metadata.get("filename"),
                "document_id": metadata.get("document_id"),
                "page_number": metadata.get("page_number"),
                "chunk_index": metadata.get("chunk_index"),
                "distance": distance
            })

        return {
            "status": "success",
            "query": query,
            "results_found": len(matches),
            "results": matches
        }

    except HTTPException:
        raise

    except httpx.HTTPError as error:
        raise HTTPException(
            status_code=503,
            detail=f"Could not connect to Ollama to create a search embedding: {error}"
        ) from error

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Document search failed: {error}"
        ) from error

class AskRequest(BaseModel):
    query: str
    top_k: int = Field(default=5, ge=1, le=10)


@router.post("/ask")
async def ask_documents(request: AskRequest):
    query = request.query.strip()

    if not query:
        raise HTTPException(
            status_code=400,
            detail="Question cannot be empty."
        )

    try:
        # 1. Convert the question into an embedding
        query_embedding = await generate_embedding(query)

        # 2. Retrieve relevant document chunks
        results = search_chunks(
            query_embedding=query_embedding,
            n_results=request.top_k
        )

        documents = results.get("documents", [[]])[0]
        metadatas = results.get("metadatas", [[]])[0]

        if not documents:
            answer = "I couldn't find relevant information in your uploaded documents."
            log_question(query)
            return {
                "status": "success",
                "answer": answer,
                "sources": []
            }

        # 3. Build context for the AI
        context_parts = []
        sources = []

        for content, metadata in zip(documents, metadatas):
            filename = metadata.get("filename", "Unknown")
            page = metadata.get("page_number")

            source = f"{filename}"
            if page is not None:
                source += f", page {page}"

            context_parts.append(
                f"[Source: {source}]\n{content}"
            )

            source_info = {
                "filename": filename,
                "document_id": metadata.get("document_id"),
                "page_number": page
            }

            if source_info not in sources:
                sources.append(source_info)

        context = "\n\n".join(context_parts)

        # 4. Ask Qwen to answer using the retrieved context
        prompt = f"""
You are DocuMind, an AI document assistant.

Answer the user's question using ONLY the information
provided in the document context below.

Rules:
- Do not invent information.
- If the answer is not in the context, say so.
- Give a clear and direct answer.
- Mention the source filename and page when relevant.

DOCUMENT CONTEXT:
{context}

USER QUESTION:
{query}
"""

        async with httpx.AsyncClient(timeout=180.0) as client:
            response = await client.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": CHAT_MODEL,
                    "messages": [
                        {
                            "role": "user",
                            "content": prompt
                        }
                    ],
                    "stream": False
                }
            )

        response.raise_for_status()
        result = response.json()
        answer = result.get("message", {}).get("content")
        if not isinstance(answer, str) or not answer.strip():
            raise HTTPException(
                status_code=502,
                detail="Ollama returned an empty or invalid answer."
            )

        log_question(query)
        return {
            "status": "success",
            "model": CHAT_MODEL,
            "question": query,
            "answer": answer.strip(),
            "sources": sources
        }

    except HTTPException:
        raise

    except httpx.HTTPError as error:
        raise HTTPException(
            status_code=503,
            detail=f"AI service error: {str(error)}"
        ) from error

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Could not generate answer: {error}"
        ) from error
