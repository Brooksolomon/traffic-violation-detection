// Shared building blocks for the "Control Room" look: panels, clock, video player, meter.
import { useEffect, useRef, useState, type ReactNode } from 'react'

export function Panel({ title, sub, right, children, className = '' }: {
  title?: string; sub?: string; right?: ReactNode; children: ReactNode; className?: string
}) {
  return (
    <section className={`panel ${className}`}>
      {(title || right) && (
        <header className="panel-h">
          <div>
            {title && <h2>{title}</h2>}
            {sub && <span className="panel-sub">{sub}</span>}
          </div>
          {right && <div className="panel-r">{right}</div>}
        </header>
      )}
      <div className="panel-b">{children}</div>
    </section>
  )
}

/** Local time in Addis Ababa. */
export function Clock() {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => { const t = setInterval(() => setNow(new Date()), 1000); return () => clearInterval(t) }, [])
  let s: string
  try {
    s = now.toLocaleTimeString('en-GB', { timeZone: 'Africa/Addis_Ababa', hour12: false })
  } catch {
    s = now.toISOString().slice(11, 19)
  }
  return <span className="mono">{s} EAT</span>
}

/** Video with small info chips over the top corners. Reports playback time to the parent. */
export function Player({ src, chips = [], videoRef, onTime, onDuration, overlay = true }: {
  src: string
  chips?: string[]
  overlay?: boolean  // false when the video carries its own burned-in labels
  videoRef?: React.RefObject<HTMLVideoElement>
  onTime?: (t: number) => void
  onDuration?: (d: number) => void
}) {
  const own = useRef<HTMLVideoElement>(null)
  const ref = videoRef ?? own
  const [t, setT] = useState(0)
  return (
    <div className="player">
      <video
        ref={ref} src={src} controls playsInline
        onTimeUpdate={(e) => { setT(e.currentTarget.currentTime); onTime?.(e.currentTarget.currentTime) }}
        onLoadedMetadata={(e) => onDuration?.(e.currentTarget.duration)}
      />
      {overlay && (
        <div className="player-ov" aria-hidden>
          <div className="chips">{chips.map((c) => <span key={c} className="chip">{c}</span>)}</div>
          <span className="chip">{tc(t)}</span>
        </div>
      )}
    </div>
  )
}

export function tc(s: number) {
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = Math.floor(s % 60)
  const f = Math.floor((s % 1) * 100)
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(sec).padStart(2, '0')}.${String(f).padStart(2, '0')}`
}

/** Thin confidence bar with a percentage. */
export function Meter({ value, tone }: { value: number; tone?: 'good' | 'warn' | 'bad' }) {
  const v = Math.max(0, Math.min(1, value))
  const t = tone ?? (v >= 0.85 ? 'good' : v >= 0.5 ? 'warn' : 'bad')
  return (
    <span className={`meter ${t}`} title={`${Math.round(v * 100)}%`}>
      <span className="meter-track"><span style={{ width: `${v * 100}%` }} /></span>
      <b>{Math.round(v * 100)}%</b>
    </span>
  )
}
