import logging
from pathlib import Path
from typing import Any, Callable, Coroutine, Optional

from groq import AsyncGroq

from ..config import settings

logger = logging.getLogger(__name__)


async def transcribe_audio_chunks(
    chunks: list[tuple[Path, float]],
    on_progress: Optional[Callable[[int, str], Coroutine[Any, Any, None]]] = None,
) -> tuple[list[dict[str, Any]], str]:
    if not settings.GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY is missing in .env")

    client = AsyncGroq(api_key=settings.GROQ_API_KEY)
    all_segments: list[dict[str, Any]] = []
    detected_language = "en"
    total = max(len(chunks), 1)

    for idx, (chunk_path, offset_sec) in enumerate(chunks):
        if on_progress:
            pct = 45 + int((idx / total) * 30)
            await on_progress(pct, f"Transcribing audio ({idx + 1}/{total})")

        with open(chunk_path, "rb") as audio_file:
            response = await client.audio.transcriptions.create(
                file=(chunk_path.name, audio_file.read()),
                model=settings.GROQ_WHISPER_MODEL,
                response_format="verbose_json",
                timestamp_granularities=["segment"],
                temperature=0.0,
            )

        lang = getattr(response, "language", None)
        if lang and idx == 0:
            detected_language = str(lang).lower()

        raw_segments = getattr(response, "segments", None) or []
        if not raw_segments:
            text = (getattr(response, "text", "") or "").strip()
            if text:
                all_segments.append({
                    "id": len(all_segments),
                    "start": round(offset_sec, 2),
                    "end": round(offset_sec + 5.0, 2),
                    "text": text,
                })
            continue

        for seg in raw_segments:
            if isinstance(seg, dict):
                seg_text = (seg.get("text") or "").strip()
                seg_start = float(seg.get("start", 0.0)) + offset_sec
                seg_end = float(seg.get("end", 0.0)) + offset_sec
            else:
                seg_text = (getattr(seg, "text", "") or "").strip()
                seg_start = float(getattr(seg, "start", 0.0)) + offset_sec
                seg_end = float(getattr(seg, "end", 0.0)) + offset_sec

            if seg_text:
                all_segments.append({
                    "id": len(all_segments),
                    "start": round(seg_start, 2),
                    "end": round(max(seg_end, seg_start + 0.5), 2),
                    "text": seg_text,
                })

    return all_segments, detected_language
