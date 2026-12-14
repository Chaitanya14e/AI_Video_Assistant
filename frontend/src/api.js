const API_ORIGIN =
  import.meta.env.VITE_API_BASE_URL !== undefined
    ? import.meta.env.VITE_API_BASE_URL
    : import.meta.env.DEV
      ? 'http://127.0.0.1:8000'
      : ''

export function resolveMediaUrl(pathOrUrl) {
  if (!pathOrUrl) return ''
  if (pathOrUrl.startsWith('http://') || pathOrUrl.startsWith('https://')) {
    return pathOrUrl
  }
  return `${API_ORIGIN}${pathOrUrl}`
}

async function apiRequest(path, options = {}) {
  const res = await fetch(`${API_ORIGIN}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    },
    ...options,
  })
  if (!res.ok) {
    let detail = `Request failed (${res.status})`
    try {
      const data = await res.json()
      if (data?.detail) detail = data.detail
    } catch {
      // ignore json parse errors
    }
    throw new Error(detail)
  }
  return res.json()
}

export function fetchLanguages() {
  return apiRequest('/api/languages')
}

export function fetchVideos() {
  return apiRequest('/api/videos')
}

export function fetchVideo(videoId) {
  return apiRequest(`/api/videos/${videoId}`)
}

export function ingestVideoUrl(url, language, title = '') {
  return apiRequest('/api/videos/url', {
    method: 'POST',
    body: JSON.stringify({ url, language, title: title || null }),
  })
}

export function uploadVideoFile(file, language, title = '', onProgress) {
  const xhr = new XMLHttpRequest()
  const formData = new FormData()
  formData.append('file', file)
  formData.append('language', language)
  formData.append('title', title)

  const promise = new Promise((resolve, reject) => {
    xhr.open('POST', `${API_ORIGIN}/api/videos/upload`)

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && typeof onProgress === 'function') {
        const pct = Math.round((event.loaded / event.total) * 100)
        onProgress({ loaded: event.loaded, total: event.total, percent: pct })
      }
    }

    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText))
        } catch {
          reject(new Error('Invalid server response after upload.'))
        }
      } else {
        let msg = `Upload failed (${xhr.status})`
        try {
          const parsed = JSON.parse(xhr.responseText)
          if (parsed?.detail) msg = parsed.detail
        } catch {
          // ignore
        }
        reject(new Error(msg))
      }
    }

    xhr.onerror = () => reject(new Error('Network error while uploading video.'))
    xhr.onabort = () => reject(new Error('Upload cancelled.'))
    xhr.send(formData)
  })

  return {
    promise,
    abort: () => xhr.abort(),
  }
}

export function generateSummary(videoId, language, forceRegenerate = false) {
  return apiRequest(`/api/videos/${videoId}/summary`, {
    method: 'POST',
    body: JSON.stringify({ language, force_regenerate: forceRegenerate }),
  })
}

export function searchTimestamps(videoId, query) {
  const params = new URLSearchParams({ q: query })
  return apiRequest(`/api/videos/${videoId}/search?${params.toString()}`)
}

export function fetchChatHistory(videoId) {
  return apiRequest(`/api/videos/${videoId}/chat`)
}

export function sendChatMessage(videoId, message) {
  return apiRequest(`/api/videos/${videoId}/chat`, {
    method: 'POST',
    body: JSON.stringify({ message }),
  })
}

export function clearChatHistory(videoId) {
  return apiRequest(`/api/videos/${videoId}/chat`, { method: 'DELETE' })
}

export function deleteVideo(videoId) {
  return apiRequest(`/api/videos/${videoId}`, { method: 'DELETE' })
}
