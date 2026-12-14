import asyncio
import json
import logging
import re
from typing import Any

import numpy as np
import weaviate
from groq import AsyncGroq
from rank_bm25 import BM25Okapi
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from ..config import settings
from ..db import db_manager
from ..utils import format_timestamp

logger = logging.getLogger(__name__)

# Phonetic Devanagari -> Roman mapping so Hinglish / transliterated English words
# (e.g. "रैग" -> "rag", "ब्राउज़र" -> "brauzar", "प्रोजेक्ट" -> "projekt") match English queries.
_DEVA_CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ng",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "ny",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "f", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh",
    "ष": "sh", "स": "s", "ह": "h",
    "क़": "q", "ख़": "kh", "ग़": "gh", "ज़": "z", "ड़": "d", "ढ़": "dh", "फ़": "f",
}
_DEVA_INDEP_VOWELS = {
    "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u",
    "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o", "ऍ": "e",
}
_DEVA_MATRAS = {
    "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u",
    "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au",
    "ॉ": "o", "ॅ": "e", "ं": "n", "ँ": "n", "ः": "h",
}
_VIRAMA = "्"
_NUKTA = "़"


def devanagari_to_roman(text: str) -> str:
    if not text or not re.search(r"[\u0900-\u097F]", text):
        return ""

    out: list[str] = []
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if ch in _DEVA_CONSONANTS:
            base = _DEVA_CONSONANTS[ch]
            if i + 1 < n and text[i + 1] == _NUKTA:
                nukta_map = {"ज": "z", "फ": "f", "क": "q", "ख": "kh", "ग": "gh", "ड": "d", "ढ": "dh"}
                base = nukta_map.get(ch, base)
                i += 1
            out.append(base)
            # Check following matra or virama
            if i + 1 < n and text[i + 1] == _VIRAMA:
                i += 1
            elif i + 1 < n and text[i + 1] in _DEVA_MATRAS:
                pass
            else:
                # Implicit schwa only mid-word if followed by another Devanagari letter
                if i + 1 < n and (text[i + 1] in _DEVA_CONSONANTS or text[i + 1] in _DEVA_INDEP_VOWELS):
                    out.append("a")
        elif ch in _DEVA_INDEP_VOWELS:
            out.append(_DEVA_INDEP_VOWELS[ch])
        elif ch in _DEVA_MATRAS:
            out.append(_DEVA_MATRAS[ch])
        elif ch == "़":
            pass
        else:
            out.append(ch)
        i += 1

    roman = "".join(out)
    # Also add common English-in-Devanagari phonetic variants ("ai"->"a"/"e", "au"->"ow", "z"->"s", "ph"->"f", "v"->"w")
    variants = [roman]
    if "au" in roman:
        variants.append(roman.replace("au", "ow").replace("z", "s"))
    if "ai" in roman:
        variants.append(roman.replace("ai", "a"))
    if "ph" in roman:
        variants.append(roman.replace("ph", "f"))
    if "v" in roman:
        variants.append(roman.replace("v", "w"))
    if "z" in roman:
        variants.append(roman.replace("z", "s"))
    return " ".join(dict.fromkeys(variants))


def _enrich_searchable_text(text: str) -> str:
    roman = devanagari_to_roman(text)
    return f"{text} {roman}".strip() if roman else text


