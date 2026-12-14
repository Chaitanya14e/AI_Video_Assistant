from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


class TranscriptSegment(BaseModel):
    id: int
    start: float
    end: float
    text: str


class ChapterItem(BaseModel):
    title: str
    start: float
    timestamp: str
    summary: str


class SummaryData(BaseModel):
    language_code: str
    language_name: str
    overview: str
    key_takeaways: list[str] = Field(default_factory=list)
    chapters: list[ChapterItem] = Field(default_factory=list)
    topics: list[str] = Field(default_factory=list)
    generated_at: str


class CitationItem(BaseModel):
    timestamp: str
    seconds: float
    excerpt: str = ""


class ChatMessageOut(BaseModel):
    id: str
    video_id: str
    role: Literal["user", "assistant"]
    content: str
    citations: list[CitationItem] = Field(default_factory=list)
    refused: bool = False
    created_at: str


class VideoListItem(BaseModel):
    id: str
    title: str
    source_type: Literal["upload", "youtube", "url"]
    status: Literal["uploading", "processing", "ready", "failed"]
    progress: int = 0
    stage: str = ""
    duration_seconds: float = 0.0
    thumbnail_url: Optional[str] = None
    created_at: str


class VideoDetail(BaseModel):
    id: str
    title: str
    source_type: Literal["upload", "youtube", "url"]
    source_url: Optional[str] = None
    youtube_id: Optional[str] = None
    playback_url: Optional[str] = None
    thumbnail_url: Optional[str] = None
    duration_seconds: float = 0.0
    file_size_bytes: Optional[int] = None
    detected_language: Optional[str] = None
    status: Literal["uploading", "processing", "ready", "failed"]
    progress: int = 0
    stage: str = ""
    error: Optional[str] = None
    transcript_segments: list[TranscriptSegment] = Field(default_factory=list)
    summaries: dict[str, SummaryData] = Field(default_factory=dict)
    suggested_questions: list[str] = Field(default_factory=list)
    created_at: str
    updated_at: str


class UrlIngestRequest(BaseModel):
    url: str
    language: str = "en"
    title: Optional[str] = None


class SummaryRequest(BaseModel):
    language: str = "en"
    force_regenerate: bool = False


class ChatRequest(BaseModel):
    message: str


class SearchHit(BaseModel):
    start: float
    end: float
    timestamp: str
    text: str
    score: float
    match_type: str = "hybrid"
    matched_terms: list[str] = Field(default_factory=list)


class SearchResponse(BaseModel):
    query: str
    hits: list[SearchHit] = Field(default_factory=list)


class LanguageOption(BaseModel):
    code: str
    name: str
    native: str


def serialize_doc(doc: dict[str, Any]) -> dict[str, Any]:
    out = dict(doc)
    if "_id" in out:
        out["id"] = str(out.pop("_id"))
    for key in ("created_at", "updated_at"):
        if key in out and hasattr(out[key], "isoformat"):
            out[key] = out[key].isoformat()
    return out
