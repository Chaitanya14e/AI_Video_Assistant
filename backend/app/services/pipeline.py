import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..db import db_manager
from ..utils import extract_youtube_id
from .llm_service import generate_video_summary
from .media_service import (
    cleanup_audio_temp,
    download_url_media,
    extract_audio_chunks,
    extract_url_metadata,
    fetch_youtube_transcript,
    probe_duration,
    upload_to_cloudinary_if_eligible,
)
from .rag_service import index_video_chunks
from .transcription_service import transcribe_audio_chunks

logger = logging.getLogger(__name__)


async def _update_video(video_id: str, **fields: Any) -> None:
    db = db_manager.get_db()
    fields["updated_at"] = datetime.now(timezone.utc)
    await db.videos.update_one({"_id": video_id}, {"$set": fields})


async def _finalize_video(
    video_id: str,
    title: str,
    duration_seconds: float,
    segments: list[dict[str, Any]],
    detected_language: str,
    summary_language: str,
) -> None:
    if not segments:
        raise RuntimeError("No speech or transcript content could be extracted from this video.")

    if duration_seconds <= 0 and segments:
        duration_seconds = float(segments[-1]["end"])

    full_transcript = "\n".join(s["text"] for s in segments if s.get("text"))

    await _update_video(
        video_id,
        progress=80,
        stage="Building RAG vector index",
        duration_seconds=round(duration_seconds, 2),
        detected_language=detected_language,
        transcript_segments=segments,
        full_transcript=full_transcript,
    )

    await index_video_chunks(video_id, title, segments)

    await _update_video(
        video_id,
        progress=90,
        stage="Generating summary",
    )

    summary_doc, suggested_questions = await generate_video_summary(
        video_title=title,
        duration_seconds=duration_seconds,
        segments=segments,
        language_code=summary_language,
    )

    await _update_video(
        video_id,
        status="ready",
        progress=100,
        stage="Ready",
        error=None,
        summaries={summary_language: summary_doc},
        suggested_questions=suggested_questions,
    )


async def process_uploaded_video(
    video_id: str,
    file_path: Path,
    title: str,
    summary_language: str = "en",
) -> None:
    try:
        await _update_video(video_id, status="processing", progress=12, stage="Inspecting video file")
        duration = await probe_duration(file_path)

        await _update_video(
            video_id,
            progress=20,
            stage="Extracting audio stream",
            duration_seconds=round(duration, 2),
        )
        audio_chunks = await extract_audio_chunks(file_path, video_id)

        # Optional Cloudinary upload for files <= 95MB; larger files (up to 1GB) use local Range streaming
        cloud_url, cloud_public_id = await upload_to_cloudinary_if_eligible(file_path, video_id)
        if cloud_url:
            await _update_video(
                video_id,
                playback_url=cloud_url,
                cloudinary_public_id=cloud_public_id,
            )

        async def _progress_cb(pct: int, msg: str) -> None:
            await _update_video(video_id, progress=pct, stage=msg)

        await _update_video(video_id, progress=40, stage="Transcribing speech with Whisper")
        segments, detected_lang = await transcribe_audio_chunks(audio_chunks, on_progress=_progress_cb)

        await _finalize_video(
            video_id=video_id,
            title=title,
            duration_seconds=duration,
            segments=segments,
            detected_language=detected_lang,
            summary_language=summary_language,
        )
    except Exception as exc:
        logger.exception("Error processing uploaded video %s: %s", video_id, exc)
        await _update_video(
            video_id,
            status="failed",
            stage="Failed",
            error=str(exc),
        )
    finally:
        cleanup_audio_temp(video_id)


async def process_url_video(
    video_id: str,
    url: str,
    custom_title: str | None,
    summary_language: str = "en",
) -> None:
    try:
        await _update_video(video_id, status="processing", progress=10, stage="Fetching video metadata")
        meta = await extract_url_metadata(url)
        title = custom_title or meta.get("title") or "Video from URL"
        duration = float(meta.get("duration") or 0.0)
        thumbnail = meta.get("thumbnail")
        youtube_id = extract_youtube_id(url)

        update_fields: dict[str, Any] = {
            "title": title,
            "duration_seconds": round(duration, 2),
            "thumbnail_url": thumbnail,
        }
        if youtube_id:
            update_fields["youtube_id"] = youtube_id
            if not thumbnail:
                update_fields["thumbnail_url"] = f"https://img.youtube.com/vi/{youtube_id}/hqdefault.jpg"
        elif meta.get("direct_url"):
            update_fields["playback_url"] = meta["direct_url"]

        await _update_video(video_id, **update_fields)

        segments: list[dict[str, Any]] = []
        detected_lang = "en"

        if youtube_id:
            await _update_video(video_id, progress=25, stage="Checking YouTube captions")
            yt_res = await fetch_youtube_transcript(youtube_id)
            if yt_res:
                segments, lang = yt_res
                detected_lang = lang or "en"

        if not segments:
            await _update_video(video_id, progress=30, stage="Downloading audio from URL")
            downloaded_media = await download_url_media(url, video_id)
            if duration <= 0:
                duration = await probe_duration(downloaded_media)

            await _update_video(video_id, progress=42, stage="Preparing audio for Whisper")
            audio_chunks = await extract_audio_chunks(downloaded_media, video_id)

            async def _progress_cb(pct: int, msg: str) -> None:
                await _update_video(video_id, progress=pct, stage=msg)

            segments, detected_lang = await transcribe_audio_chunks(audio_chunks, on_progress=_progress_cb)

        await _finalize_video(
            video_id=video_id,
            title=title,
            duration_seconds=duration,
            segments=segments,
            detected_language=detected_lang,
            summary_language=summary_language,
        )
    except Exception as exc:
        logger.exception("Error processing URL video %s: %s", video_id, exc)
        await _update_video(
            video_id,
            status="failed",
            stage="Failed",
            error=str(exc),
        )
    finally:
        cleanup_audio_temp(video_id)