async def expand_cross_lingual_query(
    query: str,
    transcript_sample: str = "",
) -> list[str]:
    q = query.strip()
    if not q:
        return []

    variants = [q]
    # Include simple phonetic/case variations immediately
    q_lower = q.lower()
    if q_lower != q:
        variants.append(q_lower)

    has_non_ascii = bool(re.search(r"[^\x00-\x7F]", transcript_sample))
    if not has_non_ascii or not settings.GROQ_API_KEY:
        return variants

    try:
        client = AsyncGroq(api_key=settings.GROQ_API_KEY)
        prompt = (
            f"User search query: \"{q}\"\n"
            f"Transcript sample (may be Hindi/Hinglish/multilingual): \"{transcript_sample[:400]}\"\n\n"
            "Generate a JSON object with a 'terms' array of 5 to 10 short search terms/phrases "
            "to locate this topic in the transcript. Include:\n"
            "1. The original query and spaced/split variations (e.g. 'chromadb' -> 'chroma db', 'chroma')\n"
            "2. Direct Devanagari/native-script transliterations of English words or acronyms "
            "(for example: 'rag' -> 'रैग', 'आरएजी'; 'browser' -> 'ब्राउज़र'; 'generative' -> 'जनरेटिव')\n"
            "3. Native-language translations and closely related key terms likely spoken in the transcript.\n"
            'Return ONLY JSON: {"terms": ["..."]}'
        )
        completion = await client.chat.completions.create(
            model=settings.GROQ_FAST_MODEL,
            messages=[
                {"role": "system", "content": "Return valid JSON only."},
                {"role": "user", "content": prompt},
            ],
            response_format={"type": "json_object"},
            temperature=0.1,
            max_tokens=200,
        )
        raw = (completion.choices[0].message.content or "{}").strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```(?:json)?\s*", "", raw)
            raw = re.sub(r"\s*```$", "", raw)
        parsed = json.loads(raw)
        for term in parsed.get("terms") or []:
            t = str(term).strip()
            if t and t.lower() not in [v.lower() for v in variants]:
                variants.append(t)
    except Exception as exc:
        logger.debug("Cross-lingual query expansion skipped: %s", exc)

    return variants[:10]


def build_transcript_chunks(
    segments: list[dict[str, Any]],
    window_seconds: float = 40.0,
) -> list[dict[str, Any]]:
    if not segments:
        return []

    chunks: list[dict[str, Any]] = []
    current_texts: list[str] = []
    chunk_start = float(segments[0]["start"])
    chunk_end = float(segments[0]["end"])
    last_segment: dict[str, Any] | None = None

    for seg in segments:
        text = (seg.get("text") or "").strip()
        if not text:
            continue

        seg_start = float(seg["start"])
        seg_end = float(seg["end"])

        if current_texts and (seg_end - chunk_start) > window_seconds:
            chunks.append({
                "chunk_index": len(chunks),
                "start": round(chunk_start, 2),
                "end": round(chunk_end, 2),
                "timestamp": format_timestamp(chunk_start),
                "text": " ".join(current_texts).strip(),
            })
            if last_segment and last_segment.get("text"):
                current_texts = [last_segment["text"].strip(), text]
                chunk_start = float(last_segment["start"])
            else:
                current_texts = [text]
                chunk_start = seg_start
        else:
            if not current_texts:
                chunk_start = seg_start
            current_texts.append(text)

        chunk_end = seg_end
        last_segment = seg

    if current_texts:
        chunks.append({
            "chunk_index": len(chunks),
            "start": round(chunk_start, 2),
            "end": round(chunk_end, 2),
            "timestamp": format_timestamp(chunk_start),
            "text": " ".join(current_texts).strip(),
        })

    return chunks


def _sync_weaviate_chunks_sync(video_id: str, video_title: str, chunks: list[dict[str, Any]]) -> bool:
    if not settings.WEAVIATE_API_KEY or not settings.WEAVIATE_REST_URL:
        return False

    client = None
    try:
        from weaviate.classes.config import Configure, DataType, Property
        from weaviate.classes.init import Auth
        from weaviate.classes.query import Filter

        client = weaviate.connect_to_weaviate_cloud(
            cluster_url=settings.WEAVIATE_REST_URL,
            auth_credentials=Auth.api_key(settings.WEAVIATE_API_KEY),
        )
        collection_name = "VideoTranscriptChunk"
        if not client.collections.exists(collection_name):
            client.collections.create(
                name=collection_name,
                vectorizer_config=Configure.Vectorizer.none(),
                properties=[
                    Property(name="video_id", data_type=DataType.TEXT),
                    Property(name="video_title", data_type=DataType.TEXT),
                    Property(name="chunk_index", data_type=DataType.INT),
                    Property(name="start", data_type=DataType.NUMBER),
                    Property(name="end", data_type=DataType.NUMBER),
                    Property(name="timestamp", data_type=DataType.TEXT),
                    Property(name="text", data_type=DataType.TEXT),
                ],
            )
        collection = client.collections.get(collection_name)
        collection.data.delete_many(where=Filter.by_property("video_id").equal(video_id))
        with collection.batch.dynamic() as batch:
            for ch in chunks:
                batch.add_object(
                    properties={
                        "video_id": video_id,
                        "video_title": video_title,
                        "chunk_index": ch["chunk_index"],
                        "start": float(ch["start"]),
                        "end": float(ch["end"]),
                        "timestamp": ch["timestamp"],
                        "text": ch["text"],
                    }
                )
        return True
    except Exception as exc:
        logger.info("Weaviate sync skipped (%s); using MongoDB hybrid RAG index.", exc)
        return False
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass


