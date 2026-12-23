
from contextlib import contextmanager
import sqlite3
from pathlib import Path
from datetime import datetime, timezone

BASE_DIR = Path(__file__).resolve().parent.parent
DATABASE_DIR = BASE_DIR / "data"
DATABASE_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_PATH = DATABASE_DIR / "documind.db"


@contextmanager
def get_connection():
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database():
    with get_connection() as connection:

        connection.execute("""
            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                file_type TEXT NOT NULL,
                file_size INTEGER NOT NULL,
                character_count INTEGER NOT NULL,
                page_count INTEGER,
                chunks_count INTEGER NOT NULL,
                uploaded_at TEXT NOT NULL
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS ai_questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)


def add_document(
    document_id: str,
    filename: str,
    file_type: str,
    file_size: int,
    character_count: int,
    page_count: int | None,
    chunks_count: int,
    uploaded_at: str | None = None,
):
    with get_connection() as connection:
        cursor = connection.execute("""
            INSERT INTO documents (
                id,
                filename,
                file_type,
                file_size,
                character_count,
                page_count,
                chunks_count,
                uploaded_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO NOTHING
        """, (
            document_id,
            filename,
            file_type,
            file_size,
            character_count,
            page_count,
            chunks_count,
            uploaded_at or datetime.now(timezone.utc).isoformat()
        ))
        return cursor.rowcount > 0


def list_documents():
    with get_connection() as connection:
        rows = connection.execute("""
            SELECT * FROM documents
            ORDER BY uploaded_at DESC
        """).fetchall()

        return [dict(row) for row in rows]


def get_document(document_id: str):
    with get_connection() as connection:
        row = connection.execute(
            "SELECT * FROM documents WHERE id = ?",
            (document_id,)
        ).fetchone()

        return dict(row) if row else None


def delete_document_record(document_id: str):
    with get_connection() as connection:
        cursor = connection.execute(
            "DELETE FROM documents WHERE id = ?",
            (document_id,)
        )

        return cursor.rowcount > 0


def log_question(question: str):
    with get_connection() as connection:
        connection.execute("""
            INSERT INTO ai_questions (question, created_at)
            VALUES (?, ?)
        """, (
            question,
            datetime.now(timezone.utc).isoformat()
        ))


def get_statistics():
    with get_connection() as connection:

        documents = connection.execute(
            "SELECT COUNT(*) FROM documents"
        ).fetchone()[0]

        questions = connection.execute(
            "SELECT COUNT(*) FROM ai_questions"
        ).fetchone()[0]

        chunks = connection.execute(
            "SELECT COALESCE(SUM(chunks_count), 0) FROM documents"
        ).fetchone()[0]

        return {
            "documents": documents,
            "questions": questions,
            "chunks": chunks
        }


# Create the database tables when the module is imported.
initialize_database()
