import { useEffect, useRef, useState } from 'react'
import {
  Bot,
  Clock,
  Loader2,
  Send,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  User,
} from 'lucide-react'
import { parseTimestampToSeconds } from '../utils/format'

function MessageContent({ content, onSeek }) {
  // Turn inline [MM:SS] or [HH:MM:SS] citations into clickable seek pills
  const regex = /(\[\d{1,2}:\d{2}(?::\d{2})?\])/g
  const parts = String(content || '').split(regex)

  return (
    <div className="whitespace-pre-wrap text-[13px] leading-relaxed">
      {parts.map((part, idx) => {
        const match = part.match(/^\[(\d{1,2}:\d{2}(?::\d{2})?)\]$/)
        if (match) {
          const ts = match[1]
          return (
            <button
              key={idx}
              type="button"
              onClick={() => onSeek(parseTimestampToSeconds(ts))}
              className="font-mono-ts mx-0.5 inline-flex items-center gap-1 rounded bg-indigo-500/20 px-1.5 py-0.5 text-[11px] font-medium text-indigo-300 transition hover:bg-indigo-500/35 hover:text-white"
              title={`Jump to ${ts}`}
            >
              {ts}
            </button>
          )
        }
        return <span key={idx}>{part}</span>
      })}
    </div>
  )
}

export default function ChatAssistant({
  video,
  messages,
  sending,
  onSendMessage,
  onClearChat,
  onSeek,
}) {
  const [input, setInput] = useState('')
  const bottomRef = useRef(null)
  const isReady = video?.status === 'ready'
  const suggested = video?.suggested_questions || []

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, sending])

  const handleSubmit = (e) => {
    e.preventDefault()
    if (!input.trim() || sending || !isReady) return
    const text = input.trim()
    setInput('')
    onSendMessage(text)
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSubmit(e)
    }
  }

  return (
    <div className="flex h-full flex-col rounded-xl border border-white/10 bg-[#10141D] shadow-xl">
      {/* Assistant Header */}
      <div className="flex items-center justify-between border-b border-white/8 px-4 py-3">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-500/15 text-indigo-400">
            <Bot className="h-4 w-4" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-white">Video AI Assistant</h2>
            <div className="flex items-center gap-1 text-[11px] text-emerald-400">
              <ShieldCheck className="h-3 w-3" />
              <span>Strict video-only grounding</span>
            </div>
          </div>
        </div>

        {messages.length > 0 && (
          <button
            type="button"
            onClick={onClearChat}
            className="rounded-lg p-1.5 text-slate-400 transition hover:bg-white/5 hover:text-rose-400"
            title="Clear chat history"
          >
            <Trash2 className="h-4 w-4" />
          </button>
        )}
      </div>

      {/* Messages Feed */}
      <div className="flex-1 space-y-4 overflow-y-auto p-4">
        {messages.length === 0 ? (
          <div className="flex h-full flex-col justify-center py-6">
            <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-2xl border border-white/10 bg-[#161C29] text-indigo-400">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <p className="text-center text-sm font-medium text-slate-200">
              Ask anything about this video
            </p>
            <p className="mx-auto mt-1 max-w-xs text-center text-xs leading-relaxed text-slate-500">
              This assistant strictly answers from the video&apos;s transcript with clickable timestamps and declines off-topic questions.
            </p>

            {isReady && suggested.length > 0 && (
              <div className="mt-5 space-y-2">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Suggested questions
                </p>
                {suggested.map((q, idx) => (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => onSendMessage(q)}
                    className="block w-full rounded-xl border border-white/8 bg-[#0C0F17] px-3.5 py-2.5 text-left text-xs text-slate-300 transition hover:border-indigo-500/40 hover:bg-[#151B28] hover:text-white"
                  >
                    {q}
                  </button>
                ))}
              </div>
            )}
          </div>
        ) : (
          messages.map((msg) => {
            const isUser = msg.role === 'user'
            return (
              <div
                key={msg.id}
                className={`flex gap-2.5 ${isUser ? 'justify-end' : 'justify-start'}`}
              >
                {!isUser && (
                  <div
                    className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg ${
                      msg.refused
                        ? 'bg-amber-500/15 text-amber-400'
                        : 'bg-indigo-500/15 text-indigo-400'
                    }`}
                  >
                    {msg.refused ? (
                      <ShieldAlert className="h-3.5 w-3.5" />
                    ) : (
                      <Bot className="h-3.5 w-3.5" />
                    )}
                  </div>
                )}

                <div
                  className={`max-w-[85%] rounded-2xl px-3.5 py-2.5 ${
                    isUser
                      ? 'bg-indigo-600 text-white'
                      : msg.refused
                        ? 'border border-amber-500/25 bg-amber-500/5 text-amber-100'
                        : 'border border-white/8 bg-[#161B26] text-slate-200'
                  }`}
                >
                  {isUser ? (
                    <p className="whitespace-pre-wrap text-[13px] leading-relaxed">
                      {msg.content}
                    </p>
                  ) : (
                    <>
                      <MessageContent content={msg.content} onSeek={onSeek} />
                      {msg.citations?.length > 0 && (
                        <div className="mt-2.5 flex flex-wrap items-center gap-1.5 border-t border-white/8 pt-2">
                          <span className="text-[10px] font-medium uppercase tracking-wider text-slate-500">
                            Moments:
                          </span>
                          {msg.citations.map((c, idx) => (
                            <button
                              key={idx}
                              type="button"
                              onClick={() => onSeek(c.seconds)}
                              className="font-mono-ts inline-flex items-center gap-1 rounded-md border border-indigo-500/30 bg-indigo-500/10 px-2 py-0.5 text-[11px] font-medium text-indigo-300 transition hover:bg-indigo-500/25"
                            >
                              <Clock className="h-2.5 w-2.5" />
                              {c.timestamp}
                            </button>
                          ))}
                        </div>
                      )}
                    </>
                  )}
                </div>

                {isUser && (
                  <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-white/10 text-slate-300">
                    <User className="h-3.5 w-3.5" />
                  </div>
                )}
              </div>
            )
          })
        )}

        {sending && (
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-indigo-500/15 text-indigo-400">
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            </div>
            <div className="rounded-2xl border border-white/8 bg-[#161B26] px-3.5 py-2.5 text-xs text-slate-400">
              Searching video transcript &amp; verifying answer...
            </div>
          </div>
        )}

        <div ref={bottomRef} />
      </div>

      {/* Input Box */}
      <form onSubmit={handleSubmit} className="border-t border-white/8 p-3">
        <div className="flex items-end gap-2 rounded-xl border border-white/10 bg-[#090B10] p-2 focus-within:border-indigo-500">
          <textarea
            rows={1}
            value={input}
            disabled={!isReady || sending}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={
              isReady
                ? 'Ask a question strictly about this video...'
                : 'Waiting for video processing...'
            }
            className="max-h-28 flex-1 resize-none bg-transparent px-2 py-1 text-sm text-slate-100 placeholder-slate-500 outline-none disabled:cursor-not-allowed disabled:opacity-50"
          />
          <button
            type="submit"
            disabled={!isReady || sending || !input.trim()}
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-indigo-600 text-white transition hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-40"
            title="Send message"
          >
            <Send className="h-4 w-4" />
          </button>
        </div>
      </form>
    </div>
  )
}
