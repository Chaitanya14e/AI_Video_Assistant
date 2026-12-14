import { forwardRef, useEffect, useImperativeHandle, useRef } from 'react'
import { Film } from 'lucide-react'
import { resolveMediaUrl } from '../api'

let ytApiPromise = null

function loadYouTubeApi() {
  if (typeof window === 'undefined') return Promise.resolve(null)
  if (window.YT && window.YT.Player) return Promise.resolve(window.YT)
  if (ytApiPromise) return ytApiPromise

  ytApiPromise = new Promise((resolve) => {
    const prevCallback = window.onYouTubeIframeAPIReady
    window.onYouTubeIframeAPIReady = () => {
      if (typeof prevCallback === 'function') prevCallback()
      resolve(window.YT)
    }
    const existing = document.querySelector('script[src="https://www.youtube.com/iframe_api"]')
    if (!existing) {
      const tag = document.createElement('script')
      tag.src = 'https://www.youtube.com/iframe_api'
      document.head.appendChild(tag)
    }
  })

  return ytApiPromise
}

const VideoPlayer = forwardRef(function VideoPlayer({ video, onTimeUpdate }, ref) {
  const wrapperRef = useRef(null)
  const htmlVideoRef = useRef(null)
  const ytContainerRef = useRef(null)
  const ytPlayerRef = useRef(null)
  const ytReadyRef = useRef(false)
  const pendingSeekRef = useRef(null)
  const pollTimerRef = useRef(null)

  const youtubeId = video?.youtube_id
  const mediaSrc = !youtubeId ? resolveMediaUrl(video?.playback_url) : ''

  useImperativeHandle(ref, () => ({
    seekTo(seconds) {
      const target = Math.max(0, Number(seconds) || 0)
      wrapperRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })

      if (youtubeId) {
        if (ytPlayerRef.current && ytReadyRef.current) {
          ytPlayerRef.current.seekTo(target, true)
          ytPlayerRef.current.playVideo?.()
        } else {
          pendingSeekRef.current = target
        }
      } else if (htmlVideoRef.current) {
        htmlVideoRef.current.currentTime = target
        htmlVideoRef.current.play().catch(() => {})
      }
    },
  }))

  useEffect(() => {
    const containerEl = ytContainerRef.current
    if (!youtubeId || !containerEl) return undefined
    let cancelled = false

    loadYouTubeApi().then((YT) => {
      if (cancelled || !YT) return

      if (ytPlayerRef.current) {
        try {
          ytPlayerRef.current.destroy()
        } catch {
          // ignore
        }
        ytPlayerRef.current = null
      }

      // Mount inside a dedicated child node so YT.Player replacing it never touches React's ref element
      const mountNode = document.createElement('div')
      mountNode.style.width = '100%'
      mountNode.style.height = '100%'
      containerEl.innerHTML = ''
      containerEl.appendChild(mountNode)

      ytReadyRef.current = false
      ytPlayerRef.current = new YT.Player(mountNode, {
        width: '100%',
        height: '100%',
        videoId: youtubeId,
        playerVars: {
          rel: 0,
          modestbranding: 1,
          playsinline: 1,
          enablejsapi: 1,
          origin: window.location.origin,
        },
        events: {
          onReady: (event) => {
            if (cancelled) return
            ytReadyRef.current = true
            const iframe = event.target?.getIframe?.()
            if (iframe) {
              iframe.style.width = '100%'
              iframe.style.height = '100%'
              iframe.style.display = 'block'
            }
            if (pendingSeekRef.current !== null) {
              const sec = pendingSeekRef.current
              pendingSeekRef.current = null
              event.target.seekTo(sec, true)
              event.target.playVideo?.()
            }
          },
          onStateChange: (event) => {
            if (event.data === YT.PlayerState.PLAYING) {
              if (pollTimerRef.current) clearInterval(pollTimerRef.current)
              pollTimerRef.current = setInterval(() => {
                if (ytPlayerRef.current?.getCurrentTime && onTimeUpdate) {
                  onTimeUpdate(ytPlayerRef.current.getCurrentTime())
                }
              }, 500)
            } else if (pollTimerRef.current) {
              clearInterval(pollTimerRef.current)
              pollTimerRef.current = null
            }
          },
        },
      })
    })

    return () => {
      cancelled = true
      if (pollTimerRef.current) {
        clearInterval(pollTimerRef.current)
        pollTimerRef.current = null
      }
      if (ytPlayerRef.current) {
        try {
          ytPlayerRef.current.destroy()
        } catch {
          // ignore
        }
        ytPlayerRef.current = null
      }
      if (containerEl) {
        containerEl.innerHTML = ''
      }
      ytReadyRef.current = false
    }
  }, [youtubeId, onTimeUpdate])

  if (youtubeId) {
    return (
      <div
        ref={wrapperRef}
        className="relative aspect-video w-full shrink-0 overflow-hidden rounded-xl border border-white/10 bg-black shadow-2xl"
      >
        <div ref={ytContainerRef} className="h-full w-full" />
      </div>
    )
  }

  if (mediaSrc) {
    return (
      <div
        ref={wrapperRef}
        className="relative aspect-video w-full shrink-0 overflow-hidden rounded-xl border border-white/10 bg-black shadow-2xl"
      >
        <video
          ref={htmlVideoRef}
          key={mediaSrc}
          src={mediaSrc}
          controls
          preload="metadata"
          onTimeUpdate={(e) => onTimeUpdate?.(e.currentTarget.currentTime)}
          className="h-full w-full object-contain"
        />
      </div>
    )
  }

  return (
    <div
      ref={wrapperRef}
      className="flex aspect-video w-full shrink-0 flex-col items-center justify-center rounded-xl border border-white/10 bg-[#10141E] text-slate-400"
    >
      <Film className="mb-2 h-9 w-9 text-slate-600" />
      <p className="text-sm font-medium text-slate-300">{video?.title || 'Video source'}</p>
      <p className="mt-1 text-xs text-slate-500">Audio extracted for transcript & AI analysis</p>
    </div>
  )
})

export default VideoPlayer
