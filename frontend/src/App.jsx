import { useCallback, useEffect, useRef, useState } from 'react'
import {
  AlertCircle,
  Clock,
  Globe,
  Loader2,
  PanelLeftOpen,
  Plus,
} from 'lucide-react'
import {
  clearChatHistory,
  deleteVideo,
  fetchChatHistory,
  fetchLanguages,
  fetchVideo,
  fetchVideos,
  generateSummary,
  sendChatMessage,
} from './api'
import ChatAssistant from './components/ChatAssistant'
import IngestPanel from './components/IngestPanel'
import Sidebar from './components/Sidebar'
import SummaryAndTranscript from './components/SummaryAndTranscript'
import TimestampSearch from './components/TimestampSearch'
import VideoPlayer from './components/VideoPlayer'
import { formatTime } from './utils/format'

const DEFAULT_LANGUAGES = [
  { code: 'en', name: 'English', native: 'English' },
  { code: 'hi', name: 'Hindi', native: 'हिन्दी' },
  { code: 'es', name: 'Spanish', native: 'Español' },
  { code: 'fr', name: 'French', native: 'Français' },
  { code: 'de', name: 'German', native: 'Deutsch' },
  { code: 'pt', name: 'Portuguese', native: 'Português' },
  { code: 'ja', name: 'Japanese', native: '日本語' },
  { code: 'ko', name: 'Korean', native: '한국어' },
  { code: 'zh', name: 'Chinese (Simplified)', native: '简体中文' },
  { code: 'ar', name: 'Arabic', native: 'العربية' },
]

