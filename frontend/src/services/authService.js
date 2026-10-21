// Authentication calls. Each returns the user object, or throws an ApiError.
import { api } from './apiClient.js'

export const register = ({ displayName, email, password }) =>
  api('/auth/register', { method: 'POST', body: { display_name: displayName, email, password } }).then((d) => d.user)

export const login = ({ email, password }) =>
  api('/auth/login', { method: 'POST', body: { email, password } }).then((d) => d.user)

export const logout = () => api('/auth/logout', { method: 'POST' })

export const getCurrentUser = (signal) => api('/auth/me', { signal }).then((d) => d.user)
