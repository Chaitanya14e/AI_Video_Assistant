import { useRef, useState } from 'react'
import {
  Check,
  Clock,
  Copy,
  Download,
  FileText,
  Globe,
  ListChecks,
  Loader2,
  Sparkles,
} from 'lucide-react'
import { formatTime } from '../utils/format'

export default function SummaryAndTranscript({
  video,
  languages,
  selectedLanguage,
  summaryLoading,
  onSelectLanguage,
  currentTime,
  onSeek,
}) {
  const [activeTab, setActiveTab] = useState('summary')
  const [copied, setCopied] = useState(false)
  const [transcriptFilter, setTranscriptFilter] = useState('')
  const activeSegRef = useRef(null)

  const summaries = video?.summaries || {}
  const activeSummary = summaries[selectedLanguage]
  const segments = video?.transcript_segments || []

  const filteredSegments = transcriptFilter.trim()
    ? segments.filter((s) =>
        s.text.toLowerCase().includes(transcriptFilter.trim().toLowerCase()),
      )
    : segments

  const buildMarkdownExport = () => {
    if (!activeSummary) return ''
    const lines = [
      `# ${video.title}`,
      `**Summary Language:** ${activeSummary.language_name}`,
      '',
      '## Overview',
      activeSummary.overview,
      '',
      '## Key Takeaways',
      ...(activeSummary.key_takeaways || []).map((t) => `- ${t}`),
      '',
      '## Chapters',
      ...(activeSummary.chapters || []).map(
        (c) => `- **[${c.timestamp}] ${c.title}**: ${c.summary}`,
      ),
    ]
    return lines.join('\n')
  }

  const handleCopy = async () => {
    const md = buildMarkdownExport()
    if (!md) return
    await navigator.clipboard.writeText(md)
    setCopied(true)
    setTimeout(() => setCopied(false), 1800)
  }

  const handleDownload = () => {
    const md = buildMarkdownExport()
    if (!md) return
    const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${(video.title || 'summary').replace(/[^a-z0-9]+/gi, '_').toLowerCase()}_${selectedLanguage}.md`
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="flex flex-col rounded-xl border border-white/10 bg-[#10141D]">
      {/* Header Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/8 px-4 py-3">
        <div className="flex items-center gap-1 rounded-lg border border-white/8 bg-[#090B10] p-1">
          <button
            type="button"
            onClick={() => setActiveTab('summary')}
            className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
              activeTab === 'summary'
                ? 'bg-[#1A2030] text-white shadow-sm'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Sparkles className="h-3.5 w-3.5 text-indigo-400" />
            Summary
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('transcript')}
            className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
              activeTab === 'transcript'
                ? 'bg-[#1A2030] text-white shadow-sm'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <FileText className="h-3.5 w-3.5 text-indigo-400" />
            Transcript
            {segments.length > 0 && (
              <span className="rounded bg-white/10 px-1.5 py-0.5 text-[10px] text-slate-300">
                {segments.length}
              </span>
            )}
          </button>
        </div>

        {activeTab === 'summary' ? (
          <div className="flex items-center gap-2">
            <div className="flex items-center gap-1.5 rounded-lg border border-white/10 bg-[#090B10] px-2.5 py-1.5">
              <Globe className="h-3.5 w-3.5 text-indigo-400" />
              <select
                value={selectedLanguage}
                disabled={summaryLoading}
                onChange={(e) => onSelectLanguage(e.target.value)}
                className="bg-transparent text-xs font-medium text-slate-200 outline-none"
                title="Select summary language"
              >
                {languages.map((lang) => (
                  <option key={lang.code} value={lang.code} className="bg-[#10141D]">
                    {lang.name} ({lang.native})
                  </option>
                ))}
              </select>
            </div>

            {activeSummary && (
              <>
                <button
                  type="button"
                  onClick={handleCopy}
                  className="inline-flex items-center gap-1 rounded-lg border border-white/10 bg-[#090B10] px-2.5 py-1.5 text-xs text-slate-300 transition hover:border-white/20 hover:text-white"
                  title="Copy summary as Markdown"
                >
                  {copied ? (
                    <Check className="h-3.5 w-3.5 text-emerald-400" />
                  ) : (
                    <Copy className="h-3.5 w-3.5" />
                  )}
                  <span className="hidden sm:inline">{copied ? 'Copied' : 'Copy'}</span>
                </button>
                <button
                  type="button"
                  onClick={handleDownload}
                  className="inline-flex items-center gap-1 rounded-lg border border-white/10 bg-[#090B10] px-2.5 py-1.5 text-xs text-slate-300 transition hover:border-white/20 hover:text-white"
                  title="Download summary as Markdown"
                >
                  <Download className="h-3.5 w-3.5" />
                </button>
              </>
            )}
          </div>
        ) : (
          <input
            type="text"
            value={transcriptFilter}
            onChange={(e) => setTranscriptFilter(e.target.value)}
            placeholder="Filter transcript lines..."
            className="w-48 rounded-lg border border-white/10 bg-[#090B10] px-3 py-1.5 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-indigo-500 sm:w-60"
          />
        )}
      </div>

      {/* Body */}
      <div className="p-4 sm:p-5">
        {activeTab === 'summary' ? (
          summaryLoading ? (
            <div className="flex flex-col items-center justify-center py-12 text-center">
              <Loader2 className="mb-3 h-6 w-6 animate-spin text-indigo-400" />
              <p className="text-sm font-medium text-slate-200">
                Generating summary in {languages.find((l) => l.code === selectedLanguage)?.name || selectedLanguage}...
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Translating overview, key takeaways, and timestamped chapters
              </p>
            </div>
          ) : activeSummary ? (
            <div className="space-y-6">
              {/* Topics */}
              {activeSummary.topics?.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {activeSummary.topics.map((topic, i) => (
                    <span
                      key={i}
                      className="rounded-full border border-indigo-500/20 bg-indigo-500/10 px-2.5 py-0.5 text-[11px] font-medium text-indigo-300"
                    >
                      {topic}
                    </span>
                  ))}
                </div>
              )}

              {/* Executive Overview */}
              <div>
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Overview
                </h3>
                <p className="whitespace-pre-line text-sm leading-relaxed text-slate-200">
                  {activeSummary.overview}
                </p>
              </div>

              {/* Key Takeaways */}
              {activeSummary.key_takeaways?.length > 0 && (
                <div>
                  <h3 className="mb-2.5 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
                    <ListChecks className="h-3.5 w-3.5 text-indigo-400" />
                    Key Takeaways
                  </h3>
                  <ul className="space-y-2">
                    {activeSummary.key_takeaways.map((point, idx) => (
                      <li
                        key={idx}
                        className="flex items-start gap-2.5 rounded-lg border border-white/5 bg-[#0C0F17] px-3.5 py-2.5 text-sm leading-relaxed text-slate-200"
                      >
                        <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-400" />
                        <span>{point}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Timestamped Chapters */}
              {activeSummary.chapters?.length > 0 && (
                <div>
                  <h3 className="mb-2.5 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
                    <Clock className="h-3.5 w-3.5 text-indigo-400" />
                    Chapters
                  </h3>
                  <div className="space-y-2">
                    {activeSummary.chapters.map((ch, idx) => (
                      <button
                        key={idx}
                        type="button"
                        onClick={() => onSeek(ch.start)}
                        className="flex w-full items-start gap-3 rounded-xl border border-white/8 bg-[#0C0F17] p-3 text-left transition hover:border-indigo-500/40 hover:bg-[#141926]"
                      >
                        <span className="font-mono-ts mt-0.5 shrink-0 rounded-md bg-indigo-500/15 px-2 py-0.5 text-xs font-medium text-indigo-300">
                          {ch.timestamp}
                        </span>
                        <div className="min-w-0">
                          <p className="text-sm font-medium text-slate-100">{ch.title}</p>
                          <p className="mt-0.5 text-xs leading-relaxed text-slate-400">
                            {ch.summary}
                          </p>
                        </div>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="py-10 text-center text-sm text-slate-400">
              Select a language above to generate the summary.
            </div>
          )
        ) : (
          <div className="max-h-[420px] space-y-1.5 overflow-y-auto pr-1">
            {filteredSegments.length === 0 ? (
              <p className="py-8 text-center text-xs text-slate-500">
                No transcript segments match your filter.
              </p>
            ) : (
              filteredSegments.map((seg) => {
                const isActive = currentTime >= seg.start && currentTime <= seg.end
                return (
                  <button
                    key={seg.id}
                    ref={isActive ? activeSegRef : null}
                    type="button"
                    onClick={() => onSeek(seg.start)}
                    className={`flex w-full items-start gap-3 rounded-lg px-3 py-2 text-left transition ${
                      isActive
                        ? 'border border-indigo-500/40 bg-indigo-500/10'
                        : 'border border-transparent hover:bg-white/[0.04]'
                    }`}
                  >
                    <span
                      className={`font-mono-ts mt-0.5 shrink-0 rounded px-1.5 py-0.5 text-[11px] font-medium ${
                        isActive
                          ? 'bg-indigo-500 text-white'
                          : 'bg-white/5 text-slate-400'
                      }`}
                    >
                      {formatTime(seg.start)}
                    </span>
                    <span
                      className={`text-xs leading-relaxed sm:text-sm ${
                        isActive ? 'text-white' : 'text-slate-300'
                      }`}
                    >
                      {seg.text}
                    </span>
                  </button>
                )
              })
            )}
          </div>
        )}
      </div>
    </div>
  )
}
