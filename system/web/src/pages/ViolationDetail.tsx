import { Fragment, useEffect, useState } from 'react'
import { api, DEMO, fmtTime, type Violation } from '../api'
import { Meter, Panel, Player } from '../hud'
import { StatusBadge, VIOLATION_LABEL } from '../ui'

const REASONS: [string, string][] = [
  ['not_a_violation', 'Not a violation'],
  ['wrong_vehicle', 'Wrong vehicle'],
  ['signal_unclear', 'Signal unclear'],
  ['occlusion', 'Vehicle hidden'],
  ['calibration_error', 'Calibration error'],
  ['duplicate', 'Duplicate'],
  ['other', 'Other'],
]

export default function ViolationDetail({ id }: { id: string }) {
  const [v, setV] = useState<Violation | null>(null)
  const [err, setErr] = useState('')
  const [reviewer, setReviewer] = useState(() => lsGet('tvd.reviewer'))
  const [reason, setReason] = useState('')
  const [plateFix, setPlateFix] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => { api.violation(id).then(setV).catch((e) => setErr(e.message)) }, [id])

  const decide = async (decision: string) => {
    if (!reviewer.trim()) { setErr('Enter your name first.'); return }
    if (decision === 'REJECTED' && !reason) { setErr('Pick a reason for rejecting.'); return }
    setErr(''); setBusy(true)
    try {
      lsSet('tvd.reviewer', reviewer)
      setV(await api.review(id, {
        decision, reviewer, reason: decision === 'REJECTED' ? reason : undefined,
        plate_fix: plateFix.trim() || undefined,
      }))
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }

  if (!v) return <div className="page">{err ? <p className="error">{err}</p> : <p className="muted">Loading…</p>}</div>
  const stills = v.assets.filter((a) => a.file.endsWith('.jpg') && a.file !== 'plate.jpg')
  const plateImg = v.assets.find((a) => a.file === 'plate.jpg')
  const clip = v.assets.find((a) => a.file.endsWith('.mp4'))
  const locked = v.state === 'EXPORTED'
  const plate = v.plate?.text_corrected ?? v.plate?.text ?? ''

  return (
    <div className="workspace">
      <section className="ws-main">
        <div className="page-head">
          <div>
            <a className="back" href="#/review">← Review queue</a>
            <span className="eyebrow mono">{v.id} · {v.camera_id} · Track #{v.track_id}</span>
            <h1>{VIOLATION_LABEL[v.type] ?? v.type}</h1>
          </div>
          <div className="head-actions"><StatusBadge status={v.state} /></div>
        </div>
        {clip && <Player src={api.asset(v.id, clip.file)} chips={[v.camera_id, v.vehicle_class.replace('_', ' ')]} />}
        <div className="stills">
          {stills.map((s, i) => (
            <a key={s.file} className="still" href={api.asset(v.id, s.file)} target="_blank" rel="noreferrer">
              <img src={api.asset(v.id, s.file)} alt={`Frame ${String.fromCharCode(65 + i)}`} />
              <span className="chip">Frame {String.fromCharCode(65 + i)}</span>
            </a>
          ))}
        </div>
        <Panel title="Measurements">
          <dl className="kv wide">
            <dt>Time window</dt><dd>{fmtTime(v.start_t)} – {fmtTime(v.end_t)}</dd>
            {Object.entries(v.measurement).map(([k, val]) => (
              <Fragment key={k}><dt>{k.replace(/_/g, ' ')}</dt><dd>{String(val)}</dd></Fragment>
            ))}
            <dt>Confidence</dt><dd><Meter value={v.confidence} /></dd>
          </dl>
          <details>
            <summary className="dim">File checksums (SHA-256)</summary>
            <ul className="hashes mono">{v.assets.map((a) => <li key={a.file}>{a.file.padEnd(12)} {a.sha256.slice(0, 24)}…</li>)}</ul>
          </details>
        </Panel>
      </section>

      <aside className="ws-rail">
        <div className="rail-section">
          <span className="kpi-l">Plate</span>
          <div className="plate-big mono">{plate || '———'}</div>
          {plateImg && <img className="plate-crop" src={api.asset(v.id, plateImg.file)} alt="Plate as seen by the camera" />}
          {plate
            ? v.plate?.partial && <p className="warn-t small">Unsure read. Check against the image.</p>
            : <p className="muted small">{plateImg ? 'Plate seen but too small to read.' : 'No plate visible to this camera.'}</p>}
        </div>
        <div className="rail-section">
          <h2 className="rail-h">Decision</h2>
          {DEMO ? <p className="muted">In the full system a reviewer confirms or rejects this here. The demo is read-only.</p>
            : locked ? <p className="muted">Exported. This record is locked.</p> : (
            <>
              <label className="field"><span>Your name</span>
                <input value={reviewer} onChange={(e) => setReviewer(e.target.value)} placeholder="Name or badge number" />
              </label>
              <label className="field"><span>Correct the plate (optional)</span>
                <input className="mono" value={plateFix} onChange={(e) => setPlateFix(e.target.value.toUpperCase())} placeholder="ABC1234" />
              </label>
              <label className="field"><span>Reason, if rejecting</span>
                <select value={reason} onChange={(e) => setReason(e.target.value)}>
                  <option value="">Choose…</option>
                  {REASONS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                </select>
              </label>
              {err && <p className="error">{err}</p>}
              <div className="decide">
                <button disabled={busy} className="btn primary" onClick={() => decide('CONFIRMED')}>Confirm</button>
                <button disabled={busy} className="btn danger" onClick={() => decide('REJECTED')}>Reject</button>
                <button disabled={busy} className="btn" onClick={() => decide('UNDETERMINED')}>Can’t tell</button>
              </div>
            </>
          )}
        </div>
        {!!v.history?.length && (
          <div className="rail-section">
            <h2 className="rail-h">History</h2>
            <ol className="log">
              {v.history.map((h, i) => (
                <li key={i}>
                  <span className="dot neutral" />
                  <div>
                    <div>{h.reviewer}: {h.from} → {h.to}{h.reason && <span className="dim"> ({h.reason})</span>}</div>
                    <time className="mono dim small">{new Date(h.t * 1000).toLocaleString('en-GB', { timeZone: 'Africa/Addis_Ababa', hour12: false })}</time>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        )}
      </aside>
    </div>
  )
}

function lsGet(k: string) { try { return localStorage.getItem(k) ?? '' } catch { return '' } }
function lsSet(k: string, v: string) { try { localStorage.setItem(k, v) } catch { /* private mode */ } }
