
const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";

async function throwResponseError(response: Response, fallback: string): Promise<never> {
  let detail = fallback;

  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string" && body.detail.trim()) {
      detail = body.detail;
    }
  } catch {
    detail = `${fallback} (HTTP ${response.status})`;
  }

  throw new Error(detail);
}

export interface UploadResponse {
  status: string;
  message: string;
  document_id: string;
  filename: string;
  file_type: string;
  character_count: number;
  page_count: number | null;
  chunks_created: number;
  embeddings_created: number;
  chunks_stored: number;
  text_preview: string;
}

export interface DocumentSource {
  filename: string;
  document_id: string;
  page_number: number | null;
}

export interface AskResponse {
  status: string;
  model: string;
  question: string;
  answer: string;
  sources: DocumentSource[];
}

export interface DocumentRecord {
  id: string;
  filename: string;
  file_type: string;
  file_size: number;
  character_count: number;
  page_count: number | null;
  chunks_count: number;
  uploaded_at: string;
}

export interface DocumentStatistics {
  documents: number;
  questions: number;
  chunks: number;
}

export async function uploadDocument(file: File): Promise<UploadResponse> {
  const formData = new FormData();
  formData.append("file", file);

  const response = await fetch(`${API_BASE_URL}/api/documents/upload`, {
    method: "POST",
    body: formData,
  });

  if (!response.ok) {
    await throwResponseError(response, "Document upload failed.");
  }

  return response.json();
}

export async function getDocuments(): Promise<DocumentRecord[]> {
  const response = await fetch(`${API_BASE_URL}/api/documents`);
  if (!response.ok) {
    await throwResponseError(response, "Could not load documents.");
  }

  const body = (await response.json()) as { documents: DocumentRecord[] };
  return body.documents;
}

export async function deleteDocument(documentId: string): Promise<void> {
  const response = await fetch(
    `${API_BASE_URL}/api/documents/${encodeURIComponent(documentId)}`,
    { method: "DELETE" },
  );
  if (!response.ok) {
    await throwResponseError(response, "Could not delete the document.");
  }
}

export async function getStatistics(): Promise<DocumentStatistics> {
  const response = await fetch(`${API_BASE_URL}/api/documents/stats`);
  if (!response.ok) {
    await throwResponseError(response, "Could not load dashboard statistics.");
  }

  return response.json();
}

export async function askDocuments(
  query: string,
  topK: number = 5
): Promise<AskResponse> {
  const response = await fetch(`${API_BASE_URL}/api/documents/ask`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      query,
      top_k: topK,
    }),
  });
  if (!response.ok) {
    await throwResponseError(response, "Could not get an AI response.");
  }

  return response.json();
}

export async function checkBackend() {
  const response = await fetch(`${API_BASE_URL}/api/health`);

  if (!response.ok) {
    await throwResponseError(response, "Backend is not responding.");
  }

  return response.json();
}
