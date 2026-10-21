import { useEffect, useState } from 'react'
import { NavLink, useLocation, useNavigate } from 'react-router-dom'
import Brand from './Brand.jsx'
import Button from './Button.jsx'
import Icon from './Icon.jsx'
import { useAuth } from '../context/AuthContext.jsx'

const LINKS = [
  { to: '/', label: 'Home', end: true },
  { to: '/browse', label: 'Browse reports' },
  { to: '/report', label: 'Report an item' },
]

export default function Navbar() {
  const [open, setOpen] = useState(false)
  const location = useLocation()
  const navigate = useNavigate()
  const { status, user, logout, logoutError } = useAuth()

  // Close the mobile menu when the page changes or Escape is pressed.
  useEffect(() => { setOpen(false) }, [location.pathname])
  useEffect(() => {
    if (!open) return
    const onKey = (e) => e.key === 'Escape' && setOpen(false)
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open])

  const onLogout = async () => {
    navigate('/', { replace: true }) // leave the (protected) page first so we land on Home, not the login page
    await logout()
  }

  return (
    <header className="navbar">
      <div className="container navbar__inner">
        <Brand />
        <button
          type="button" className="navbar__toggle" aria-expanded={open} aria-controls="site-menu"
          onClick={() => setOpen((o) => !o)}
        >
          <Icon name={open ? 'close' : 'menu'} size={22} />
          <span className="visually-hidden">{open ? 'Close menu' : 'Open menu'}</span>
        </button>
        <nav id="site-menu" className="navbar__panel" data-open={open} aria-label="Main">
          <ul className="navbar__links">
            {LINKS.map((l) => (
              <li key={l.to}>
                <NavLink to={l.to} end={l.end} className="navbar__link">{l.label}</NavLink>
              </li>
            ))}
            {status === 'authenticated' && (
              <li><NavLink to="/dashboard" className="navbar__link">Dashboard</NavLink></li>
            )}
          </ul>
          <div className="navbar__actions">
            {status === 'authenticated' && (
              <>
                <span className="navbar__user">Hi, {user.display_name.split(' ')[0]}</span>
                <Button onClick={onLogout}>Log out</Button>
              </>
            )}
            {status === 'anonymous' && (
              <>
                <Button to="/login">Log in</Button>
                <Button to="/register" variant="primary">Register</Button>
              </>
            )}
          </div>
          {logoutError && <p className="field__error" role="alert">{logoutError}</p>}
        </nav>
      </div>
    </header>
  )
}
