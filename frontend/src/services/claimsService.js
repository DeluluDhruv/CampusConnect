import { api } from './apiClient.js'

const toQuery = (params) => {
  const qs = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') qs.set(key, String(value))
  })
  const text = qs.toString()
  return text ? `?${text}` : ''
}

export const submitClaim = (reportId, message) =>
  api(`/reports/${reportId}/claims`, { method: 'POST', body: { message } }).then((d) => d.claim)

export const getMyClaims = ({ reportId, status, page = 1, pageSize = 50, signal } = {}) =>
  api(`/claims/mine${toQuery({ report_id: reportId, status, page, page_size: pageSize })}`, { signal })

export const getIncomingClaims = ({ status, page = 1, pageSize = 50, signal } = {}) =>
  api(`/claims/incoming${toQuery({ status, page, page_size: pageSize })}`, { signal })

export const getReportClaims = (reportId, { signal } = {}) => api(`/reports/${reportId}/claims?page_size=50`, { signal })

export const reviewClaim = (claimId, decision, note) =>
  api(`/claims/${claimId}/review`, { method: 'POST', body: { decision, note: note || null } }).then((d) => d.claim)
