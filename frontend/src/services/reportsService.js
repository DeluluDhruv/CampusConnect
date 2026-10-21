// Everything the app needs from the report endpoints. Pages call these functions and never build URLs themselves.
import { api } from './apiClient.js'

const toQuery = (params) => {
  const qs = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') qs.set(key, String(value))
  })
  const text = qs.toString()
  return text ? `?${text}` : ''
}

/** filters: { q, type, category, location, status, since }  ->  { items, page, page_size, total, total_pages } */
export const getReports = (filters = {}, { page = 1, pageSize = 12, signal } = {}) =>
  api(`/reports${toQuery({ ...filters, page, page_size: pageSize })}`, { signal })

export const getMyReports = ({ page = 1, pageSize = 50, signal } = {}) =>
  api(`/reports/mine${toQuery({ page, page_size: pageSize })}`, { signal })

export const getReport = (id, signal) => api(`/reports/${id}`, { signal }).then((d) => d.report)

export const createReport = (payload) => api('/reports', { method: 'POST', body: payload }).then((d) => d.report)

export const updateReport = (id, payload) => api(`/reports/${id}`, { method: 'PATCH', body: payload }).then((d) => d.report)

export const changeReportStatus = (id, status) =>
  api(`/reports/${id}/status`, { method: 'POST', body: { status } }).then((d) => d.report)

export const uploadReportPhoto = (id, file) => {
  const form = new FormData()
  form.append('file', file)
  return api(`/reports/${id}/photo`, { method: 'POST', body: form }).then((d) => d.report)
}

export const removeReportPhoto = (id) => api(`/reports/${id}/photo`, { method: 'DELETE' }).then((d) => d.report)

export const photoUrl = (id) => `/api/reports/${id}/photo`

/** Possible matches for MY open report (owner only). Similarity hints from the TF-IDF baseline: never proof. */
export const getSuggestions = (id, { limit = 3, signal } = {}) => api(`/reports/${id}/suggestions${toQuery({ limit })}`, { signal })
