# DocuMind

DocuMind is a local document assistant with a React/TypeScript frontend and a
FastAPI backend. Document files, SQLite metadata, and ChromaDB vectors stay on
the local machine. Ollama provides chat answers and document embeddings.

## Run locally

Start the backend from the `backend` directory:

```powershell
.\venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload
```

In another terminal, start the frontend from the `frontend` directory:

```powershell
npm run dev
```

The backend reads its Ollama URL and model names from `backend/.env`. Ollama
must be running locally with the configured chat and embedding models available.
The default models are `qwen2.5:3b` and `nomic-embed-text`.

## Validate

Run the frontend type-check/build and lint from `frontend`:

```powershell
npm run build
npm run lint
```

Run backend tests from `backend`:

```powershell
python -m unittest discover -s tests -v
```
