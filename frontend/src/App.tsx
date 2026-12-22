import { useEffect, useState } from 'react'
import { fetchHealth } from './api/health'
import './app.css'

type ConnectionState = 'checking' | 'connected' | 'unavailable'

export default function App() {
  const [connection, setConnection] = useState<ConnectionState>('checking')

  useEffect(() => {
    let isMounted = true

    fetchHealth()
      .then((health) => {
        if (isMounted) {
          setConnection(health.status === 'ok' ? 'connected' : 'unavailable')
        }
      })
      .catch(() => {
        if (isMounted) setConnection('unavailable')
      })

    return () => {
      isMounted = false
    }
  }, [])

  const statusText = {
    checking: 'Checking the API connection…',
    connected: 'Web application and API are running',
    unavailable: 'Web application is running; API is unavailable',
  }[connection]

  return (
    <main className="page-shell">
      <section className="status-card" aria-labelledby="welcome-heading">
        <div className="brand-mark" aria-hidden="true">M</div>
        <p className="eyebrow">MindMap AI · Phase 0</p>
        <h1 id="welcome-heading">A foundation for learning, built thoughtfully.</h1>
        <p className="intro">
          The application is up. This starting point connects a responsive web client to a
          versioned API, ready for future learning features.
        </p>
        <div className={`connection connection--${connection}`} role="status" aria-live="polite">
          <span className="connection-dot" aria-hidden="true" />
          {statusText}
        </div>
        <footer>Adaptive learning platform · API-first foundation</footer>
      </section>
    </main>
  )
}
