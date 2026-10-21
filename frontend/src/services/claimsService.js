// Calls to the claim endpoints. Pages use these functions and never build URLs themselves.
import { api } from './apiClient.js'

const toQuery = (params) => {
  const qs = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') qs.set(key, String(value))
  })
  const text = qs.toString()
  return text ? `?${text}` : ''
}

/** Claim a found report. The claimant is the logged-in user; we never send a user id. */
export const submitClaim = (reportId, message) =>
  api(`/reports/${reportId}/claims`, { method: 'POST', body: { message } }).then((d) => d.claim)

/** Claims I submitted. filters: { reportId, status }  ->  { items, page, page_size, total, total_pages } */
export const getMyClaims = ({ reportId, status, page = 1, pageSize = 50, signal } = {}) =>
  api(`/claims/mine${toQuery({ report_id: reportId, status, page, page_size: pageSize })}`, { signal })

/** Claims on reports I posted. */
export const getIncomingClaims = ({ status, page = 1, pageSize = 50, signal } = {}) =>
  api(`/claims/incoming${toQuery({ status, page, page_size: pageSize })}`, { signal })

/** Claims on ONE report (owner only). */
export const getReportClaims = (reportId, { signal } = {}) => api(`/reports/${reportId}/claims?page_size=50`, { signal })

/** decision: 'approve' | 'reject'. Only the report owner may do this. */
export const reviewClaim = (claimId, decision, note) =>
  api(`/claims/${claimId}/review`, { method: 'POST', body: { decision, note: note || null } }).then((d) => d.claim)
