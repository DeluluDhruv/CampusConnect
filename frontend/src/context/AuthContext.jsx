import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import * as authService from '../services/authService.js'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [state, setState] = useState({ status: 'loading', user: null })
  const [logoutError, setLogoutError] = useState('')
  const [attempt, setAttempt] = useState(0)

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
