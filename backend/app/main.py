import asyncio
import logging
import mimetypes
import uuid
import warnings
from contextlib import asynccontextmanager

warnings.filterwarnings("ignore", message=".*The httpx module is deprecated.*")
from datetime import datetime, timezone
from pathlib import Path
from typing import AsyncGenerator

import aiofiles
import cloudinary
import cloudinary.uploader
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .config import ROOT_DIR, SUPPORTED_LANGUAGES, UPLOADS_DIR, settings
from .db import db_manager
from .models import (
    ChatMessageOut,
    ChatRequest,
    LanguageOption,
    SearchHit,
    SearchResponse,
    SummaryRequest,
    UrlIngestRequest,
    VideoDetail,
    VideoListItem,
    serialize_doc,
)
from .services.llm_service import answer_strict_video_question, generate_video_summary
from .services.pipeline import process_uploaded_video, process_url_video
from .services.rag_service import delete_video_index, retrieve_relevant_chunks, search_video_timestamps
from .utils import extract_youtube_id

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

ALLOWED_VIDEO_EXTENSIONS = {
    ".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".mpeg", ".mpg", ".flv", ".3gp", ".mp3", ".wav", ".m4a"
}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await db_manager.connect()
    yield
    await db_manager.close()


app = FastAPI(
    title="AI Video Assistant API",
    version="1.0.0",
    lifespan=lifespan,
)

origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Range", "Accept-Ranges", "Content-Length"],
)


@app.get("/api/health")
async def health_check():
    db_ok = False
    try:
        await db_manager.get_db().command("ping")
        db_ok = True
    except Exception:
        db_ok = False
    return {
        "status": "ok",
        "mongodb": db_ok,
        "groq_configured": bool(settings.GROQ_API_KEY),
        "weaviate_configured": bool(settings.WEAVIATE_API_KEY),
        "max_upload_bytes": settings.MAX_UPLOAD_BYTES,
    }


@app.get("/api/languages", response_model=list[LanguageOption])
async def list_languages():
    return SUPPORTED_LANGUAGES


@app.get("/api/videos", response_model=list[VideoListItem])
async def list_videos():
    db = db_manager.get_db()
    projection = {
        "title": 1,
        "source_type": 1,
        "status": 1,
        "progress": 1,
        "stage": 1,
        "duration_seconds": 1,
        "thumbnail_url": 1,
        "created_at": 1,
    }
    docs = await db.videos.find({}, projection).sort("created_at", -1).to_list(length=100)
    return [serialize_doc(d) for d in docs]


@app.get("/api/videos/{video_id}", response_model=VideoDetail)
async def get_video(video_id: str):
    db = db_manager.get_db()
    doc = await db.videos.find_one({"_id": video_id})
    if not doc:
        raise HTTPException(status_code=404, detail="Video not found")
    doc.pop("local_file_path", None)
    doc.pop("full_transcript", None)
    return serialize_doc(doc)


@app.post("/api/videos/upload", response_model=VideoDetail)
async def upload_video(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    language: str = Form("en"),
    title: str = Form(""),
):
    filename = file.filename or "uploaded_video.mp4"
    ext = Path(filename).suffix.lower() or ".mp4"
    if ext not in ALLOWED_VIDEO_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Supported: MP4, MOV, MKV, WebM, AVI, M4V, MP3, WAV.",
        )

    video_id = str(uuid.uuid4())
    safe_path = UPLOADS_DIR / f"{video_id}{ext}"
    display_title = title.strip() or Path(filename).stem.replace("_", " ").replace("-", " ").strip() or "Uploaded Video"

    total_bytes = 0
    chunk_size = 1024 * 1024  # 1 MB streaming chunks so 1 GB uploads never exhaust RAM

    try:
        async with aiofiles.open(safe_path, "wb") as out_file:
            while True:
                chunk = await file.read(chunk_size)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > settings.MAX_UPLOAD_BYTES:
                    await out_file.close()
                    safe_path.unlink(missing_ok=True)
                    raise HTTPException(
                        status_code=413,
                        detail="File exceeds maximum allowed size of 1 GB.",
                    )
                await out_file.write(chunk)
    except HTTPException:
        raise
    except Exception as exc:
        safe_path.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"Failed to save upload: {exc}") from exc
    finally:
        await file.close()

    now = datetime.now(timezone.utc)
    doc = {
        "_id": video_id,
        "title": display_title,
        "source_type": "upload",
        "source_url": None,
        "youtube_id": None,
        "playback_url": f"/api/videos/{video_id}/stream",
        "local_file_path": str(safe_path),
        "cloudinary_public_id": None,
        "thumbnail_url": None,
        "duration_seconds": 0.0,
        "file_size_bytes": total_bytes,
        "detected_language": None,
        "status": "processing",
        "progress": 5,
        "stage": "Upload complete, queued for processing",
        "error": None,
        "transcript_segments": [],
        "full_transcript": "",
        "summaries": {},
        "suggested_questions": [],
        "created_at": now,
        "updated_at": now,
    }

    db = db_manager.get_db()
    await db.videos.insert_one(doc)
    background_tasks.add_task(process_uploaded_video, video_id, safe_path, display_title, language)

    response_doc = dict(doc)
    response_doc.pop("local_file_path", None)
    response_doc.pop("full_transcript", None)
    return serialize_doc(response_doc)


