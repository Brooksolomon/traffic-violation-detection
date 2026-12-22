import { useEffect, useRef, useState } from 'react'
import { api, DEMO, fmtAgo, type Job, type Mode } from '../api'
import { Panel } from '../hud'
import { StatusBadge, ProgressBar } from '../ui'

export default function Jobs() {
  const [jobs, setJobs] = useState<Job[] | null>(null)
  const [err, setErr] = useState('')
  // sections that have at least one job, laid out side by side
  const present = SECTIONS.filter((sec) => (jobs ?? []).some((j) => sectionOf(j) === sec.key))

  useEffect(() => {
    let stop = false
    const load = () => api.jobs().then((j) => { if (!stop) { setJobs(j); setErr('') } })
      .catch((e) => setErr(String(e.message)))
    load()
    const t = setInterval(load, 2000)
    return () => { stop = true; clearInterval(t) }
  }, [])

  return (
    <div className="page with-rail">
      <div className="page-main">
        <div className="page-head">
          <div>
            <span className="eyebrow">Footage</span>
            <h1>Jobs</h1>
          </div>
        </div>
        {DEMO
          ? <p className="notice">Read-only demo. These videos were processed earlier; open one to see its results.</p>
          : <NewJob onCreated={(j) => { window.location.hash = `#/jobs/${j.id}` }} />}
        {err && <p className="error">Can’t reach the server: {err}</p>}
        {!jobs && !err && <p className="muted">Loading…</p>}
        {jobs && jobs.length === 0 && <p className="muted">No jobs yet. Upload a video above to start.</p>}
        {jobs && jobs.length > 0 && (
          <div className="section-grid">
            {present.map((sec) => (
              <JobSection key={sec.key} title={sec.title} sub={sec.sub}
                          jobs={jobs.filter((j) => sectionOf(j) === sec.key)} />
            ))}
          </div>
        )}
      </div>
      <aside className="rail">
        <h2 className="rail-h">Activity</h2>
        <ActivityLog jobs={jobs ?? []} />
      </aside>
    </div>
  )
}

// One section per thing a scan looks for. A scan set up for several goes under the first.
const SECTIONS: { key: string; title: string; sub: string }[] = [
  { key: 'RED_LIGHT', title: 'Red-light running', sub: 'Crossing the stop line while the signal is red' },
  { key: 'WRONG_WAY', title: 'Wrong-way driving', sub: 'Driving against the direction of a one-way lane' },
  { key: 'ILLEGAL_TURN', title: 'Illegal turns', sub: 'A movement not permitted from the entry lane' },
  { key: 'SPEEDING_SCREENING', title: 'Speeding (screening)', sub: 'Speed estimate above the posted limit' },
  { key: 'ILLEGAL_STOP', title: 'Illegal stopping', sub: 'Standing too long in a restricted zone' },
  { key: 'plates', title: 'Plate reading', sub: 'Licence plates read from the video' },
  { key: 'other', title: 'Other scans', sub: 'Camera calibration has no violation rules drawn' },
]
const sectionOf = (j: Job) => j.checks?.[0] ?? 'other'