def _delete_weaviate_chunks_sync(video_id: str) -> None:
    if not settings.WEAVIATE_API_KEY or not settings.WEAVIATE_REST_URL:
        return
    client = None
    try:
        from weaviate.classes.init import Auth
        from weaviate.classes.query import Filter

        client = weaviate.connect_to_weaviate_cloud(
            cluster_url=settings.WEAVIATE_REST_URL,
            auth_credentials=Auth.api_key(settings.WEAVIATE_API_KEY),
        )
        if client.collections.exists("VideoTranscriptChunk"):
            col = client.collections.get("VideoTranscriptChunk")
            col.data.delete_many(where=Filter.by_property("video_id").equal(video_id))
    except Exception as exc:
        logger.debug("Weaviate cleanup skipped: %s", exc)
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass


async def index_video_chunks(
    video_id: str,
    video_title: str,
    segments: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    chunks = build_transcript_chunks(segments)
    db = db_manager.get_db()
    await db.chunks.delete_many({"video_id": video_id})
    if chunks:
        docs = [{"video_id": video_id, **ch} for ch in chunks]
        await db.chunks.insert_many(docs)
        await asyncio.to_thread(_sync_weaviate_chunks_sync, video_id, video_title, chunks)
    return chunks


async def delete_video_index(video_id: str) -> None:
    db = db_manager.get_db()
    await db.chunks.delete_many({"video_id": video_id})
    await asyncio.to_thread(_delete_weaviate_chunks_sync, video_id)


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-zA-Z0-9\u00C0-\u024F\u0400-\u04FF\u0900-\u097F\u4e00-\u9fff]+", text.lower())


