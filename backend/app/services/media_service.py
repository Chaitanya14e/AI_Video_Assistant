import asyncio
import logging
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Optional

import cloudinary
import cloudinary.uploader
import imageio_ffmpeg
import yt_dlp
from youtube_transcript_api import YouTubeTranscriptApi

from ..config import AUDIO_DIR, settings

logger = logging.getLogger(__name__)


def get_ffmpeg_path() -> str:
    sys_ffmpeg = shutil.which("ffmpeg")
    if sys_ffmpeg:
        return sys_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def _probe_duration_sync(file_path: Path) -> float:
    ffmpeg_exe = get_ffmpeg_path()
    try:
        proc = subprocess.run(
            [ffmpeg_exe, "-i", str(file_path)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        output = proc.stderr or proc.stdout or ""
        match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", output)
        if match:
            h, m, s = int(match.group(1)), int(match.group(2)), float(match.group(3))
            return h * 3600 + m * 60 + s
    except Exception as exc:
        logger.warning("Failed to probe duration for %s: %s", file_path, exc)
    return 0.0


async def probe_duration(file_path: Path) -> float:
    return await asyncio.to_thread(_probe_duration_sync, file_path)


def _extract_audio_chunks_sync(
    media_path: Path,
    video_id: str,
    chunk_seconds: int = 600,
) -> list[tuple[Path, float]]:
    ffmpeg_exe = get_ffmpeg_path()
    out_dir = AUDIO_DIR / video_id
    out_dir.mkdir(parents=True, exist_ok=True)
    pattern = out_dir / "chunk_%04d.mp3"

    cmd = [
        ffmpeg_exe,
        "-y",
        "-i",
        str(media_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-b:a",
        "32k",
        "-f",
        "segment",
        "-segment_time",
        str(chunk_seconds),
        "-reset_timestamps",
        "1",
        str(pattern),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg audio extraction failed: {proc.stderr[-500:]}")

    chunk_files = sorted(out_dir.glob("chunk_*.mp3"))
    if not chunk_files:
        raise RuntimeError("No audio stream found in the uploaded video.")

    chunks_with_offsets: list[tuple[Path, float]] = []
    cumulative_offset = 0.0
    for chunk_file in chunk_files:
        chunks_with_offsets.append((chunk_file, cumulative_offset))
        dur = _probe_duration_sync(chunk_file)
        cumulative_offset += dur if dur > 0 else float(chunk_seconds)

    return chunks_with_offsets


async def extract_audio_chunks(
    media_path: Path,
    video_id: str,
    chunk_seconds: int = 600,
) -> list[tuple[Path, float]]:
    return await asyncio.to_thread(_extract_audio_chunks_sync, media_path, video_id, chunk_seconds)


def _upload_cloudinary_sync(file_path: Path, video_id: str) -> tuple[Optional[str], Optional[str]]:
    if not (settings.CLOUDINARY_CLOUD_NAME and settings.CLOUDINARY_API_KEY and settings.CLOUDINARY_API_SECRET):
        return None, None
    if file_path.stat().st_size > settings.CLOUDINARY_MAX_BYTES:
        return None, None

    try:
        cloudinary.config(
            cloud_name=settings.CLOUDINARY_CLOUD_NAME,
            api_key=settings.CLOUDINARY_API_KEY,
            api_secret=settings.CLOUDINARY_API_SECRET,
            secure=True,
        )
        result = cloudinary.uploader.upload_large(
            str(file_path),
            resource_type="video",
            public_id=f"ai_video_assistant/{video_id}",
            chunk_size=6_000_000,
        )
        return result.get("secure_url"), result.get("public_id")
    except Exception as exc:
        logger.warning("Cloudinary upload skipped/failed for %s: %s", video_id, exc)
        return None, None


async def upload_to_cloudinary_if_eligible(file_path: Path, video_id: str) -> tuple[Optional[str], Optional[str]]:
    return await asyncio.to_thread(_upload_cloudinary_sync, file_path, video_id)


def _fetch_youtube_transcript_sync(youtube_id: str) -> Optional[tuple[list[dict[str, Any]], Optional[str]]]:
    try:
        # Support both youtube-transcript-api v1.x (instance) and v0.6.x (classmethod)
        raw_items = None
        lang_code = "en"
        if hasattr(YouTubeTranscriptApi, "list_transcripts"):
            transcript_list = YouTubeTranscriptApi.list_transcripts(youtube_id)
            try:
                transcript = transcript_list.find_manually_created_transcript(["en", "hi", "es", "fr", "de"])
            except Exception:
                transcript = next(iter(transcript_list))
            lang_code = getattr(transcript, "language_code", "en")
            raw_items = transcript.fetch()
        else:
            api = YouTubeTranscriptApi()
            fetched = api.fetch(youtube_id, languages=["en", "hi", "es", "fr", "de", "pt", "ja", "ko", "zh-Hans", "ar"])
            lang_code = getattr(fetched, "language_code", "en")
            raw_items = list(fetched)

        if not raw_items:
            return None

        segments: list[dict[str, Any]] = []
        for idx, item in enumerate(raw_items):
            if isinstance(item, dict):
                text = (item.get("text") or "").replace("\n", " ").strip()
                start = float(item.get("start", 0.0))
                dur = float(item.get("duration", 3.0))
            else:
                text = (getattr(item, "text", "") or "").replace("\n", " ").strip()
                start = float(getattr(item, "start", 0.0))
                dur = float(getattr(item, "duration", 3.0))

            if text:
                segments.append({
                    "id": idx,
                    "start": round(start, 2),
                    "end": round(start + max(dur, 0.5), 2),
                    "text": text,
                })
        return (segments, lang_code) if segments else None
    except Exception as exc:
        logger.info("YouTube transcript API unavailable for %s (%s); will fallback to audio transcription.", youtube_id, exc)
        return None


async def fetch_youtube_transcript(youtube_id: str) -> Optional[tuple[list[dict[str, Any]], Optional[str]]]:
    return await asyncio.to_thread(_fetch_youtube_transcript_sync, youtube_id)


def _extract_url_metadata_sync(url: str) -> dict[str, Any]:
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            return {
                "title": info.get("title") or "Untitled Video",
                "duration": float(info.get("duration") or 0.0),
                "thumbnail": info.get("thumbnail"),
                "direct_url": info.get("url") if not info.get("formats") else None,
                "ext": info.get("ext"),
            }
    except Exception as exc:
        logger.warning("yt-dlp metadata extraction warning for %s: %s", url, exc)
        return {"title": "Video from URL", "duration": 0.0, "thumbnail": None}


async def extract_url_metadata(url: str) -> dict[str, Any]:
    return await asyncio.to_thread(_extract_url_metadata_sync, url)


def _download_url_media_sync(url: str, video_id: str) -> Path:
    out_dir = AUDIO_DIR / video_id
    out_dir.mkdir(parents=True, exist_ok=True)
    out_template = str(out_dir / "source.%(ext)s")
    ffmpeg_exe = get_ffmpeg_path()

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "format": "bestaudio/best",
        "outtmpl": out_template,
        "ffmpeg_location": str(Path(ffmpeg_exe).parent),
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        downloaded = Path(ydl.prepare_filename(info))
        if downloaded.exists():
            return downloaded

    candidates = list(out_dir.glob("source.*"))
    if not candidates:
        raise RuntimeError("Failed to download audio/video from the provided URL.")
    return candidates[0]


async def download_url_media(url: str, video_id: str) -> Path:
    return await asyncio.to_thread(_download_url_media_sync, url, video_id)


def cleanup_audio_temp(video_id: str) -> None:
    audio_subdir = AUDIO_DIR / video_id
    if audio_subdir.exists():
        shutil.rmtree(audio_subdir, ignore_errors=True)
