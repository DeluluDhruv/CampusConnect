import { Navigate, useLocation } from 'react-router-dom'
import { useAuth } from '../context/AuthContext.jsx'
import { ErrorState, LoadingState } from './States.jsx'

export function RequireAuth({ children }) {
  const { status, error, retrySession } = useAuth()
  const location = useLocation()
  if (status === 'loading') return <div className="container" style={{ paddingTop: 'var(--space-7)' }}><LoadingState label="Checking your session…" /></div>
  if (status === 'unavailable') {
    return <div className="container" style={{ paddingTop: 'var(--space-7)' }}><ErrorState title="Couldn’t check your login" message={error} onRetry={retrySession} /></div>
  }
  if (status === 'anonymous') return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />
  return children
}

export function GuestOnly({ children }) {
  const { status } = useAuth()
  if (status === 'loading') return <div className="container" style={{ paddingTop: 'var(--space-7)' }}><LoadingState label="Checking your session…" /></div>
  if (status === 'authenticated') return <Navigate to="/dashboard" replace />
  return children
}
