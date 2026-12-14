# Veloce AI — AI Video Assistant

Upload videos up to **1 GB** or paste a **YouTube / video URL** to extract speech transcripts, search exact timestamps, generate summaries in **12+ languages**, and chat with a **strictly video-grounded AI assistant**.

## Stack

- **Frontend:** React 19, Vite, Tailwind CSS v4, Lucide Icons
- **Backend:** FastAPI (Python 3.13), Uvicorn, streamed 1 GB uploads + HTTP Range video playback
- **Transcription:** Groq Whisper (`whisper-large-v3-turbo`) + YouTube Transcript API + `yt-dlp` + bundled `ffmpeg` (`imageio-ffmpeg`)
- **LLM & Strict RAG:** Groq (`llama-3.3-70b-versatile`) + Hybrid TF-IDF/BM25 + optional Weaviate Cloud sync
- **Database & Media:** MongoDB Atlas (`motor`), optional Cloudinary for videos <= 95 MB (local HTTP Range streaming for up to 1 GB)

## Local Development

### 1. Backend

```powershell
cd backend
.\.venv\Scripts\python.exe run.py
```

Or with `uvicorn` directly (scoping `--reload-dir app` so `.venv` and `storage` do not trigger reload loops):

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir app
```

### 2. Frontend

```powershell
cd frontend
npm run dev
```

Open `http://localhost:5173`.

## Production Hosting (Single-Server Mode)

Build the React app once (`npm run build` inside `frontend/`). FastAPI automatically serves `frontend/dist` at `/` alongside `/api/*`:

```powershell
cd frontend
npm run build
cd ..\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```