function JobSection({ title, sub, jobs }: { title: string; sub: string; jobs: Job[] }) {
  const flagged = jobs.reduce((n, j) => n + (j.flagged ?? 0), 0)
  const isScan = jobs.some((j) => j.mode === 'violations')
  const count = `${jobs.length} ${jobs.length === 1 ? 'video' : 'videos'}${isScan ? ` · ${flagged} flagged` : ''}`
  return (
    <Panel title={title} sub={sub} right={<span className="dim small">{count}</span>}>
      <table className="table">
        <thead>
          <tr><th>Video</th>{isScan && <th>Flagged</th>}<th>Status</th></tr>
        </thead>
        <tbody>
          {jobs.map((j) => (
            <tr key={j.id} className="row-link" onClick={() => { window.location.hash = `#/jobs/${j.id}` }}>
              <td>
                <a href={`#/jobs/${j.id}`} className="strong" onClick={(e) => e.stopPropagation()}>{j.filename}</a>
                <div className="mono dim small">{shortId(j.id)}{j.options.calibration ? ` · ${j.options.calibration}` : ''}</div>
              </td>
              {isScan && (
                <td>{j.flagged == null ? <span className="dim">–</span>
                  : <b className={j.flagged ? 'warn-t' : 'dim'}>{j.flagged}</b>}</td>
              )}
              <td>
                {j.status === 'running' || j.status === 'queued'
                  ? <ProgressBar value={j.progress} status={j.status} />
                  : <StatusBadge status={j.status} />}
                <div className="dim small">{fmtAgo(j.created)}</div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Panel>
  )
}

/** "20261104-014147-c4db" -> "20261104-014147" */
export const shortId = (id: string) => id.split('-').slice(0, 2).join('-')

function ActivityLog({ jobs }: { jobs: Job[] }) {
  type E = { t: number; text: string; who: string; tone: string }
  const ev: E[] = []
  for (const j of jobs) {
    ev.push({ t: j.created, who: j.filename, text: 'Uploaded', tone: 'neutral' })
    if (j.started) ev.push({ t: j.started, who: j.filename, text: j.mode === 'plates' ? 'Reading plates' : 'Scanning for violations', tone: 'accent' })
    if (j.finished) {
      ev.push({
        t: j.finished, who: j.filename,
        tone: j.status === 'done' ? 'good' : j.status === 'failed' ? 'bad' : 'neutral',
        text: j.status === 'done' ? 'Finished' : j.status === 'failed' ? 'Failed' : 'Cancelled',
      })
    }
  }
  ev.sort((a, b) => b.t - a.t)
  if (!ev.length) return <p className="muted pad">Nothing yet.</p>
  return (
    <ol className="log">
      {ev.slice(0, 40).map((e, i) => (
        <li key={i}>
          <span className={`dot ${e.tone}`} />
          <div>
            <div>{e.text} <span className="dim">· {e.who}</span></div>
            <time className="mono dim small">{new Date(e.t * 1000).toLocaleString('en-GB', { timeZone: 'Africa/Addis_Ababa', hour12: false })}</time>
          </div>
        </li>
      ))}
    </ol>
  )
}

function NewJob({ onCreated }: { onCreated: (j: Job) => void }) {
  const [file, setFile] = useState<File | null>(null)
  const [mode, setMode] = useState<Mode>('plates')
  const [cals, setCals] = useState<string[]>([])
  const [cal, setCal] = useState('')
  const [stride, setStride] = useState(1)
  const [eth, setEth] = useState(false)
  const [upload, setUpload] = useState<number | null>(null)
  const [err, setErr] = useState('')
  const [drag, setDrag] = useState(false)
  const input = useRef<HTMLInputElement>(null)

  useEffect(() => { api.calibrations().then((c) => { setCals(c); setCal(c[0] ?? '') }).catch(() => {}) }, [])

  const submit = async () => {
    if (!file) return
    setErr('')
    const f = new FormData()
    f.append('file', file)
    f.append('mode', mode)
    f.append('stride', String(stride))
    f.append('ethiopian_format', String(eth))
    if (mode === 'violations') f.append('calibration', cal)
    try {
      setUpload(0)
      onCreated(await api.createJob(f, setUpload))
    } catch (e) {
      setErr((e as Error).message)
    } finally {
      setUpload(null)
    }
  }

  return (
    <Panel title="New job">
      <button
        type="button"
        className={`drop ${drag ? 'drag' : ''} ${file ? 'has' : ''}`}
        onClick={() => input.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setDrag(true) }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); setFile(e.dataTransfer.files[0] ?? null) }}
      >
        <input ref={input} type="file" accept=".mp4,.mkv,.avi,.mov" hidden
               onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
          <rect x="3" y="5" width="18" height="14" rx="2" /><path d="M10 9l5 3-5 3z" />
        </svg>
        {file
          ? <span><b>{file.name}</b> <span className="dim">· {(file.size / 1e6).toFixed(1)} MB · click to replace</span></span>
          : <span><b>Drop a video here</b> <span className="dim">or click to choose · MP4, MKV, AVI, MOV</span></span>}
      </button>

      <div className="form-row">
        <div className="field">
          <span>Task</span>
          <div className="seg">
            <button className={mode === 'plates' ? 'on' : ''} onClick={() => setMode('plates')}>Plate reading</button>
            <button className={mode === 'violations' ? 'on' : ''} onClick={() => setMode('violations')}>Violation scan</button>
          </div>
        </div>
        {mode === 'violations' && (
          <label className="field">
            <span>Camera calibration</span>
            {cals.length
              ? <select value={cal} onChange={(e) => setCal(e.target.value)}>{cals.map((c) => <option key={c}>{c}</option>)}</select>
              : <span className="warn-t">None yet. Run tools/calibrate.py</span>}
          </label>
        )}
        <label className="field">
          <span>Frames</span>
          <select value={stride} onChange={(e) => setStride(Number(e.target.value))}>
            <option value={1}>Every frame</option>
            <option value={2}>Every 2nd (faster)</option>
            <option value={3}>Every 3rd (fastest)</option>
          </select>
        </label>
        {mode === 'plates' && (
          <label className="check">
            <input type="checkbox" checked={eth} onChange={(e) => setEth(e.target.checked)} />
            <span>Only accept Ethiopian layout (ABC1234)</span>
          </label>
        )}
        <div className="actions">
          {upload !== null && <span className="dim">Uploading {(upload * 100).toFixed(0)}%</span>}
          <button className="primary" disabled={!file || upload !== null || (mode === 'violations' && !cal)} onClick={submit}>
            Start
          </button>
        </div>
      </div>
      {err && <p className="error">{err}</p>}
    </Panel>
  )
}
