import { useRef, useState } from 'react'
import { api, fmtTime, type Job, type Plate, type PlateResult } from '../../api'
import { Meter, Player } from '../../hud'
import { Kpi, StatusBadge } from '../../ui'

/** Result page of a plate-reading job: the processed video, a timeline with one bar per plate,
 *  and a card per plate with its crop, text and how consistently it was read. */
type Filter = 'all' | 'read' | 'issues'

export default function PlateResults({ job, res, head }: { job: Job; res: PlateResult; head: React.ReactNode }) {
  const video = useRef<HTMLVideoElement>(null)
  const [filter, setFilter] = useState<Filter>('all')
  const [sel, setSel] = useState<number | null>(null)
  const [t, setT] = useState(0)
  const [dur, setDur] = useState(res.frames / Math.max(1, res.fps))

  const read = res.plates.filter((p) => p.status === 'read').length
  const shown = res.plates.filter((p) =>
    filter === 'all' ? true : filter === 'read' ? p.status === 'read' : p.status !== 'read')
  const coverage = Math.round((res.frames_with_plate / Math.max(1, res.frames)) * 100)

  const seek = (p: Plate) => {
    setSel(p.id)
    if (!video.current) return
    video.current.currentTime = p.start_s
    video.current.play().catch(() => {})
  }

  return (
    <div className="workspace">
      <section className="ws-main">
        {head}
        {res.annotated_video
          ? <Player videoRef={video} src={api.jobFile(job.id, res.annotated_video)}
                    chips={[job.filename, `${res.fps.toFixed(0)} fps`]} onTime={setT} onDuration={(d) => d && setDur(d)} />
          : <div className="player empty">No annotated video for this job.</div>}

        <div className="timeline-wrap">
          <div className="timeline-head">
            <span className="mono dim">{fmtTime(t)} / {fmtTime(dur)}</span>
            <span className="legend"><i className="good" />Read <i className="warn" />Low confidence <i className="bad" />Unreadable</span>
          </div>
          <div className="timeline" role="group" aria-label="When each plate is on screen">
            {res.plates.map((p) => (
              <button key={p.id} className={`span ${p.status} ${sel === p.id ? 'sel' : ''}`}
                      style={{ left: `${(p.start_s / dur) * 100}%`, width: `${Math.max(0.6, ((p.end_s - p.start_s) / dur) * 100)}%` }}
                      title={`${p.text || 'Unreadable'} · ${fmtTime(p.start_s)}–${fmtTime(p.end_s)}`}
                      onClick={() => seek(p)} />
            ))}
            <span className="playhead" style={{ left: `${Math.min(100, (t / dur) * 100)}%` }} />
          </div>
        </div>
      </section>

      <aside className="ws-rail">
        <div className="kpis">
          <Kpi label="Plates found" value={res.plates.length} />
          <Kpi label="Read confidently" value={read} tone="good" />
          <Kpi label="Need checking" value={res.plates.length - read} tone={res.plates.length - read ? 'warn' : undefined} />
          <Kpi label="Frames with a plate" value={`${coverage}%`} />
        </div>
        <div className="rail-bar">
          <h2 className="rail-h">Plate reads</h2>
          <select aria-label="Filter plates" value={filter} onChange={(e) => setFilter(e.target.value as Filter)}>
            <option value="all">All ({res.plates.length})</option>
            <option value="read">Read ({read})</option>
            <option value="issues">Need checking ({res.plates.length - read})</option>
          </select>
        </div>
        <div className="plates">
          {shown.length === 0 && <p className="muted pad">No plates in this view.</p>}
          {shown.map((p) => <PlateCard key={p.id} job={job} p={p} sel={sel === p.id} onSeek={() => seek(p)} />)}
        </div>
      </aside>
    </div>
  )
}

function PlateCard({ job, p, sel, onSeek }: { job: Job; p: Plate; sel: boolean; onSeek: () => void }) {
  const conf = p.status === 'unreadable' ? 0 : (p.agreement + (p.mean_char_conf ?? p.agreement)) / 2
  return (
    <article className={`plate ${p.status} ${sel ? 'sel' : ''}`}>
      <div className="plate-top">
        <div className="plate-img">
          {p.crop ? <img src={api.jobFile(job.id, p.crop)} alt={`Plate ${p.text}`} /> : <span className="dim small">No crop</span>}
        </div>
        <div className="plate-id">
          <span className="plate-text mono">{p.text || '———'}</span>
          <StatusBadge status={p.status} />
        </div>
      </div>
      <Meter value={conf} />
      <dl className="kv">
        <dt>On screen</dt><dd>{fmtTime(p.start_s)} – {fmtTime(p.end_s)}</dd>
        <dt>Plate width</dt><dd className={p.median_width_px < 80 ? 'warn-t' : ''}>{Math.round(p.median_width_px)} px</dd>
        <dt>Frames read</dt><dd>{p.frames_read} / {p.frames_seen}</dd>
        <dt>Frames agreeing</dt><dd>{Math.round(p.agreement * 100)}%</dd>
      </dl>
      {p.median_width_px < 80 && <p className="hint">Plate is under 80 px wide, so the read may be unreliable.</p>}
      <button className="btn" onClick={onSeek}>Jump to frame</button>
    </article>
  )
}