@app.post("/api/videos/url", response_model=VideoDetail)
async def ingest_video_url(payload: UrlIngestRequest, background_tasks: BackgroundTasks):
    url = payload.url.strip()
    if not url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="Please enter a valid http:// or https:// video URL.")

    youtube_id = extract_youtube_id(url)
    source_type = "youtube" if youtube_id else "url"
    video_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)

    doc = {
        "_id": video_id,
        "title": (payload.title or "").strip() or ("YouTube Video" if youtube_id else "Video from URL"),
        "source_type": source_type,
        "source_url": url,
        "youtube_id": youtube_id,
        "playback_url": url if not youtube_id else None,
        "local_file_path": None,
        "cloudinary_public_id": None,
        "thumbnail_url": f"https://img.youtube.com/vi/{youtube_id}/hqdefault.jpg" if youtube_id else None,
        "duration_seconds": 0.0,
        "file_size_bytes": None,
        "detected_language": None,
        "status": "processing",
        "progress": 5,
        "stage": "Queued URL extraction",
        "error": None,
        "transcript_segments": [],
        "full_transcript": "",
        "summaries": {},
        "suggested_questions": [],
        "created_at": now,
        "updated_at": now,
    }

    db = db_manager.get_db()
    await db.videos.insert_one(doc)
    background_tasks.add_task(process_url_video, video_id, url, payload.title, payload.language)

    response_doc = dict(doc)
    response_doc.pop("local_file_path", None)
    response_doc.pop("full_transcript", None)
    return serialize_doc(response_doc)


@app.get("/api/videos/{video_id}/stream")
async def stream_video(video_id: str, request: Request):
    db = db_manager.get_db()
    doc = await db.videos.find_one({"_id": video_id}, {"local_file_path": 1})
    if not doc or not doc.get("local_file_path"):
        raise HTTPException(status_code=404, detail="Local video stream not found")

    file_path = Path(doc["local_file_path"])
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Video file is missing from storage")

    file_size = file_path.stat().st_size
    content_type, _ = mimetypes.guess_type(str(file_path))
    media_type = content_type or "video/mp4"

    range_header = request.headers.get("range")
    start = 0
    end = file_size - 1
    status_code = 200

    if range_header and range_header.startswith("bytes="):
        status_code = 206
        byte_range = range_header.replace("bytes=", "").split(",")[0].strip()
        parts = byte_range.split("-")
        if parts[0]:
            start = int(parts[0])
        if len(parts) > 1 and parts[1]:
            end = min(int(parts[1]), file_size - 1)
        if start >= file_size or start > end:
            raise HTTPException(status_code=416, detail="Requested range not satisfiable")

    content_length = (end - start) + 1

    async def file_iterator() -> AsyncGenerator[bytes, None]:
        chunk_sz = 1024 * 1024
        remaining = content_length
        async with aiofiles.open(file_path, "rb") as f:
            await f.seek(start)
            while remaining > 0:
                to_read = min(chunk_sz, remaining)
                data = await f.read(to_read)
                if not data:
                    break
                remaining -= len(data)
                yield data

    headers = {
        "Accept-Ranges": "bytes",
        "Content-Length": str(content_length),
    }
    if status_code == 206:
        headers["Content-Range"] = f"bytes {start}-{end}/{file_size}"

    return StreamingResponse(file_iterator(), status_code=status_code, media_type=media_type, headers=headers)


@app.post("/api/videos/{video_id}/summary")
async def get_or_generate_summary(video_id: str, payload: SummaryRequest):
    db = db_manager.get_db()
    doc = await db.videos.find_one({"_id": video_id})
    if not doc:
        raise HTTPException(status_code=404, detail="Video not found")
    if doc.get("status") != "ready":
        raise HTTPException(status_code=400, detail="Video is still processing")

    lang = (payload.language or "en").lower()
    existing_summaries = doc.get("summaries") or {}
    if lang in existing_summaries and not payload.force_regenerate:
        return existing_summaries[lang]

    segments = doc.get("transcript_segments") or []
    summary_doc, suggested_questions = await generate_video_summary(
        video_title=doc.get("title", "Video"),
        duration_seconds=float(doc.get("duration_seconds") or 0.0),
        segments=segments,
        language_code=lang,
    )

    update_fields: dict = {
        f"summaries.{lang}": summary_doc,
        "updated_at": datetime.now(timezone.utc),
    }
    if suggested_questions and not doc.get("suggested_questions"):
        update_fields["suggested_questions"] = suggested_questions

    await db.videos.update_one({"_id": video_id}, {"$set": update_fields})
    return summary_doc


