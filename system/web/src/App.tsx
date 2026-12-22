import { useEffect, useState } from 'react'
import { api, DEMO } from './api'
import { Clock } from './hud'
import Jobs from './pages/Jobs'
import JobDetail from './pages/JobDetail'
import Review from './pages/Review'
import ViolationDetail from './pages/ViolationDetail'

// Tiny hash router: #/jobs, #/jobs/<id>, #/review, #/review/<id>
function useRoute(): string[] {
  const parse = () => (window.location.hash.replace(/^#\/?/, '') || 'jobs').split('/')
  const [route, setRoute] = useState(parse)
  useEffect(() => {
    const on = () => setRoute(parse())
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  return route
}

function useSystem() {
  const [s, setS] = useState({ online: false, active: 0, queued: 0 })
  useEffect(() => {
    let stop = false
    const poll = () => api.jobs()
      .then((j) => !stop && setS({
        online: true,
        active: j.filter((x) => x.status === 'running').length,
        queued: j.filter((x) => x.status === 'queued').length,
      }))
      .catch(() => !stop && setS((p) => ({ ...p, online: false })))
    poll()
    const t = setInterval(poll, 3000)
    return () => { stop = true; clearInterval(t) }
  }, [])
  return s
}

export default function App() {
  const [section, id] = useRoute()
  const sys = useSystem()
  const status = DEMO ? 'Demo · saved results'
    : !sys.online ? 'Server offline'
    : sys.active ? `Processing ${sys.active}${sys.queued ? ` · ${sys.queued} queued` : ''}`
    : 'Pipeline online'
  return (
    <div className="shell">
      <header className="top">
        <a className="brand" href="#/jobs">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
            <path d="M3 7l9-4 9 4v6c0 5-4 8-9 9-5-1-9-4-9-9z" />
          </svg>
          TVD Control
        </a>
        <nav>
          <a className={section === 'jobs' ? 'on' : ''} href="#/jobs">Footage</a>
          <a className={section === 'review' ? 'on' : ''} href="#/review">Review queue</a>
        </nav>
        <div className="sys">
          <span className={`dot ${!sys.online ? 'bad' : sys.active ? 'accent' : 'good'}`} />{status}
          <Clock />
        </div>
      </header>
      <main>
        {section === 'jobs' && !id && <Jobs />}
        {section === 'jobs' && id && <JobDetail id={id} />}
        {section === 'review' && !id && <Review />}
        {section === 'review' && id && <ViolationDetail id={id} />}
      </main>
    </div>
  )
}
