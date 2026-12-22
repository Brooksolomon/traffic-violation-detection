// Thin client for the FastAPI backend (SDD 6.1 subset + jobs).

export type JobStatus = 'queued' | 'running' | 'done' | 'failed' | 'cancelled'
export type Mode = 'plates' | 'violations'

export interface Plate {
  id: number
  text: string
  status: 'read' | 'low_confidence' | 'unreadable'
  partial: boolean
  mean_char_conf: number | null
  agreement: number
  frames_seen: number
  frames_read: number
  median_width_px: number
  start_s: number
  end_s: number
  crop: string | null
  track_ids: number[]
}

export interface PlateResult {
  video: string
  fps: number
  frames: number
  frames_with_plate: number
  annotated_video: string | null
  plates: Plate[]
}

// Plate read attached to a flagged vehicle. text is '' when a plate was found but was too small to read.
export interface PlateRead { text: string; partial: boolean; text_corrected?: string }

export interface JobViolation {
  id: string
  type: string
  track_id: number
  vehicle_class: string
  start_t: number
  end_t: number
  measurement: Record<string, unknown>
  confidence: number
  plate?: PlateRead | null  // undefined on scans made before plate reading was attached
}

export interface ViolationResult {
  tracks: number
  candidates: number
  by_type: Record<string, number>
  evidence_job: string
  calibration_status: string
  // present for jobs processed since the annotated result video was added
  fps?: number
  duration_s?: number
  annotated_video?: string | null
  violations?: JobViolation[]
}

export interface Job {
  id: string
  mode: Mode
  status: JobStatus
  progress: number
  created: number
  started?: number
  finished?: number
  filename: string
  error?: string
  options: { calibration?: string; stride: number; ethiopian_format: boolean }
  result?: PlateResult | ViolationResult
  // list view only: what the job looks for, and how many vehicles it flagged
  checks?: string[]
  flagged?: number | null
}

export interface Violation {
  id: string
  camera_id: string
  type: string
  track_id: number
  vehicle_class: string
  start_t: number
  end_t: number
  measurement: Record<string, unknown>
  confidence: number
  plate: PlateRead | null
  assets: { file: string; sha256: string }[]
  state: string
  history?: { t: number; reviewer: string; from: string; to: string; reason?: string }[]
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, init)
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`
    try {
      const body = await r.json()
      msg = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail ?? body)
    } catch { /* not json */ }
    throw new Error(msg)
  }
  return r.json() as Promise<T>
}

// Demo build (VITE_DEMO=1, see tools/build_demo.py): no server, saved results are read from static files.
export const DEMO = import.meta.env.VITE_DEMO === '1'

const saved = new Map<string, Promise<unknown>>()
function load<T>(path: string): Promise<T> {
  let p = saved.get(path)
  if (!p) {
    p = req<T>(path)
    p.catch(() => saved.delete(path))  // allow a retry after a network error
    saved.set(path, p)
  }
  return p as Promise<T>
}

const readOnly = () => Promise.reject(new Error('This demo is read-only.'))

const serverApi = {
  jobs: () => req<Job[]>('/api/v1/jobs'),
  job: (id: string) => req<Job>(`/api/v1/jobs/${id}`),
  cancel: (id: string) => req(`/api/v1/jobs/${id}/cancel`, { method: 'POST' }),
  calibrations: () => req<string[]>('/api/v1/calibrations'),
  jobFile: (id: string, name: string) => `/api/v1/jobs/${id}/files/${name}`,

  // upload with progress (fetch has no upload progress)
  createJob(form: FormData, onProgress: (f: number) => void): Promise<Job> {
    return new Promise((resolve, reject) => {
      const x = new XMLHttpRequest()
      x.open('POST', '/api/v1/jobs')
      x.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total)
      x.onload = () => {
        if (x.status >= 200 && x.status < 300) resolve(JSON.parse(x.responseText))
        else {
          let msg = `${x.status}`
          try { msg = JSON.parse(x.responseText).detail ?? msg } catch { /* */ }
          reject(new Error(msg))
        }
      }
      x.onerror = () => reject(new Error('network error'))
      x.send(form)
    })
  },

  violations: (q: Record<string, string> = {}) =>
    req<Violation[]>('/api/v1/violations?' + new URLSearchParams(q)),
  violation: (id: string) => req<Violation>(`/api/v1/violations/${id}`),
  asset: (id: string, file: string) => `/api/v1/violations/${id}/assets/${file}`,
  review: (id: string, body: { decision: string; reviewer: string; reason?: string; plate_fix?: string }) =>
    req<Violation>(`/api/v1/violations/${id}/review`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
}

const demoApi: typeof serverApi = {
  jobs: () => load<Job[]>('/demo/jobs.json'),
  job: (id: string) => load<Job>(`/demo/jobs/${id}/job.json`),
  cancel: () => readOnly(),
  calibrations: () => Promise.resolve<string[]>([]),
  jobFile: (id: string, name: string) => `/demo/jobs/${id}/${name}`,
  createJob: () => readOnly(),
  violations: async (q: Record<string, string> = {}) =>
    (await load<Violation[]>('/demo/violations.json'))
      .filter((v) => (!q.state || v.state === q.state) && (!q.type || v.type === q.type)),
  violation: async (id: string) => {
    const v = (await load<Violation[]>('/demo/violations.json')).find((x) => x.id === id)
    if (!v) throw new Error('violation not found')
    return v
  },
  asset: (id: string, file: string) => `/demo/evidence/${id}/${file}`,
  review: () => readOnly(),
}

export const api = DEMO ? demoApi : serverApi

export const fmtTime = (s: number) => {
  const m = Math.floor(s / 60)
  return `${m}:${(s - m * 60).toFixed(1).padStart(4, '0')}`
}
export const fmtAgo = (t: number) => {
  const d = Date.now() / 1000 - t
  if (d < 60) return 'just now'
  if (d < 3600) return `${Math.floor(d / 60)} min ago`
  if (d < 86400) return `${Math.floor(d / 3600)} h ago`
  return new Date(t * 1000).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
}
