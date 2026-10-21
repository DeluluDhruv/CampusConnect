import { CLAIM_STATUSES, REPORT_TYPES, STATUSES } from '../data/options.js'

export function TypeBadge({ type }) {
  return <span className={`badge badge--${type}`}>{REPORT_TYPES[type]}</span>
}

export function StatusBadge({ status }) {
  return <span className={`badge badge--${status}`}>{STATUSES[status]}</span>
}

export function DemoBadge({ children = 'Sample data' }) {
  return <span className="badge badge--demo">{children}</span>
}

export function ClaimStatusBadge({ status }) {
  return <span className={`badge badge--claim-${status}`}>{CLAIM_STATUSES[status]}</span>
}