@app.get("/api/videos/{video_id}/search", response_model=SearchResponse)
async def search_timestamps(video_id: str, q: str = Query(..., min_length=1)):
    db = db_manager.get_db()
    doc = await db.videos.find_one({"_id": video_id}, {"status": 1, "transcript_segments": 1})
    if not doc:
        raise HTTPException(status_code=404, detail="Video not found")
    if doc.get("status") != "ready":
        raise HTTPException(status_code=400, detail="Video is still processing")

    hits = await search_video_timestamps(video_id, doc.get("transcript_segments") or [], q)
    return SearchResponse(query=q, hits=[SearchHit(**h) for h in hits])


@app.get("/api/videos/{video_id}/chat", response_model=list[ChatMessageOut])
async def get_chat_history(video_id: str):
    db = db_manager.get_db()
    docs = await db.chat_messages.find({"video_id": video_id}).sort("created_at", 1).to_list(length=200)
    return [serialize_doc(d) for d in docs]


@app.post("/api/videos/{video_id}/chat", response_model=ChatMessageOut)
async def send_chat_message(video_id: str, payload: ChatRequest):
    question = payload.message.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Message cannot be empty")

    db = db_manager.get_db()
    doc = await db.videos.find_one({"_id": video_id})
    if not doc:
        raise HTTPException(status_code=404, detail="Video not found")
    if doc.get("status") != "ready":
        raise HTTPException(status_code=400, detail="Please wait until video processing completes.")

    now = datetime.now(timezone.utc)
    user_msg = {
        "_id": str(uuid.uuid4()),
        "video_id": video_id,
        "role": "user",
        "content": question,
        "citations": [],
        "refused": False,
        "created_at": now,
    }
    await db.chat_messages.insert_one(user_msg)

    history_docs = await db.chat_messages.find({"video_id": video_id}).sort("created_at", 1).to_list(length=40)
    retrieved_chunks = await retrieve_relevant_chunks(video_id, question, top_k=6)

    result = await answer_strict_video_question(
        video_title=doc.get("title", "Video"),
        duration_seconds=float(doc.get("duration_seconds") or 0.0),
        segments=doc.get("transcript_segments") or [],
        retrieved_chunks=retrieved_chunks,
        chat_history=history_docs[:-1],
        user_question=question,
    )

    assistant_msg = {
        "_id": str(uuid.uuid4()),
        "video_id": video_id,
        "role": "assistant",
        "content": result["answer"],
        "citations": result["citations"],
        "refused": result["refused"],
        "created_at": datetime.now(timezone.utc),
    }
    await db.chat_messages.insert_one(assistant_msg)
    return serialize_doc(assistant_msg)


@app.delete("/api/videos/{video_id}/chat")
async def clear_chat_history(video_id: str):
    db = db_manager.get_db()
    await db.chat_messages.delete_many({"video_id": video_id})
    return {"cleared": True}


@app.delete("/api/videos/{video_id}")
async def delete_video(video_id: str):
    db = db_manager.get_db()
    doc = await db.videos.find_one({"_id": video_id})
    if not doc:
        raise HTTPException(status_code=404, detail="Video not found")

    local_path = doc.get("local_file_path")
    if local_path:
        Path(local_path).unlink(missing_ok=True)

    cloud_pid = doc.get("cloudinary_public_id")
    if cloud_pid and settings.CLOUDINARY_CLOUD_NAME:
        try:
            cloudinary.config(
                cloud_name=settings.CLOUDINARY_CLOUD_NAME,
                api_key=settings.CLOUDINARY_API_KEY,
                api_secret=settings.CLOUDINARY_API_SECRET,
                secure=True,
            )
            await asyncio.to_thread(cloudinary.uploader.destroy, cloud_pid, resource_type="video")
        except Exception as exc:
            logger.warning("Cloudinary delete skipped for %s: %s", video_id, exc)

    await db.videos.delete_one({"_id": video_id})
    await db.chat_messages.delete_many({"video_id": video_id})
    await delete_video_index(video_id)
    return {"deleted": True}


FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"
if FRONTEND_DIST.exists() and (FRONTEND_DIST / "index.html").exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found")
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(FRONTEND_DIST / "index.html"))
