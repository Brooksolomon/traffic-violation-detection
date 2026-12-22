import { useEffect, useState } from 'react'
import { api, fmtTime, type Violation } from '../api'
import { Meter } from '../hud'
import { StatusBadge, VIOLATION_LABEL } from '../ui'

export default function Review() {
  const [items, setItems] = useState<Violation[] | null>(null)
  const [state, setState] = useState('PENDING_REVIEW')
  const [type, setType] = useState('')
  const [err, setErr] = useState('')

  useEffect(() => {
    setItems(null)
    const q: Record<string, string> = {}
    if (state) q.state = state
    if (type) q.type = type
    api.violations(q).then(setItems).catch((e) => setErr(e.message))
  }, [state, type])

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <span className="eyebrow">Review queue{items ? ` · ${items.length} shown · highest confidence first` : ''}</span>
          <h1>Possible violations</h1>
        </div>
        <div className="head-actions">
          <select aria-label="Filter by state" value={state} onChange={(e) => setState(e.target.value)}>
            <option value="PENDING_REVIEW">Pending review</option>
            <option value="CONFIRMED">Confirmed</option>
            <option value="REJECTED">Rejected</option>
            <option value="UNDETERMINED">Undetermined</option>
            <option value="EXPORTED">Exported</option>
            <option value="">All states</option>
          </select>
          <select aria-label="Filter by type" value={type} onChange={(e) => setType(e.target.value)}>
            <option value="">All types</option>
            {Object.entries(VIOLATION_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </div>
      </div>

      <p className="notice">Nothing is confirmed automatically. A person has to check every item.</p>
      {err && <p className="error">{err}</p>}
      {!items && !err && <p className="muted">Loading…</p>}
      {items?.length === 0 && <p className="muted">Queue is empty. Run a violation scan to fill it.</p>}

      <div className="vgrid">
        {items?.map((v) => {
          const still = v.assets.find((a) => a.file === 'still_2.jpg') ?? v.assets.find((a) => a.file.endsWith('.jpg'))
          return (
            <a key={v.id} className="vcard" href={`#/review/${v.id}`}>
              <div className="vthumb">
                {still ? <img src={api.asset(v.id, still.file)} alt="" /> : <span className="dim small">No image</span>}
                <span className="chip">{v.camera_id} · {fmtTime(v.start_t)}</span>
              </div>
              <div className="vcard-body">
                <div className="head-row">
                  <b>{VIOLATION_LABEL[v.type] ?? v.type}</b>
                  <StatusBadge status={v.state} />
                </div>
                <div className="dim small">Track #{v.track_id} · {v.vehicle_class.replace('_', ' ')}</div>
                <div className="row-between">
                  <span className="mono plate-mini">{v.plate?.text_corrected ?? v.plate?.text ?? '———'}</span>
                  <Meter value={v.confidence} />
                </div>
              </div>
            </a>
          )
        })}
      </div>
    </div>
  )
}
