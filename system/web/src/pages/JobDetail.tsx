import { useEffect, useState } from 'react'
import { api, type Job, type PlateResult, type ViolationResult } from '../api'
import { Panel } from '../hud'
import { ProgressBar, StatusBadge } from '../ui'
import { shortId } from './Jobs'
import PlateResults from './job/PlateResults'
import ViolationResults, { ViolationSummary } from './job/ViolationResults'

/** One uploaded video: progress while it is processed, then the result page for its kind of scan
 *  (job/PlateResults or job/ViolationResults). */
export default function JobDetail({ id }: { id: string }) {
  const [job, setJob] = useState<Job | null>(null)
  const [err, setErr] = useState('')

  useEffect(() => {
    let stop = false
    let timer: ReturnType<typeof setTimeout>
    const load = async () => {
      try {
        const j = await api.job(id)
        if (stop) return
        setJob(j)
        if (j.status === 'queued' || j.status === 'running') timer = setTimeout(load, 1000)
      } catch (e) { setErr((e as Error).message) }
    }
    load()
    return () => { stop = true; clearTimeout(timer) }
  }, [id])

  if (err) return <div className="page"><p className="error">{err}</p></div>
  if (!job) return <div className="page"><p className="muted">Loading…</p></div>

  const active = job.status === 'queued' || job.status === 'running'
  const took = job.started && job.finished ? `${Math.round(job.finished - job.started)} s` : undefined
  const res = job.mode === 'plates' ? (job.result as PlateResult | undefined) : undefined
  const vres = job.mode === 'violations' ? (job.result as ViolationResult | undefined) : undefined
  const resultVideo = res?.annotated_video || vres?.annotated_video

  const head = (
    <div className="page-head">
      <div>
        <a className="back" href="#/jobs">← All jobs</a>
        <span className="eyebrow">Job {shortId(job.id)} · {job.mode === 'plates' ? 'Plate reading' : 'Violation scan'}</span>
        <h1>{job.filename}</h1>
      </div>
      <div className="head-actions">
        <StatusBadge status={job.status} extra={job.status === 'done' ? took : undefined} />
        {job.status === 'done' && resultVideo && (
          <a className="btn" href={api.jobFile(job.id, resultVideo)} download>Download video</a>
        )}
      </div>
    </div>
  )

  if (job.status === 'done' && job.mode === 'plates' && res) return <PlateResults job={job} res={res} head={head} />
  if (job.status === 'done' && vres?.annotated_video && vres.violations) return <ViolationResults job={job} res={vres} head={head} />

  return (
    <div className="page">
      {head}
      <Panel title="Details">
        <dl className="facts">
          <div><dt>Uploaded</dt><dd>{new Date(job.created * 1000).toLocaleString('en-GB', { timeZone: 'Africa/Addis_Ababa', hour12: false })}</dd></div>
          {job.mode === 'violations' && <div><dt>Calibration</dt><dd>{job.options.calibration}</dd></div>}
          <div><dt>Frames</dt><dd>{job.options.stride === 1 ? 'Every frame' : `Every ${job.options.stride}${job.options.stride === 2 ? 'nd' : 'rd'}`}</dd></div>
          {took && <div><dt>Took</dt><dd>{took}</dd></div>}
        </dl>
        {active && (
          <div className="running">
            <span className="dim">{job.status === 'queued' ? 'Waiting for the worker…' : 'Analysing frames…'}</span>
            <ProgressBar value={job.progress} status={job.status} />
            <button className="btn" onClick={() => api.cancel(job.id)}>Cancel</button>
          </div>
        )}
        {job.status === 'failed' && <p className="error">Failed: {job.error}</p>}
      </Panel>
      {job.status === 'done' && job.mode === 'violations' && <ViolationSummary res={job.result as ViolationResult} />}
    </div>
  )
}