export default function App() {
  const [languages, setLanguages] = useState(DEFAULT_LANGUAGES)
  const [videos, setVideos] = useState([])
  const [selectedId, setSelectedId] = useState(null)
  const [activeVideo, setActiveVideo] = useState(null)
  const [selectedLanguage, setSelectedLanguage] = useState('en')
  const [summaryLoading, setSummaryLoading] = useState(false)
  const [chatMessages, setChatMessages] = useState([])
  const [chatSending, setChatSending] = useState(false)
  const [currentTime, setCurrentTime] = useState(0)
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)

  const playerRef = useRef(null)

  const refreshVideosList = useCallback(async () => {
    try {
      const list = await fetchVideos()
      setVideos(list)
    } catch {
      // ignore transient errors
    }
  }, [])

  useEffect(() => {
    fetchLanguages()
      .then((langs) => {
        if (Array.isArray(langs) && langs.length > 0) setLanguages(langs)
      })
      .catch(() => {})
    refreshVideosList()
  }, [refreshVideosList])

  const loadVideoDetail = useCallback(async (videoId) => {
    if (!videoId) {
      setActiveVideo(null)
      setChatMessages([])
      return
    }
    try {
      const [detail, chat] = await Promise.all([
        fetchVideo(videoId),
        fetchChatHistory(videoId),
      ])
      setActiveVideo(detail)
      setChatMessages(chat)
      const availableLangs = Object.keys(detail.summaries || {})
      if (availableLangs.length > 0) {
        setSelectedLanguage((prev) =>
          detail.summaries[prev] ? prev : availableLangs[0],
        )
      }
    } catch {
      // ignore
    }
  }, [])

  useEffect(() => {
    if (selectedId) {
      setCurrentTime(0)
      loadVideoDetail(selectedId)
    } else {
      setActiveVideo(null)
      setChatMessages([])
    }
  }, [selectedId, loadVideoDetail])

  // Poll active video while it is processing
  useEffect(() => {
    if (!activeVideo) return undefined
    if (activeVideo.status !== 'processing' && activeVideo.status !== 'uploading') {
      return undefined
    }

    const timer = setInterval(async () => {
      try {
        const updated = await fetchVideo(activeVideo.id)
        setActiveVideo(updated)
        setVideos((prev) =>
          prev.map((item) =>
            item.id === updated.id
              ? {
                  ...item,
                  title: updated.title,
                  status: updated.status,
                  progress: updated.progress,
                  stage: updated.stage,
                  duration_seconds: updated.duration_seconds,
                  thumbnail_url: updated.thumbnail_url,
                }
              : item,
          ),
        )
      } catch {
        // ignore transient polling error
      }
    }, 2000)

    return () => clearInterval(timer)
  }, [activeVideo])

  const handleVideoCreated = (video, initialLang) => {
    setSelectedLanguage(initialLang || 'en')
    setVideos((prev) => [
      {
        id: video.id,
        title: video.title,
        source_type: video.source_type,
        status: video.status,
        progress: video.progress,
        stage: video.stage,
        duration_seconds: video.duration_seconds,
        thumbnail_url: video.thumbnail_url,
        created_at: video.created_at,
      },
      ...prev,
    ])
    setSelectedId(video.id)
    setActiveVideo(video)
    setChatMessages([])
  }

  const handleSelectLanguage = async (langCode) => {
    setSelectedLanguage(langCode)
    if (!activeVideo || activeVideo.status !== 'ready') return
    if (activeVideo.summaries?.[langCode]) return

    setSummaryLoading(true)
    try {
      const summary = await generateSummary(activeVideo.id, langCode)
      setActiveVideo((prev) =>
        prev
          ? {
              ...prev,
              summaries: { ...(prev.summaries || {}), [langCode]: summary },
            }
          : prev,
      )
    } catch (err) {
      alert(err.message || 'Failed to generate summary in selected language.')
    } finally {
      setSummaryLoading(false)
    }
  }

  const handleSeek = useCallback((seconds) => {
    playerRef.current?.seekTo(seconds)
    setCurrentTime(seconds)
  }, [])

  const handleSendMessage = async (text) => {
    if (!activeVideo) return
    const tempId = `temp-${Date.now()}`
    setChatMessages((prev) => [
      ...prev,
      {
        id: tempId,
        video_id: activeVideo.id,
        role: 'user',
        content: text,
        citations: [],
        refused: false,
        created_at: new Date().toISOString(),
      },
    ])
    setChatSending(true)
    try {
      const reply = await sendChatMessage(activeVideo.id, text)
      setChatMessages((prev) => [...prev, reply])
    } catch (err) {
      setChatMessages((prev) => [
        ...prev,
        {
          id: `err-${Date.now()}`,
          video_id: activeVideo.id,
          role: 'assistant',
          content: err.message || 'Failed to reach assistant.',
          citations: [],
          refused: true,
          created_at: new Date().toISOString(),
        },
      ])
    } finally {
      setChatSending(false)
    }
  }

  const handleClearChat = async () => {
    if (!activeVideo) return
    try {
      await clearChatHistory(activeVideo.id)
      setChatMessages([])
    } catch {
      // ignore
    }
  }

  const handleDeleteVideo = async (videoId) => {
    try {
      await deleteVideo(videoId)
      setVideos((prev) => prev.filter((v) => v.id !== videoId))
      if (selectedId === videoId) {
        setSelectedId(null)
        setActiveVideo(null)
      }
    } catch (err) {
      alert(err.message || 'Failed to delete video.')
    }
  }

  const isProcessing =
    activeVideo &&
    (activeVideo.status === 'processing' || activeVideo.status === 'uploading')

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-[#090B10] text-slate-100">
      <Sidebar
        videos={videos}
        selectedId={selectedId}
        onSelectVideo={(id) => setSelectedId(id)}
        onNewVideo={() => {
          setSelectedId(null)
          setActiveVideo(null)
        }}
        onDeleteVideo={handleDeleteVideo}
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed(true)}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top Studio Bar */}
        <header className="flex h-14 shrink-0 items-center justify-between border-b border-white/8 bg-[#0C0F17]/80 px-4 backdrop-blur">
          <div className="flex min-w-0 items-center gap-3">
            {sidebarCollapsed && (
              <button
                type="button"
                onClick={() => setSidebarCollapsed(false)}
                className="rounded-lg border border-white/10 bg-[#141926] p-1.5 text-slate-300 hover:text-white"
                title="Expand sidebar"
              >
                <PanelLeftOpen className="h-4 w-4" />
              </button>
            )}

            {activeVideo ? (
              <div className="flex min-w-0 items-center gap-3">
                <h1 className="truncate text-sm font-semibold text-white sm:text-base">
                  {activeVideo.title}
                </h1>
                {activeVideo.duration_seconds > 0 && (
                  <span className="font-mono-ts hidden shrink-0 items-center gap-1 rounded-md border border-white/10 bg-[#141926] px-2 py-0.5 text-[11px] text-slate-300 sm:inline-flex">
                    <Clock className="h-3 w-3 text-indigo-400" />
                    {formatTime(activeVideo.duration_seconds)}
                  </span>
                )}
                {activeVideo.detected_language && (
                  <span className="hidden shrink-0 items-center gap-1 rounded-md border border-white/10 bg-[#141926] px-2 py-0.5 text-[11px] uppercase text-slate-400 md:inline-flex">
                    <Globe className="h-3 w-3 text-indigo-400" />
                    {activeVideo.detected_language}
                  </span>
                )}
              </div>
            ) : (
              <span className="text-sm font-medium text-slate-300">
                New Video Workspace
              </span>
            )}
          </div>

          {activeVideo && (
            <button
              type="button"
              onClick={() => {
                setSelectedId(null)
                setActiveVideo(null)
              }}
              className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-white/10 bg-[#141926] px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-indigo-500/40 hover:bg-[#1B2234]"
            >
              <Plus className="h-3.5 w-3.5 text-indigo-400" />
              New Video
            </button>
          )}
        </header>

        {/* Main Workspace Content */}
        {!activeVideo ? (
          <main className="flex-1 overflow-y-auto">
            <IngestPanel
              languages={languages}
              onVideoCreated={handleVideoCreated}
            />
          </main>
        ) : (
          <main className="grid min-h-0 flex-1 grid-cols-1 gap-4 overflow-y-auto p-4 lg:grid-cols-12 lg:overflow-hidden">
            {/* Left/Center Column: Player + Search + Summary/Transcript */}
            <div className="block space-y-4 lg:col-span-7 lg:overflow-y-auto lg:pr-1 xl:col-span-8">
              <VideoPlayer
                ref={playerRef}
                video={activeVideo}
                onTimeUpdate={setCurrentTime}
              />

              {isProcessing && (
                <div className="rounded-xl border border-indigo-500/30 bg-indigo-500/10 p-4">
                  <div className="mb-2 flex items-center justify-between text-xs">
                    <span className="flex items-center gap-2 font-medium text-indigo-200">
                      <Loader2 className="h-4 w-4 animate-spin text-indigo-400" />
                      {activeVideo.stage || 'Processing video...'}
                    </span>
                    <span className="font-mono-ts font-semibold text-indigo-300">
                      {activeVideo.progress || 0}%
                    </span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-white/10">
                    <div
                      className="h-full rounded-full bg-indigo-500 transition-all duration-500"
                      style={{ width: `${activeVideo.progress || 5}%` }}
                    />
                  </div>
                </div>
              )}

              {activeVideo.status === 'failed' && (
                <div className="flex items-start gap-3 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-xs text-rose-200">
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
                  <div>
                    <p className="font-semibold">Video processing failed</p>
                    <p className="mt-1 text-rose-300/90">
                      {activeVideo.error || 'An unexpected error occurred.'}
                    </p>
                  </div>
                </div>
              )}

              <TimestampSearch
                key={`search-${activeVideo.id}`}
                videoId={activeVideo.id}
                isReady={activeVideo.status === 'ready'}
                onSeek={handleSeek}
              />

              {activeVideo.status === 'ready' && (
                <SummaryAndTranscript
                  key={`summary-${activeVideo.id}`}
                  video={activeVideo}
                  languages={languages}
                  selectedLanguage={selectedLanguage}
                  summaryLoading={summaryLoading}
                  onSelectLanguage={handleSelectLanguage}
                  currentTime={currentTime}
                  onSeek={handleSeek}
                />
              )}
            </div>

            {/* Right Column: Strict Video Chatbot */}
            <div className="flex min-h-[480px] flex-col lg:col-span-5 lg:min-h-0 xl:col-span-4">
              <ChatAssistant
                video={activeVideo}
                messages={chatMessages}
                sending={chatSending}
                onSendMessage={handleSendMessage}
                onClearChat={handleClearChat}
                onSeek={handleSeek}
              />
            </div>
          </main>
        )}
      </div>
    </div>
  )
}
