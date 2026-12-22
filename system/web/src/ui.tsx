import type { JobStatus } from './api'

const LABEL: Record<string, string> = {
  queued: 'Queued', running: 'Processing', done: 'Complete', failed: 'Failed', cancelled: 'Cancelled',
  read: 'Read', low_confidence: 'Low confidence', unreadable: 'Unreadable',
  PENDING_REVIEW: 'Pending review', CONFIRMED: 'Confirmed', REJECTED: 'Rejected',
  UNDETERMINED: 'Undetermined', EXPORTED: 'Exported',
}
const TONE: Record<string, string> = {
  queued: 'neutral', running: 'accent', done: 'good', failed: 'bad', cancelled: 'neutral',
  read: 'good', low_confidence: 'warn', unreadable: 'bad',
  PENDING_REVIEW: 'accent', CONFIRMED: 'good', REJECTED: 'bad', UNDETERMINED: 'warn', EXPORTED: 'neutral',
}

export function StatusBadge({ status, extra }: { status: string; extra?: string }) {
  const tone = TONE[status] ?? 'neutral'
  return (
    <span className={`badge ${tone}`}>
      <i />{LABEL[status] ?? status}{extra && <> · {extra}</>}
    </span>
  )
}

export function ProgressBar({ value, status }: { value: number; status: JobStatus }) {
  const pct = Math.round((status === 'done' ? 1 : value) * 100)
  return (
    <div className={`bar ${status}`} title={`${pct}%`}>
      <span className="bar-track"><span style={{ width: `${pct}%` }} /></span>
      <b>{pct}%</b>
    </div>
  )
}

export const VIOLATION_LABEL: Record<string, string> = {
  RED_LIGHT: 'Red-light running',
  ILLEGAL_TURN: 'Illegal / wrong-way turn',
  SPEEDING_SCREENING: 'Speeding (screening)',
  ILLEGAL_STOP: 'Illegal stopping',
}

/** One headline number with its label. */
export function Kpi({ label, value, tone, small }: { label: string; value: string | number; tone?: string; small?: boolean }) {
  return (
    <div className="kpi">
      <div className="kpi-l">{label}</div>
      <div className={`kpi-v ${tone ?? ''} ${small ? 'small' : ''}`}>{value}</div>
    </div>
  )
}
