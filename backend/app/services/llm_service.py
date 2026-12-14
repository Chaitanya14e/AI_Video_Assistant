import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

from groq import AsyncGroq

from ..config import settings
from ..utils import format_timestamp, get_language_name, parse_timestamp_to_seconds

logger = logging.getLogger(__name__)


def _safe_parse_json(raw: str) -> dict[str, Any]:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return json.loads(text)


def _build_condensed_transcript(segments: list[dict[str, Any]], max_chars: int = 24000) -> str:
    if not segments:
        return ""

    lines = [f"[{format_timestamp(float(s['start']))}] {s['text'].strip()}" for s in segments if s.get("text")]
    full = "\n".join(lines)
    if len(full) <= max_chars:
        return full

    # Evenly sample blocks across the video while keeping timestamps intact
    step = max(2, len(lines) // 220)
    sampled = lines[::step]
    result = "\n".join(sampled)
    return result[:max_chars]


async def generate_video_summary(
    video_title: str,
    duration_seconds: float,
    segments: list[dict[str, Any]],
    language_code: str,
) -> tuple[dict[str, Any], list[str]]:
    if not settings.GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY is missing in .env")

    lang_name = get_language_name(language_code)
    transcript_text = _build_condensed_transcript(segments)
    duration_str = format_timestamp(duration_seconds) if duration_seconds > 0 else "Unknown"

    system_prompt = (
        "You are an expert video analyst. Analyze ONLY the provided timestamped video transcript "
        "and return a valid JSON object with no extra markdown or commentary."
    )

    user_prompt = f"""Generate a comprehensive, clear, professional summary of this video strictly in **{lang_name}** (language code: {language_code}).

Video Title: {video_title}
Duration: {duration_str}

Timestamped Transcript:
{transcript_text}

Return a JSON object matching this exact schema:
{{
  "overview": "A clear 2-3 paragraph executive summary written in {lang_name}.",
  "key_takeaways": [
    "4 to 7 concise bullet points capturing the most important facts/insights in {lang_name}."
  ],
  "chapters": [
    {{
      "timestamp": "MM:SS or HH:MM:SS strictly from the transcript",
      "title": "Short chapter title in {lang_name}",
      "summary": "1-2 sentence chapter summary in {lang_name}"
    }}
  ],
  "topics": ["3 to 7 concise topic tags in {lang_name}"],
  "suggested_questions": [
    "4 insightful questions a viewer might ask about this specific video (written in {lang_name})"
  ]
}}

Rules:
- Every field value MUST be written in {lang_name}.
- Only include facts, claims, and timestamps actually present in the transcript.
- Chapters should be in chronological order (4 to 8 chapters depending on video length).
"""

    client = AsyncGroq(api_key=settings.GROQ_API_KEY)
    completion = await client.chat.completions.create(
        model=settings.GROQ_LLM_MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.2,
        max_tokens=2800,
    )

    raw_content = completion.choices[0].message.content or "{}"
    parsed = _safe_parse_json(raw_content)

    chapters_clean: list[dict[str, Any]] = []
    for ch in parsed.get("chapters") or []:
        ts_str = str(ch.get("timestamp") or "00:00").strip("[] ")
        start_sec = parse_timestamp_to_seconds(ts_str)
        chapters_clean.append({
            "title": str(ch.get("title") or "Section"),
            "start": round(start_sec, 2),
            "timestamp": format_timestamp(start_sec),
            "summary": str(ch.get("summary") or ""),
        })

    summary_doc = {
        "language_code": language_code,
        "language_name": lang_name,
        "overview": str(parsed.get("overview") or ""),
        "key_takeaways": [str(x) for x in (parsed.get("key_takeaways") or []) if str(x).strip()],
        "chapters": chapters_clean,
        "topics": [str(x) for x in (parsed.get("topics") or []) if str(x).strip()],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    suggested_questions = [
        str(q) for q in (parsed.get("suggested_questions") or []) if str(q).strip()
    ][:4]

    return summary_doc, suggested_questions


def _extract_citations_from_answer(
    answer_text: str,
    retrieved_chunks: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    matches = re.findall(r"\[(\d{1,2}:\d{2}(?::\d{2})?)\]", answer_text)
    seen: set[str] = set()
    citations: list[dict[str, Any]] = []

    for ts in matches:
        sec = parse_timestamp_to_seconds(ts)
        norm_ts = format_timestamp(sec)
        if norm_ts in seen:
            continue
        seen.add(norm_ts)

        # Find nearest chunk excerpt
        best_excerpt = ""
        best_dist = float("inf")
        for ch in retrieved_chunks:
            dist = abs(float(ch.get("start", 0.0)) - sec)
            if dist < best_dist:
                best_dist = dist
                best_excerpt = (ch.get("text") or "")[:140]

        citations.append({
            "timestamp": norm_ts,
            "seconds": round(sec, 2),
            "excerpt": best_excerpt,
        })

    return citations


async def answer_strict_video_question(
    video_title: str,
    duration_seconds: float,
    segments: list[dict[str, Any]],
    retrieved_chunks: list[dict[str, Any]],
    chat_history: list[dict[str, Any]],
    user_question: str,
) -> dict[str, Any]:
    if not settings.GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY is missing in .env")

    context_blocks = []
    for ch in retrieved_chunks:
        ts_start = format_timestamp(float(ch.get("start", 0.0)))
        ts_end = format_timestamp(float(ch.get("end", 0.0)))
        context_blocks.append(f"[{ts_start} - {ts_end}] {ch.get('text', '').strip()}")

    # Also include brief opening + closing anchor if transcript is short/medium
    if segments and len(context_blocks) < 4:
        preview = _build_condensed_transcript(segments, max_chars=8000)
        context_section = f"Retrieved Excerpts:\n" + "\n\n".join(context_blocks) + f"\n\nTranscript Overview:\n{preview}"
    else:
        context_section = "Retrieved Video Transcript Excerpts:\n" + "\n\n".join(context_blocks)

    system_prompt = f"""You are a STRICT Video-Grounded AI Assistant for the video titled "{video_title}" (duration: {format_timestamp(duration_seconds)}).

STRICT RULES — YOU MUST OBEY EVERY SINGLE ONE:
1. You must ONLY answer questions about the content of this specific video using the provided transcript excerpts.
2. If the user's question is unrelated to the video, asks for general world knowledge, unrelated coding/math help, weather, news, personal advice, or asks about facts/details that are NOT present in the provided video transcript, you MUST REFUSE politely and explain that you can only answer questions about what is in this video.
3. NEVER use outside knowledge to answer an off-topic question or fill in missing details not spoken/shown in the transcript.
4. When answering a valid question about the video, cite exact timestamps inline using square brackets like [02:15] or [1:04:12] so the user can jump to those moments.
5. Respond in the same language the user asks in (or English if unclear), while staying strictly faithful to the transcript.
6. Return your response as a valid JSON object with this exact schema:
{{
  "answer": "Your helpful grounded response with inline [MM:SS] timestamp citations, OR your polite refusal if off-topic/unsupported.",
  "refused": false
}}
Set "refused": true whenever the question is outside the video's scope or cannot be answered from the video transcript."""

    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]

    # Include recent conversation turns for natural follow-up questions about the video
    for msg in chat_history[-6:]:
        role = msg.get("role")
        if role in ("user", "assistant") and msg.get("content"):
            messages.append({"role": role, "content": str(msg["content"])})

    messages.append({
        "role": "user",
        "content": f"{context_section}\n\nUser Question: {user_question}",
    })

    client = AsyncGroq(api_key=settings.GROQ_API_KEY)
    completion = await client.chat.completions.create(
        model=settings.GROQ_LLM_MODEL,
        messages=messages,
        response_format={"type": "json_object"},
        temperature=0.1,
        max_tokens=1400,
    )

    raw = completion.choices[0].message.content or "{}"
    try:
        parsed = _safe_parse_json(raw)
        answer_text = str(parsed.get("answer") or "").strip()
        refused = bool(parsed.get("refused", False))
    except json.JSONDecodeError:
        answer_text = raw.strip()
        refused = False

    if not answer_text:
        answer_text = "I can only answer questions based on this video's content, and I couldn't find relevant details for that."
        refused = True

    citations = [] if refused else _extract_citations_from_answer(answer_text, retrieved_chunks)

    return {
        "answer": answer_text,
        "refused": refused,
        "citations": citations,
    }
