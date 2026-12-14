import { useEffect, useState } from 'react'
import { ArrowRight, Clock, Loader2, Search, X } from 'lucide-react'
import { searchTimestamps } from '../api'

function highlightText(text, query, matchedTerms = []) {
  const terms = [query.trim(), ...(matchedTerms || [])].filter(Boolean)
  if (terms.length === 0) return text
  const unique = [...new Set(terms)].sort((a, b) => b.length - a.length)
  const escaped = unique.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
  const regex = new RegExp(`(${escaped.join('|')})`, 'gi')
  const parts = text.split(regex)
  const lowerSet = new Set(unique.map((t) => t.toLowerCase()))
  return parts.map((part, idx) =>
    lowerSet.has(part.toLowerCase()) ? (
      <mark key={idx} className="rounded bg-indigo-500/30 px-0.5 text-indigo-200">
        {part}
      </mark>
    ) : (
      part
    ),
  )
}

export default function TimestampSearch({ videoId, isReady, onSeek }) {
  const [query, setQuery] = useState('')
  const [hits, setHits] = useState([])
  const [loading, setLoading] = useState(false)
  const [hasSearched, setHasSearched] = useState(false)

  useEffect(() => {
    const trimmed = query.trim()
    if (!isReady || !trimmed) {
      return undefined
    }

    const timer = setTimeout(async () => {
      setLoading(true)
      try {
        const res = await searchTimestamps(videoId, trimmed)
        setHits(res.hits || [])
        setHasSearched(true)
      } catch {
        setHits([])
      } finally {
        setLoading(false)
      }
    }, 280)

    return () => clearTimeout(timer)
  }, [videoId, isReady, query])

  const handleQueryChange = (value) => {
    setQuery(value)
    if (!value.trim()) {
      setHits([])
      setHasSearched(false)
    }
  }

  return (
    <div className="rounded-xl border border-white/10 bg-[#10141D] p-3">
      <div className="relative flex items-center">
        <Search className="pointer-events-none absolute left-3 h-4 w-4 text-slate-400" />
        <input
          type="text"
          value={query}
          disabled={!isReady}
          onChange={(e) => handleQueryChange(e.target.value)}
          placeholder={
            isReady
              ? 'Search important timestamps, topics, or quotes...'
              : 'Timestamp search available once processing completes'
          }
          className="w-full rounded-lg border border-white/8 bg-[#090B10] py-2 pr-9 pl-9 text-sm text-slate-100 placeholder-slate-500 outline-none transition focus:border-indigo-500 disabled:cursor-not-allowed disabled:opacity-50"
        />
        {loading ? (
          <Loader2 className="absolute right-3 h-4 w-4 animate-spin text-indigo-400" />
        ) : (
          query && (
            <button
              type="button"
              onClick={() => {
                setQuery('')
                setHits([])
                setHasSearched(false)
              }}
              className="absolute right-2.5 rounded p-0.5 text-slate-400 hover:bg-white/10 hover:text-slate-200"
              title="Clear search"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )
        )}
      </div>

      {hasSearched && (
        <div className="mt-2.5 max-h-52 space-y-1.5 overflow-y-auto pr-1">
          {hits.length === 0 ? (
            <p className="px-2 py-2 text-xs text-slate-500">
              No matching moments found in the video transcript for &ldquo;{query}&rdquo;.
            </p>
          ) : (
            hits.map((hit, idx) => (
              <button
                key={`${hit.start}-${idx}`}
                type="button"
                onClick={() => onSeek(hit.start)}
                className="group flex w-full items-start gap-3 rounded-lg border border-white/5 bg-[#0C0F17] px-3 py-2 text-left transition hover:border-indigo-500/40 hover:bg-[#151B28]"
              >
                <span className="font-mono-ts mt-0.5 inline-flex shrink-0 items-center gap-1 rounded-md bg-indigo-500/15 px-2 py-0.5 text-xs font-medium text-indigo-300">
                  <Clock className="h-3 w-3" />
                  {hit.timestamp}
                </span>
                <span className="line-clamp-2 flex-1 text-xs leading-relaxed text-slate-300">
                  {highlightText(hit.text, query, hit.matched_terms)}
                </span>
                <ArrowRight className="mt-1 h-3.5 w-3.5 shrink-0 text-slate-600 transition group-hover:translate-x-0.5 group-hover:text-indigo-400" />
              </button>
            ))
          )}
        </div>
      )}
    </div>
  )
}