def _hybrid_rank_documents(
    docs: list[dict[str, Any]],
    query_terms: list[str],
    top_k: int = 6,
    fallback_on_empty: bool = True,
) -> list[dict[str, Any]]:
    if not docs or not query_terms:
        return []

    combined_query = " ".join(query_terms).strip()
    searchable_texts = [_enrich_searchable_text(d["text"]) for d in docs]

    # 1. Word + char_wb TF-IDF cosine similarity
    try:
        word_vec = TfidfVectorizer(ngram_range=(1, 2), stop_words=None, lowercase=True)
        word_mat = word_vec.fit_transform(searchable_texts + [combined_query])
        word_sims = cosine_similarity(word_mat[-1:], word_mat[:-1]).flatten()
    except Exception:
        word_sims = np.zeros(len(docs))

    try:
        char_vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), lowercase=True)
        char_mat = char_vec.fit_transform(searchable_texts + [combined_query])
        char_sims = cosine_similarity(char_mat[-1:], char_mat[:-1]).flatten()
    except Exception:
        char_sims = np.zeros(len(docs))

    # 2. BM25 lexical scoring
    tokenized_corpus = [_tokenize(t) for t in searchable_texts]
    query_tokens = _tokenize(combined_query)
    if query_tokens and any(tokenized_corpus):
        bm25 = BM25Okapi(tokenized_corpus)
        bm25_raw = np.array(bm25.get_scores(query_tokens), dtype=float)
        max_bm25 = float(np.max(bm25_raw)) if len(bm25_raw) > 0 else 0.0
        bm25_norm = bm25_raw / max_bm25 if max_bm25 > 0 else bm25_raw
    else:
        bm25_norm = np.zeros(len(docs))

    # 3. Exact / whole-word / transliterated term match boost
    phrase_boost = np.zeros(len(docs), dtype=float)
    matched_terms_per_doc: list[list[str]] = []

    # Include multi-word sub-tokens (>= 2 chars) as lower-weight fallback terms
    expanded_with_subtokens = list(query_terms)
    for tok in _tokenize(query_terms[0]):
        if len(tok) >= 2 and tok not in [t.lower() for t in expanded_with_subtokens]:
            expanded_with_subtokens.append(tok)

    for i, (raw_text, search_text) in enumerate(zip((d["text"] for d in docs), searchable_texts)):
        raw_lower = raw_text.lower()
        search_lower = search_text.lower()
        hits_for_doc: list[str] = []
        best_boost = 0.0

        for idx_term, term in enumerate(expanded_with_subtokens):
            t_low = term.lower().strip()
            if not t_low:
                continue
            # Word-boundary check for short terms like "rag" so it doesn't falsely match "drag"
            if len(t_low) <= 4 and re.fullmatch(r"[a-z0-9]+", t_low):
                in_raw = bool(re.search(rf"\b{re.escape(t_low)}\b", raw_lower))
                in_search = bool(re.search(rf"\b{re.escape(t_low)}\b", search_lower))
            else:
                in_raw = t_low in raw_lower
                in_search = t_low in search_lower

            if in_raw or in_search:
                is_subtoken = idx_term >= len(query_terms)
                weight = 0.25 if is_subtoken else (0.55 if idx_term == 0 else 0.45)
                best_boost = max(best_boost, weight)
                if in_raw:
                    hits_for_doc.append(term)
                else:
                    for orig_word in re.findall(r"[\u0900-\u097F]+", raw_text):
                        if t_low in devanagari_to_roman(orig_word).lower():
                            hits_for_doc.append(orig_word)

        phrase_boost[i] = best_boost
        matched_terms_per_doc.append(list(dict.fromkeys(hits_for_doc)))

    combined = (0.30 * word_sims) + (0.15 * char_sims) + (0.25 * bm25_norm) + phrase_boost
    ranked_indices = np.argsort(combined)[::-1]

    results: list[dict[str, Any]] = []
    for idx in ranked_indices[:top_k]:
        score = float(combined[idx])
        if score <= 0.02:
            continue
        item = dict(docs[int(idx)])
        item["score"] = round(min(score, 1.0), 4)
        item["matched_terms"] = matched_terms_per_doc[int(idx)]
        results.append(item)

    if not results and fallback_on_empty and docs:
        step = max(1, len(docs) // top_k)
        for doc in docs[::step][:top_k]:
            item = dict(doc)
            item["score"] = 0.05
            item["matched_terms"] = []
            results.append(item)

    return results


async def retrieve_relevant_chunks(
    video_id: str,
    query: str,
    top_k: int = 6,
) -> list[dict[str, Any]]:
    db = db_manager.get_db()
    cursor = db.chunks.find({"video_id": video_id}).sort("chunk_index", 1)
    chunks = await cursor.to_list(length=5000)
    if not chunks:
        return []

    sample = " ".join(c.get("text", "") for c in chunks[:4])
    expanded_terms = await expand_cross_lingual_query(query, sample)
    return await asyncio.to_thread(_hybrid_rank_documents, chunks, expanded_terms, top_k, True)


async def search_video_timestamps(
    video_id: str,
    segments: list[dict[str, Any]],
    query: str,
    limit: int = 15,
) -> list[dict[str, Any]]:
    query_clean = query.strip()
    if not query_clean:
        return []

    sample = " ".join(s.get("text", "") for s in segments[:12])
    expanded_terms = await expand_cross_lingual_query(query_clean, sample)

    segment_docs = [
        {
            "start": float(seg["start"]),
            "end": float(seg["end"]),
            "timestamp": format_timestamp(float(seg["start"])),
            "text": seg["text"],
            "match_type": "exact" if query_clean.lower() in seg["text"].lower() else "cross_lingual",
        }
        for seg in segments
        if seg.get("text")
    ]
    seg_hits = await asyncio.to_thread(
        _hybrid_rank_documents,
        segment_docs,
        expanded_terms,
        limit,
        False,
    )

    filtered = [h for h in seg_hits if h.get("score", 0.0) >= 0.14]
    if filtered:
        return filtered

    chunk_hits = await retrieve_relevant_chunks(video_id, query_clean, top_k=limit)
    return [
        {
            "start": float(h["start"]),
            "end": float(h["end"]),
            "timestamp": h["timestamp"],
            "text": h["text"],
            "score": h.get("score", 0.0),
            "match_type": "context",
            "matched_terms": h.get("matched_terms", []),
        }
        for h in chunk_hits
        if h.get("score", 0.0) >= 0.14
    ]
