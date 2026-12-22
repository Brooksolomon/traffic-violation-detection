import { useEffect, useRef, useState } from 'react'
import { api, fmtTime, type Job, type JobViolation, type ViolationResult } from '../../api'
import { Meter, Panel, Player } from '../../hud'
import { Kpi, StatusBadge, VIOLATION_LABEL } from '../../ui'

/** Result page of a violation scan: the processed video with flagged vehicles marked,
 *  a timeline with one mark per violation, and a card per flagged vehicle. */
export default function ViolationResults({ job, res, head }: { job: Job; res: ViolationResult; head: React.ReactNode }) {
  const video = useRef<HTMLVideoElement>(null)
  const list = res.violations ?? []
  const [sel, setSel] = useState<string | null>(null)
  const [t, setT] = useState(0)
  const [dur, setDur] = useState(res.duration_s || 1)
  const [states, setStates] = useState<Record<string, string>>({})

  // review state of each flagged vehicle, so a decision made in the review screen shows up here
  useEffect(() => {
    api.violations().then((all) => setStates(Object.fromEntries(all.map((v) => [v.id, v.state])))).catch(() => {})
  }, [job.id])

  const seek = (v: JobViolation) => {
    setSel(v.id)
    if (!video.current) return
    video.current.currentTime = Math.max(0, v.end_t - 2)  // start a little before the crossing
    video.current.play().catch(() => {})
  }
  const stateOf = (v: JobViolation) => states[v.id] ?? 'PENDING_REVIEW'
  const confirmed = list.filter((v) => stateOf(v) === 'CONFIRMED').length
  const pending = list.filter((v) => stateOf(v) === 'PENDING_REVIEW').length
  const chips = [job.filename, job.options.calibration ?? '', res.fps ? `${res.fps.toFixed(0)} fps` : ''].filter(Boolean)

  return (
    <div className="workspace">
      <section className="ws-main">
        {head}
        <Player videoRef={video} src={api.jobFile(job.id, res.annotated_video as string)} overlay={false}
                onTime={setT} onDuration={(d) => d && setDur(d)} />
        <div className="timeline-wrap">
          <div className="timeline-head">
            <span className="mono dim">{fmtTime(t)} / {fmtTime(dur)} · {chips.slice(1).join(' · ')}</span>
            <span className="legend"><i className="bad" />Violation</span>
          </div>
          <div className="timeline" role="group" aria-label="When each violation happens">
            {list.map((v, i) => (
              <button key={v.id} className={`span unreadable mark ${sel === v.id ? 'sel' : ''}`}
                      style={{ left: `${Math.min(99, (v.end_t / dur) * 100)}%` }}
                      title={`#${i + 1} ${VIOLATION_LABEL[v.type] ?? v.type} · ${fmtTime(v.end_t)}`}
                      onClick={() => seek(v)} />
            ))}
            <span className="playhead" style={{ left: `${Math.min(100, (t / dur) * 100)}%` }} />
          </div>
          <p className="muted small">
            Grey boxes: tracked vehicles. Amber line: stop line. Red box: vehicle flagged for a violation.
          </p>
        </div>
      </section>

      <aside className="ws-rail">
        <div className="kpis">
          <Kpi label="Vehicles tracked" value={res.tracks} />
          <Kpi label="Flagged" value={list.length} tone={list.length ? 'warn' : undefined} />
          <Kpi label="Awaiting review" value={pending} />
          <Kpi label="Confirmed" value={confirmed} tone={confirmed ? 'good' : undefined} />
        </div>
        <div className="rail-bar"><h2 className="rail-h">Flagged vehicles</h2></div>
        <div className="plates">
          {list.length === 0 && <p className="muted pad">No violations found in this video.</p>}
          {list.map((v, i) => (
            <article key={v.id} className={`plate unreadable ${sel === v.id ? 'sel' : ''}`}>
              <div className="plate-top">
                <div className="plate-img">
                  <img src={api.asset(v.id, 'still_2.jpg')} alt={`Violation ${i + 1}`} />
                </div>
                <div className="plate-id">
                  <span className="strong">#{i + 1} {VIOLATION_LABEL[v.type] ?? v.type}</span>
                  <StatusBadge status={stateOf(v)} />
                </div>
              </div>
              <Meter value={v.confidence} />
              <dl className="kv">
                <dt>Vehicle</dt><dd>{v.vehicle_class.replace('_', ' ')}</dd>
                <dt>At</dt><dd>{fmtTime(v.end_t)}</dd>
                <dt>Plate</dt>
                <dd>{v.plate?.text
                  ? <><span className="mono strong">{v.plate.text}</span>{v.plate.partial && <span className="dim"> (unsure)</span>}</>
                  : <span className="dim">{v.plate ? 'seen, too small to read' : 'not visible'}</span>}</dd>
                {typeof v.measurement.signal_red_elapsed_s === 'number' && (
                  <><dt>Into red</dt><dd>{v.measurement.signal_red_elapsed_s.toFixed(1)} s</dd></>
                )}
                {typeof v.measurement.stop_line === 'string' && <><dt>Stop line</dt><dd>{v.measurement.stop_line}</dd></>}
                {typeof v.measurement.total_dwell_s === 'number' && (
                  <><dt>Stopped for</dt><dd>{v.measurement.total_dwell_s.toFixed(1)} s (limit {String(v.measurement.threshold_s)} s)</dd></>
                )}
              </dl>
              <div className="decide">
                <button className="btn" onClick={() => seek(v)}>Show in video</button>
                <a className="btn primary" href={`#/review/${v.id}`}>Review</a>
              </div>
            </article>
          ))}
        </div>
      </aside>
    </div>
  )
}

export function ViolationSummary({ res }: { res: ViolationResult }) {
  return (
    <>
      <div className="kpis row">
        <Kpi label="Vehicles tracked" value={res.tracks} />
        <Kpi label="Possible violations" value={res.candidates} tone={res.candidates ? 'warn' : undefined} />
        <Kpi label="Calibration" value={res.calibration_status} small />
      </div>
      <Panel title="By type">
        {res.candidates === 0
          ? <p className="muted">No violations found in this video.</p>
          : (
            <ul className="types">
              {Object.entries(res.by_type).map(([t, n]) => <li key={t}><b>{n}</b> {VIOLATION_LABEL[t] ?? t}</li>)}
            </ul>
          )}
        {res.candidates > 0 && <a className="btn primary" href="#/review">Open review queue</a>}
      </Panel>
    </>
  )
}
