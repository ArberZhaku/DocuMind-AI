from io import BytesIO
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
from docx import Document as WordDocument

from app import database
from app import documents


class FakeOllamaResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return {"message": {"content": "The answer is in the document."}}


class FakeOllamaClient:
    def __init__(self, error=None):
        self.error = error

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def post(self, url: str, *, json: dict):
        if not url.endswith("/api/chat") or json.get("stream") is not False:
            raise AssertionError("Unexpected Ollama chat request.")
        if self.error is not None:
            raise self.error
        return FakeOllamaResponse()


def make_two_page_pdf():
    page_texts = [b"Text from page one.", b"Text from page two."]
    font_id = len(page_texts) + 3
    content_start_id = font_id + 1
    page_references = " ".join(
        f"{page_number + 3} 0 R"
        for page_number in range(len(page_texts))
    )
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        (
            f"<< /Type /Pages /Kids [{page_references}] "
            f"/Count {len(page_texts)} >>"
        ).encode(),
    ]

    for page_number in range(len(page_texts)):
        content_id = content_start_id + page_number
        objects.append(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 {font_id} 0 R >> >> "
                f"/Contents {content_id} 0 R >>"
            ).encode()
        )

    objects.append(
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    )
    for text in page_texts:
        stream = b"BT /F1 12 Tf 72 720 Td (" + text + b") Tj ET"
        objects.append(
            f"<< /Length {len(stream)} >>\nstream\n".encode()
            + stream
            + b"\nendstream"
        )

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for object_number, content in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{object_number} 0 obj\n".encode())
        pdf.extend(content)
        pdf.extend(b"\nendobj\n")

    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n".encode())
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010} 00000 n \n".encode())
    pdf.extend(
        (
            f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode()
    )
    return bytes(pdf)


class DocumentApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.database_path = database.DATABASE_PATH
        self.documents_dir = documents.DOCUMENTS_DIR
        database.DATABASE_PATH = root / "documind.db"
        documents.DOCUMENTS_DIR = root / "documents"
        documents.DOCUMENTS_DIR.mkdir()
        database.initialize_database()

        self.vector_store = {}
        self.app = FastAPI()
        self.app.include_router(documents.router)
        self.client = TestClient(self.app)

        self._start_patch(
            patch.object(
                documents,
                "generate_embedding",
                new=AsyncMock(return_value=[0.1, 0.2]),
            )
        )
        self._start_patch(patch.object(documents, "add_chunks", self.add_chunks))
        self._start_patch(patch.object(documents, "search_chunks", self.search_chunks))
        self._start_patch(
            patch.object(documents, "get_document_chunks", self.get_document_chunks)
        )
        self._start_patch(
            patch.object(
                documents,
                "delete_document_chunks",
                self.delete_document_chunks,
            )
        )
        self._start_patch(
            patch.object(
                documents,
                "restore_document_chunks",
                self.restore_document_chunks,
            )
        )

    def tearDown(self):
        database.DATABASE_PATH = self.database_path
        documents.DOCUMENTS_DIR = self.documents_dir
        self.temp_dir.cleanup()

    def _start_patch(self, patcher):
        patcher.start()
        self.addCleanup(patcher.stop)

    def add_chunks(self, document_id, filename, chunks, embeddings, page_numbers=None):
        page_numbers = page_numbers or [None] * len(chunks)
        records = []
        for index, (chunk, embedding, page_number) in enumerate(
            zip(chunks, embeddings, page_numbers)
        ):
            metadata = {
                "document_id": document_id,
                "filename": filename,
                "chunk_index": index,
            }
            if page_number is not None:
                metadata["page_number"] = page_number
            records.append({
                "id": f"{document_id}_{index}",
                "document": chunk,
                "embedding": embedding,
                "metadata": metadata,
            })
        self.vector_store[document_id] = records
        return len(records)

    def search_chunks(self, query_embedding: list[float], n_results=5):
        if not query_embedding:
            return {"documents": [[]], "metadatas": [[]], "distances": [[]]}
        records = [
            record
            for chunks in self.vector_store.values()
            for record in chunks
        ][:n_results]
        return {
            "documents": [[record["document"] for record in records]],
            "metadatas": [[record["metadata"] for record in records]],
            "distances": [[0.1 for _ in records]],
        }

    def get_document_chunks(self, document_id):
        records = self.vector_store.get(document_id, [])
        return {
            "ids": [record["id"] for record in records],
            "documents": [record["document"] for record in records],
            "embeddings": [record["embedding"] for record in records],
            "metadatas": [record["metadata"] for record in records],
        }

    def delete_document_chunks(self, document_id):
        self.vector_store.pop(document_id, None)

    def restore_document_chunks(self, backup):
        if not backup["ids"]:
            return
        document_id = backup["metadatas"][0]["document_id"]
        self.vector_store[document_id] = [
            {
                "id": record_id,
                "document": content,
                "embedding": embedding,
                "metadata": metadata,
            }
            for record_id, content, embedding, metadata in zip(
                backup["ids"],
                backup["documents"],
                backup["embeddings"],
                backup["metadatas"],
            )
        ]

    def upload_text(self, name="notes.txt"):
        return self.client.post(
            "/api/documents/upload",
            files={"file": (name, b"Local document text for testing.", "text/plain")},
        )

    def test_upload_search_ask_list_stats_and_delete(self):
        upload = self.upload_text()
        self.assertEqual(upload.status_code, 200, upload.text)
        uploaded = upload.json()
        document_id = uploaded["document_id"]
        record = database.get_document(document_id)
        self.assertIsNotNone(record)
        self.assertEqual(record["file_size"], len(b"Local document text for testing."))
        self.assertEqual(record["chunks_count"], 1)
        self.assertTrue(
            (documents.DOCUMENTS_DIR / f"{document_id}.extracted.txt").exists()
        )

        listing = self.client.get("/api/documents")
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.json()["documents"][0]["id"], document_id)

        stats = self.client.get("/api/documents/stats")
        self.assertEqual(stats.json(), {"documents": 1, "questions": 0, "chunks": 1})

        search = self.client.post(
            "/api/documents/search",
            json={"query": "local text"},
        )
        self.assertEqual(search.status_code, 200)
        self.assertEqual(search.json()["results_found"], 1)

        with patch.object(
            documents.httpx,
            "AsyncClient",
            return_value=FakeOllamaClient(),
        ):
            answer = self.client.post(
                "/api/documents/ask",
                json={"query": "What does this document contain?"},
            )
        self.assertEqual(answer.status_code, 200, answer.text)
        self.assertEqual(answer.json()["answer"], "The answer is in the document.")
        self.assertEqual(len(answer.json()["sources"]), 1)
        self.assertEqual(
            self.client.get("/api/documents/stats").json()["questions"],
            1,
        )

        deleted = self.client.delete(f"/api/documents/{document_id}")
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertIsNone(database.get_document(document_id))
        self.assertNotIn(document_id, self.vector_store)
        self.assertFalse((documents.DOCUMENTS_DIR / f"{document_id}.txt").exists())
        self.assertFalse(
            (documents.DOCUMENTS_DIR / f"{document_id}.extracted.txt").exists()
        )

    def test_failed_ollama_request_is_not_logged(self):
        upload = self.upload_text()
        document_id = upload.json()["document_id"]

        with patch.object(
            documents.httpx,
            "AsyncClient",
            return_value=FakeOllamaClient(httpx.ConnectError("offline")),
        ):
            response = self.client.post(
                "/api/documents/ask",
                json={"query": "A question that cannot be answered now"},
            )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            self.client.get("/api/documents/stats").json()["questions"],
            0,
        )
        self.client.delete(f"/api/documents/{document_id}")

    def test_pdf_page_numbers_are_stored_with_each_chunk(self):
        response = self.client.post(
            "/api/documents/upload",
            files={
                "file": ("pages.pdf", make_two_page_pdf(), "application/pdf")
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        document_id = response.json()["document_id"]
        records = self.vector_store[document_id]
        self.assertEqual(
            [record["metadata"]["page_number"] for record in records],
            [1, 2],
        )
        self.assertEqual(database.get_document(document_id)["page_count"], 2)

    def test_docx_upload_extracts_and_stores_text(self):
        source = WordDocument()
        source.add_paragraph("Text extracted from a DOCX test file.")
        file_buffer = BytesIO()
        source.save(file_buffer)

        response = self.client.post(
            "/api/documents/upload",
            files={
                "file": (
                    "notes.docx",
                    file_buffer.getvalue(),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        document_id = response.json()["document_id"]
        self.assertEqual(
            database.get_document(document_id)["character_count"],
            len("Text extracted from a DOCX test file."),
        )

    def test_upload_reports_ollama_embedding_failure_and_cleans_up(self):
        documents.generate_embedding.side_effect = httpx.ConnectError("offline")
        response = self.upload_text()

        self.assertEqual(response.status_code, 503)
        self.assertEqual(database.get_statistics()["documents"], 0)
        self.assertEqual(self.vector_store, {})
        self.assertEqual(list(documents.DOCUMENTS_DIR.iterdir()), [])

    def test_search_with_no_indexed_documents_returns_empty_results(self):
        response = self.client.post(
            "/api/documents/search",
            json={"query": "anything"},
        )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["results_found"], 0)

    def test_upload_rejects_unsupported_and_oversized_files(self):
        unsupported = self.client.post(
            "/api/documents/upload",
            files={"file": ("notes.csv", b"a,b", "text/csv")},
        )
        self.assertEqual(unsupported.status_code, 400)

        oversized = self.client.post(
            "/api/documents/upload",
            files={
                "file": (
                    "large.txt",
                    b"a" * (20 * 1024 * 1024 + 1),
                    "text/plain",
                )
            },
        )
        self.assertEqual(oversized.status_code, 413)
        self.assertEqual(database.get_statistics()["documents"], 0)

    def test_delete_restores_files_and_vectors_if_sqlite_delete_fails(self):
        response = self.upload_text()
        document_id = response.json()["document_id"]
        original_path = documents.DOCUMENTS_DIR / f"{document_id}.txt"
        original_contents = original_path.read_bytes()

        with patch.object(
            documents,
            "delete_document_record",
            side_effect=RuntimeError("database unavailable"),
        ):
            deleted = self.client.delete(f"/api/documents/{document_id}")

        self.assertEqual(deleted.status_code, 500)
        self.assertEqual(original_path.read_bytes(), original_contents)
        self.assertIn(document_id, self.vector_store)
        self.assertIsNotNone(database.get_document(document_id))

    def test_chroma_metadata_recovery_is_idempotent(self):
        document_id = str(uuid.uuid4())
        original = documents.DOCUMENTS_DIR / f"{document_id}.pdf"
        extracted = documents.DOCUMENTS_DIR / f"{document_id}.txt"
        original.write_bytes(b"existing pdf")
        extracted.write_text("Recovered text.", encoding="utf-8")
        chunks = ["Recovered text, first chunk.", "Recovered text, second chunk."]
        metadatas = [
            {
                "document_id": document_id,
                "filename": "recovered.pdf",
                "page_number": page,
                "chunk_index": page - 1,
            }
            for page in (1, 2)
        ]

        with patch.object(
            documents,
            "get_all_document_chunks",
            return_value={"documents": chunks, "metadatas": metadatas},
        ):
            documents.sync_chroma_documents()
            documents.sync_chroma_documents()

        recovered = database.get_document(document_id)
        self.assertIsNotNone(recovered)
        self.assertEqual(recovered["filename"], "recovered.pdf")
        self.assertEqual(recovered["page_count"], 2)
        self.assertEqual(recovered["chunks_count"], 2)
        self.assertEqual(database.get_statistics()["documents"], 1)


if __name__ == "__main__":
    unittest.main()
