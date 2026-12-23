
from pathlib import Path
import chromadb

BASE_DIR = Path(__file__).resolve().parent.parent
CHROMA_DIR = BASE_DIR / "data" / "chroma"

client = chromadb.PersistentClient(
    path=str(CHROMA_DIR)
)

collection = client.get_or_create_collection(
    name="documind_documents",
    metadata={"hnsw:space": "cosine"}
)


def add_chunks(
    document_id: str,
    filename: str,
    chunks: list[str],
    embeddings: list[list[float]],
    page_numbers: list[int | None] | None = None
):
    if len(chunks) != len(embeddings):
        raise ValueError("Each chunk must have one embedding")

    if not chunks:
        return 0

    if page_numbers is None:
        page_numbers = [None] * len(chunks)

    if len(chunks) != len(page_numbers):
        raise ValueError("Each chunk must have one page number")

    ids = [
        f"{document_id}_{i}"
        for i in range(len(chunks))
    ]

    metadatas = []

    for i, page_number in enumerate(page_numbers):
        metadata = {
            "document_id": document_id,
            "filename": filename,
            "chunk_index": i
        }

        if page_number is not None:
            metadata["page_number"] = page_number

        metadatas.append(metadata)

    collection.upsert(
        ids=ids,
        documents=chunks,
        embeddings=embeddings,
        metadatas=metadatas
    )

    return len(chunks)


def search_chunks(
    query_embedding: list[float],
    n_results: int = 5
):
    if collection.count() == 0:
        return {
            "documents": [[]],
            "metadatas": [[]],
            "distances": [[]]
        }

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=min(n_results, collection.count())
    )

    return results


def get_all_document_chunks():
    return collection.get(include=["documents", "metadatas"])


def get_document_chunks(document_id: str):
    return collection.get(
        where={"document_id": document_id},
        include=["documents", "metadatas", "embeddings"]
    )


def delete_document_chunks(document_id: str):
    collection.delete(where={"document_id": document_id})


def restore_document_chunks(chunks):
    if not chunks["ids"]:
        return

    embeddings = [
        embedding.tolist() if hasattr(embedding, "tolist") else list(embedding)
        for embedding in chunks["embeddings"]
    ]
    collection.upsert(
        ids=chunks["ids"],
        documents=chunks["documents"],
        embeddings=embeddings,
        metadatas=chunks["metadatas"]
    )
