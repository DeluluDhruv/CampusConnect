import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import * as authService from '../services/authService.js'

// Holds "who is logged in" for the whole app. The truth lives on the server (the cookie);
// this only mirrors it, so the user is NEVER treated as logged in unless the server said so.
//   status: 'loading'       we are still asking the server
//           'authenticated' the server confirmed a user
//           'anonymous'     the server said nobody is logged in (401)
//           'unavailable'   the server or database could not be reached, so we do not know
const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [state, setState] = useState({ status: 'loading', user: null })
  const [logoutError, setLogoutError] = useState('')

  const [attempt, setAttempt] = useState(0)

  // On page load, ask the server whether our cookie is still a valid session.
  // Only a 401 means "not logged in". If the server or database is down we say so ('unavailable')
  // instead of pretending the person was logged out.
  useEffect(() => {
    const controller = new AbortController()
    authService
      .getCurrentUser(controller.signal)
      .then((user) => setState({ status: 'authenticated', user }))
      .catch((err) => {
        if (err.name === 'AbortError') return
        if (err.status === 401) setState({ status: 'anonymous', user: null })
        else setState({ status: 'unavailable', user: null, error: err.message })
      })
    return () => controller.abort()
  }, [attempt])

  const retrySession = useCallback(() => {
    setState({ status: 'loading', user: null })
    setAttempt((a) => a + 1)
  }, [])

  const login = useCallback(async (credentials) => {
    const user = await authService.login(credentials)
    setState({ status: 'authenticated', user })
    return user
  }, [])

  const register = useCallback(async (details) => {
    const user = await authService.register(details)
    setState({ status: 'authenticated', user })
    return user
  }, [])

  const logout = useCallback(async () => {
    setLogoutError('')
    try {
      await authService.logout()
      setState({ status: 'anonymous', user: null })
    } catch (err) {
      // Not logged out on the server: keep showing the truth and tell the user.
      setLogoutError(err.message)
    }
  }, [])

  const value = useMemo(() => ({ ...state, login, register, logout, logoutError, retrySession }), [state, login, register, logout, logoutError, retrySession])
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>')
  return ctx
}
