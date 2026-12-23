import { useCallback, useEffect, useState } from "react";
import {
  deleteDocument,
  getDocuments,
  uploadDocument,
  type DocumentRecord,
  type UploadResponse,
} from "../services/api";

interface DocumentsProps {
  onDataChanged: () => Promise<void>;
}

const MAX_FILE_SIZE = 20 * 1024 * 1024;

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatUploadDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Unknown date" : date.toLocaleString();
}

function Documents({ onDataChanged }: DocumentsProps) {
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [result, setResult] = useState<UploadResponse | null>(null);
  const [documents, setDocuments] = useState<DocumentRecord[]>([]);
  const [loadingDocuments, setLoadingDocuments] = useState(true);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [fileInputKey, setFileInputKey] = useState(0);
  const [error, setError] = useState("");
  const [listError, setListError] = useState("");
  const [success, setSuccess] = useState("");

  const refreshDocuments = useCallback(async () => {
    try {
      setDocuments(await getDocuments());
      setListError("");
    } catch (loadError) {
      setListError(
        loadError instanceof Error
          ? loadError.message
          : "Could not load documents.",
      );
    } finally {
      setLoadingDocuments(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    getDocuments()
      .then((loadedDocuments) => {
        if (active) {
          setDocuments(loadedDocuments);
          setListError("");
        }
      })
      .catch((loadError: unknown) => {
        if (active) {
          setListError(
            loadError instanceof Error
              ? loadError.message
              : "Could not load documents.",
          );
        }
      })
      .finally(() => {
        if (active) setLoadingDocuments(false);
      });

    return () => {
      active = false;
    };
  }, []);

  async function handleUpload() {
    if (!file || uploading) return;

    setUploading(true);
    setError("");
    setSuccess("");
    setResult(null);

    try {
      const response = await uploadDocument(file);
      setResult(response);
      setSuccess(`${response.filename} was added to your library.`);
      setFile(null);
      setFileInputKey((key) => key + 1);
      await Promise.all([refreshDocuments(), onDataChanged()]);
    } catch (uploadError) {
      setError(
        uploadError instanceof Error
          ? uploadError.message
          : "Document upload failed.",
      );
    } finally {
      setUploading(false);
    }
  }

  async function handleDelete(document: DocumentRecord) {
    if (deletingId) return;
    if (!window.confirm(`Delete "${document.filename}" and its indexed data?`)) {
      return;
    }

    setDeletingId(document.id);
    setError("");
    setSuccess("");
    try {
      await deleteDocument(document.id);
      setDocuments((current) =>
        current.filter((item) => item.id !== document.id),
      );
      setSuccess(`${document.filename} and its indexed data were deleted.`);
      await Promise.all([refreshDocuments(), onDataChanged()]);
    } catch (deleteError) {
      setError(
        deleteError instanceof Error
          ? deleteError.message
          : "Document deletion failed.",
      );
    } finally {
      setDeletingId(null);
    }
  }

  return (
    <div className="documents-page">
      <div className="section-heading">
        <div>
          <h2>Document Library</h2>
          <p>Upload documents to your local AI knowledge base.</p>
        </div>
      </div>

      <div className="upload-card">
        <div className="upload-icon">↑</div>

        <h3>Upload a document</h3>

        <p>
          Select a PDF, Word document, or text file.
          Maximum size: 20 MB.
        </p>

        <input
          key={fileInputKey}
          type="file"
          accept=".pdf,.docx,.txt"
          onChange={(event) => {
            const selectedFile = event.target.files?.[0] ?? null;
            setResult(null);
            setSuccess("");
            setError("");
            if (selectedFile && selectedFile.size > MAX_FILE_SIZE) {
              setFile(null);
              setError("File size cannot exceed 20 MB.");
              return;
            }
            setFile(selectedFile);
          }}
        />

        {file && (
          <p className="selected-file">
            Selected: {file.name} ({formatFileSize(file.size)})
          </p>
        )}

        <button
          className="upload-button"
          onClick={handleUpload}
          disabled={uploading || !file}
        >
          {uploading ? "Processing document..." : "Upload document"}
        </button>

        {uploading && (
          <p className="upload-progress">
            Extracting text, creating embeddings and indexing...
          </p>
        )}

        {error && (
          <div className="upload-error" role="alert">{error}</div>
        )}

        {success && (
          <div className="status-message success" role="status">{success}</div>
        )}

        {result && (
          <div className="upload-success">
            <h3>Document processed successfully!</h3>
            <p><strong>File:</strong> {result.filename}</p>
            <p><strong>Characters:</strong> {result.character_count}</p>
            <p><strong>Chunks created:</strong> {result.chunks_created}</p>
            <p><strong>Embeddings:</strong> {result.embeddings_created}</p>
            <p><strong>Chunks stored:</strong> {result.chunks_stored}</p>
          </div>
        )}
      </div>

      <div className="library-section">
        <div className="section-heading">
          <div>
            <h2>Your documents</h2>
            <p>Files and text chunks stored in this local workspace.</p>
          </div>
          <button
            className="secondary-button"
            onClick={() => void refreshDocuments()}
            disabled={loadingDocuments}
          >
            {loadingDocuments ? "Refreshing..." : "Refresh"}
          </button>
        </div>

        {listError && (
          <div className="status-message error" role="alert">{listError}</div>
        )}

        {loadingDocuments ? (
          <div className="empty-state">Loading your documents...</div>
        ) : documents.length === 0 ? (
          <div className="empty-state">
            <span className="empty-state-icon">▤</span>
            <h3>No documents yet</h3>
            <p>Upload a PDF, Word document, or text file to get started.</p>
          </div>
        ) : (
          <div className="document-list">
            {documents.map((document) => (
              <article className="document-row" key={document.id}>
                <div className="document-type-icon">
                  {document.file_type.replace(".", "").toUpperCase()}
                </div>
                <div className="document-details">
                  <h3>{document.filename}</h3>
                  <p>
                    {formatFileSize(document.file_size)}
                    {" · "}
                    {formatUploadDate(document.uploaded_at)}
                    {" · "}
                    {document.chunks_count} chunks
                  </p>
                </div>
                <button
                  className="delete-button"
                  onClick={() => void handleDelete(document)}
                  disabled={deletingId !== null}
                  aria-label={`Delete ${document.filename}`}
                >
                  {deletingId === document.id ? "Deleting..." : "Delete"}
                </button>
              </article>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

export default Documents;
