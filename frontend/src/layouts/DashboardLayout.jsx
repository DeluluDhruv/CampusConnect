import { useEffect, useState } from 'react'
import Icon from '../components/Icon.jsx'

const SECTIONS = [
  { id: 'overview', label: 'Overview', icon: 'grid' },
  { id: 'my-reports', label: 'My reports', icon: 'list' },
  { id: 'incoming-claims', label: 'Incoming claims', icon: 'inbox' },
  { id: 'my-claims', label: 'My claims', icon: 'check' },
  { id: 'matches', label: 'Possible matches', icon: 'spark' },
  { id: 'activity', label: 'Recent activity', icon: 'clock' },
]

// Dashboard frame: a section menu on the side (jump links within this page) and the content next to it.
export default function DashboardLayout({ children }) {
  const [active, setActive] = useState(() => window.location.hash.slice(1) || 'overview')
  useEffect(() => {
    const onHash = () => setActive(window.location.hash.slice(1) || 'overview')
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  return (
    <div className="container dash">
      <aside className="dash__side">
        <nav aria-label="Dashboard sections">
          <ul className="dash__nav">
            {SECTIONS.map((s) => (
              <li key={s.id}>
                <a href={`#${s.id}`} data-active={active === s.id} aria-current={active === s.id ? 'true' : undefined}>
                  <Icon name={s.icon} size={18} /> {s.label}
                </a>
              </li>
            ))}
          </ul>
        </nav>
      </aside>
      <div className="dash__main">{children}</div>
    </div>
  )
}
