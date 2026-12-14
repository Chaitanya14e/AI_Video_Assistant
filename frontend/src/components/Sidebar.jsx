import {
  AlertTriangle,
  Film,
  Loader2,
  PanelLeftClose,
  PlaySquare,
  Plus,
  Trash2,
} from 'lucide-react'
import { formatTime } from '../utils/format'

export default function Sidebar({
  videos,
  selectedId,
  onSelectVideo,
  onNewVideo,
  onDeleteVideo,
  collapsed,
  onToggleCollapse,
}) {
  if (collapsed) return null

  return (
    <aside className="flex h-full w-72 shrink-0 flex-col border-r border-white/8 bg-[#0C0F17]">
      <div className="flex items-center justify-between border-b border-white/8 px-4 py-3.5">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-white shadow-md shadow-indigo-600/25">
            <Film className="h-4 w-4" />
          </div>
          <div>
            <span className="text-sm font-semibold tracking-tight text-white">Veloce AI</span>
            <p className="text-[10px] text-slate-500">Video Assistant</p>
          </div>
        </div>
        <button
          type="button"
          onClick={onToggleCollapse}
          className="rounded-lg p-1.5 text-slate-400 transition hover:bg-white/5 hover:text-slate-200"
          title="Collapse sidebar"
        >
          <PanelLeftClose className="h-4 w-4" />
        </button>
      </div>

      <div className="p-3">
        <button
          type="button"
          onClick={onNewVideo}
          className="flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 px-3.5 py-2.5 text-xs font-semibold text-white shadow-sm transition hover:bg-indigo-500"
        >
          <Plus className="h-4 w-4" />
          New Video
        </button>
      </div>

      <div className="px-4 pb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
        Library ({videos.length})
      </div>

      <div className="flex-1 space-y-1 overflow-y-auto px-2.5 pb-4">
        {videos.length === 0 ? (
          <div className="rounded-xl border border-dashed border-white/10 p-4 text-center text-xs text-slate-500">
            No videos yet. Upload a video or paste a URL to start.
          </div>
        ) : (
          videos.map((v) => {
            const active = v.id === selectedId
            const isProcessing = v.status === 'processing' || v.status === 'uploading'
            const isFailed = v.status === 'failed'

            return (
              <div
                key={v.id}
                onClick={() => onSelectVideo(v.id)}
                className={`group flex cursor-pointer items-center justify-between gap-2 rounded-xl px-3 py-2.5 transition ${
                  active
                    ? 'border border-indigo-500/35 bg-indigo-500/12 text-white'
                    : 'border border-transparent text-slate-300 hover:bg-white/[0.04]'
                }`}
              >
                <div className="flex min-w-0 items-center gap-2.5">
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#161C29] text-slate-400">
                    {isProcessing ? (
                      <Loader2 className="h-4 w-4 animate-spin text-indigo-400" />
                    ) : isFailed ? (
                      <AlertTriangle className="h-4 w-4 text-rose-400" />
                    ) : v.source_type === 'youtube' ? (
                      <PlaySquare className="h-4 w-4 text-rose-400" />
                    ) : (
                      <Film className="h-4 w-4 text-indigo-400" />
                    )}
                  </div>
                  <div className="min-w-0">
                    <p className="truncate text-xs font-medium">{v.title}</p>
                    <p className="mt-0.5 text-[11px] text-slate-500">
                      {isProcessing
                        ? `${v.progress || 0}% · ${v.stage || 'Processing'}`
                        : isFailed
                          ? 'Processing failed'
                          : v.duration_seconds > 0
                            ? formatTime(v.duration_seconds)
                            : 'Ready'}
                    </p>
                  </div>
                </div>

                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation()
                    onDeleteVideo(v.id)
                  }}
                  className="rounded-md p-1 text-slate-500 opacity-0 transition group-hover:opacity-100 hover:bg-white/10 hover:text-rose-400"
                  title="Delete video"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            )
          })
        )}
      </div>
    </aside>
  )
}
