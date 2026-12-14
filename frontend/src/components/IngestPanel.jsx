import { useRef, useState } from 'react'
import {
  AlertCircle,
  CheckCircle2,
  FileVideo,
  Globe,
  Link2,
  Loader2,
  Sparkles,
  UploadCloud,
  X,
} from 'lucide-react'
import { ingestVideoUrl, uploadVideoFile } from '../api'
import { extractYoutubeIdClient, formatBytes } from '../utils/format'

const MAX_BYTES = 1024 * 1024 * 1024 // 1 GB

export default function IngestPanel({ languages, onVideoCreated }) {
  const [mode, setMode] = useState('upload') // 'upload' | 'url'
  const [selectedFile, setSelectedFile] = useState(null)
  const [dragOver, setDragOver] = useState(false)
  const [url, setUrl] = useState('')
  const [title, setTitle] = useState('')
  const [language, setLanguage] = useState('en')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [uploadProgress, setUploadProgress] = useState(null)
  const [error, setError] = useState('')

  const fileInputRef = useRef(null)
  const abortUploadRef = useRef(null)

  const ytPreviewId = mode === 'url' ? extractYoutubeIdClient(url) : null

  const handleFileSelect = (file) => {
    setError('')
    if (!file) return
    if (file.size > MAX_BYTES) {
      setError(`File size (${formatBytes(file.size)}) exceeds the 1 GB maximum limit.`)
      return
    }
    setSelectedFile(file)
  }

  const handleDrop = (e) => {
    e.preventDefault()
    setDragOver(false)
    const file = e.dataTransfer.files?.[0]
    handleFileSelect(file)
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')

    if (mode === 'upload') {
      if (!selectedFile) {
        setError('Please select a video file to upload.')
        return
      }
      setIsSubmitting(true)
      setUploadProgress({ loaded: 0, total: selectedFile.size, percent: 0 })
      const { promise, abort } = uploadVideoFile(selectedFile, language, title, (prog) => {
        setUploadProgress(prog)
      })
      abortUploadRef.current = abort

      try {
        const video = await promise
        setSelectedFile(null)
        setTitle('')
        setUploadProgress(null)
        onVideoCreated(video, language)
      } catch (err) {
        setError(err.message || 'Upload failed.')
      } finally {
        setIsSubmitting(false)
        abortUploadRef.current = null
      }
      return
    }

    if (!url.trim()) {
      setError('Please enter a YouTube or video URL.')
      return
    }
    setIsSubmitting(true)
    try {
      const video = await ingestVideoUrl(url.trim(), language, title.trim())
      setUrl('')
      setTitle('')
      onVideoCreated(video, language)
    } catch (err) {
      setError(err.message || 'Failed to ingest URL.')
    } finally {
      setIsSubmitting(false)
    }
  }

  const handleCancelUpload = () => {
    abortUploadRef.current?.()
    setIsSubmitting(false)
    setUploadProgress(null)
  }

  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col justify-center px-4 py-10 sm:px-6">
      <div className="mb-8 text-center">
        <div className="mx-auto mb-4 inline-flex items-center gap-2 rounded-full border border-indigo-500/25 bg-indigo-500/10 px-3.5 py-1 text-xs font-medium text-indigo-300">
          <Sparkles className="h-3.5 w-3.5" />
          Whisper Transcription · Multi-Language Summary · Strict Video RAG
        </div>
        <h1 className="text-3xl font-semibold tracking-tight text-white sm:text-4xl">
          Analyze any video in seconds
        </h1>
        <p className="mx-auto mt-2.5 max-w-xl text-sm leading-relaxed text-slate-400">
          Upload a video up to 1 GB or paste a YouTube link. Search exact timestamps, generate summaries in 12+ languages, and chat strictly within the video&apos;s content.
        </p>
      </div>

      <div className="rounded-2xl border border-white/10 bg-[#10141D] p-5 shadow-2xl sm:p-7">
        {/* Mode Switcher */}
        <div className="mb-6 grid grid-cols-2 gap-2 rounded-xl border border-white/8 bg-[#090B10] p-1">
          <button
            type="button"
            disabled={isSubmitting}
            onClick={() => {
              setMode('upload')
              setError('')
            }}
            className={`flex items-center justify-center gap-2 rounded-lg py-2.5 text-sm font-medium transition ${
              mode === 'upload'
                ? 'bg-[#191F2E] text-white shadow-sm'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <UploadCloud className="h-4 w-4 text-indigo-400" />
            Upload Video (up to 1 GB)
          </button>
          <button
            type="button"
            disabled={isSubmitting}
            onClick={() => {
              setMode('url')
              setError('')
            }}
            className={`flex items-center justify-center gap-2 rounded-lg py-2.5 text-sm font-medium transition ${
              mode === 'url'
                ? 'bg-[#191F2E] text-white shadow-sm'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Link2 className="h-4 w-4 text-indigo-400" />
            Video URL / YouTube
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-5">
          {mode === 'upload' ? (
            <div>
              <input
                ref={fileInputRef}
                type="file"
                accept="video/*,audio/*,.mkv,.mov,.mp4,.webm,.avi,.m4v"
                className="hidden"
                onChange={(e) => handleFileSelect(e.target.files?.[0])}
              />
              {!selectedFile ? (
                <div
                  onDragOver={(e) => {
                    e.preventDefault()
                    setDragOver(true)
                  }}
                  onDragLeave={() => setDragOver(false)}
                  onDrop={handleDrop}
                  onClick={() => fileInputRef.current?.click()}
                  className={`flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed px-6 py-10 text-center transition ${
                    dragOver
                      ? 'border-indigo-400 bg-indigo-500/10'
                      : 'border-white/15 bg-[#0C0F17] hover:border-indigo-400/50 hover:bg-[#131826]'
                  }`}
                >
                  <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-xl border border-white/10 bg-[#171C2A]">
                    <UploadCloud className="h-6 w-6 text-indigo-400" />
                  </div>
                  <p className="text-sm font-medium text-slate-200">
                    Drop your video here or <span className="text-indigo-400 underline underline-offset-4">browse files</span>
                  </p>
                  <p className="mt-1.5 text-xs text-slate-500">
                    MP4, MOV, MKV, WebM, AVI, M4V, MP3, WAV · Up to 1 GB supported via streamed upload
                  </p>
                </div>
              ) : (
                <div className="rounded-xl border border-white/10 bg-[#0C0F17] p-4">
                  <div className="flex items-center justify-between gap-3">
                    <div className="flex min-w-0 items-center gap-3">
                      <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-indigo-500/15 text-indigo-400">
                        <FileVideo className="h-5 w-5" />
                      </div>
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium text-slate-100">{selectedFile.name}</p>
                        <p className="text-xs text-slate-400">{formatBytes(selectedFile.size)}</p>
                      </div>
                    </div>
                    {!isSubmitting && (
                      <button
                        type="button"
                        onClick={() => setSelectedFile(null)}
                        className="rounded-lg p-1.5 text-slate-400 hover:bg-white/5 hover:text-slate-200"
                        title="Remove file"
                      >
                        <X className="h-4 w-4" />
                      </button>
                    )}
                  </div>

                  {uploadProgress && (
                    <div className="mt-4">
                      <div className="mb-1.5 flex items-center justify-between text-xs">
                        <span className="text-slate-300">
                          Uploading ({formatBytes(uploadProgress.loaded)} / {formatBytes(uploadProgress.total)})
                        </span>
                        <span className="font-mono-ts font-medium text-indigo-300">{uploadProgress.percent}%</span>
                      </div>
                      <div className="h-2 w-full overflow-hidden rounded-full bg-white/10">
                        <div
                          className="h-full rounded-full bg-indigo-500 transition-all duration-200"
                          style={{ width: `${uploadProgress.percent}%` }}
                        />
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          ) : (
            <div className="space-y-3">
              <label className="block text-xs font-medium uppercase tracking-wider text-slate-400">
                Video or YouTube URL
              </label>
              <div className="relative">
                <Link2 className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-slate-500" />
                <input
                  type="url"
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  placeholder="https://www.youtube.com/watch?v=... or direct video link"
                  disabled={isSubmitting}
                  className="w-full rounded-xl border border-white/10 bg-[#0C0F17] py-3 pr-4 pl-10 text-sm text-slate-100 placeholder-slate-500 outline-none transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
                />
              </div>
              {ytPreviewId && (
                <div className="flex items-center gap-3 rounded-xl border border-emerald-500/20 bg-emerald-500/5 p-2.5">
                  <img
                    src={`https://img.youtube.com/vi/${ytPreviewId}/mqdefault.jpg`}
                    alt="YouTube preview"
                    className="h-12 w-20 rounded-lg object-cover"
                  />
                  <div className="min-w-0 text-xs">
                    <div className="flex items-center gap-1.5 font-medium text-emerald-300">
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      YouTube video detected
                    </div>
                    <p className="mt-0.5 text-slate-400">
                      Ready to extract captions or Whisper audio transcript
                    </p>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Optional Title + Initial Summary Language */}
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-400">
                Title <span className="text-slate-600">(optional)</span>
              </label>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Auto-detected if left blank"
                disabled={isSubmitting}
                className="w-full rounded-xl border border-white/10 bg-[#0C0F17] px-3.5 py-2.5 text-sm text-slate-100 placeholder-slate-500 outline-none transition focus:border-indigo-500"
              />
            </div>

            <div>
              <label className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-slate-400">
                <Globe className="h-3.5 w-3.5 text-indigo-400" />
                Summary Language
              </label>
              <select
                value={language}
                onChange={(e) => setLanguage(e.target.value)}
                disabled={isSubmitting}
                className="w-full rounded-xl border border-white/10 bg-[#0C0F17] px-3.5 py-2.5 text-sm text-slate-100 outline-none transition focus:border-indigo-500"
              >
                {languages.map((lang) => (
                  <option key={lang.code} value={lang.code}>
                    {lang.name} ({lang.native})
                  </option>
                ))}
              </select>
            </div>
          </div>

          {error && (
            <div className="flex items-start gap-2.5 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-300">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <div className="flex items-center gap-3 pt-1">
            <button
              type="submit"
              disabled={isSubmitting}
              className="flex flex-1 items-center justify-center gap-2 rounded-xl bg-indigo-600 px-5 py-3 text-sm font-semibold text-white shadow-lg shadow-indigo-600/20 transition hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {isSubmitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  {mode === 'upload' ? 'Uploading video...' : 'Starting extraction...'}
                </>
              ) : (
                <>
                  <Sparkles className="h-4 w-4" />
                  Extract &amp; Analyze Video
                </>
              )}
            </button>
            {isSubmitting && mode === 'upload' && (
              <button
                type="button"
                onClick={handleCancelUpload}
                className="rounded-xl border border-white/10 bg-[#191F2E] px-4 py-3 text-sm font-medium text-slate-300 hover:bg-white/10"
              >
                Cancel
              </button>
            )}
          </div>
        </form>
      </div>
    </div>
  )
}
