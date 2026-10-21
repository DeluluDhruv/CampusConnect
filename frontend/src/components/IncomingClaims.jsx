import { useEffect, useState } from 'react'
import Button from './Button.jsx'
import Icon from './Icon.jsx'
import { ClaimStatusBadge } from './StatusBadge.jsx'
import { formatDate } from './ReportCard.jsx'
import { EmptyState, ErrorState, LoadingState } from './States.jsx'
import { getReportClaims, reviewClaim } from '../services/claimsService.js'

/** The report owner's list of claims on one found report, with Approve / Reject for pending ones. */
export default function IncomingClaims({ reportId, version, onChanged }) {
  const [state, setState] = useState({ status: 'loading', items: [], error: '' })
  const [attempt, setAttempt] = useState(0)
  const [notes, setNotes] = useState({})          // optional note per claim
  const [confirming, setConfirming] = useState(null) // claim id waiting for "Yes, approve"
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    getReportClaims(reportId, { signal: controller.signal })
      .then((d) => setState({ status: 'ready', items: d.items, error: '' }))
      .catch((err) => err.name !== 'AbortError' && setState({ status: 'error', items: [], error: err.message }))
    return () => controller.abort()
  }, [reportId, attempt, version])

  const decide = async (claim, decision) => {
    setBusy(true)
    setActionError('')
    try {
      await reviewClaim(claim.id, decision, notes[claim.id])
      setConfirming(null)
      setAttempt((a) => a + 1)
      onChanged?.() // the report may now be resolved or open again
    } catch (err) {
      setActionError(err.message)
      setAttempt((a) => a + 1) // show the real, current state (for example "already reviewed")
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card detail__claims" aria-labelledby="claims-heading">
      <h2 id="claims-heading" style={{ fontSize: 'var(--text-xl)' }}>Claims on this item</h2>
      <p className="field__hint">Compare each explanation with your private verification detail. Only you can see these claims.</p>
      {state.status === 'loading' && <LoadingState label="Loading claims…" />}
      {state.status === 'error' && <ErrorState title="Couldn’t load claims" message={state.error} onRetry={() => setAttempt((a) => a + 1)} />}
      {actionError && <div className="alert alert--error" role="alert"><Icon name="alert" size={18} /><div><p>{actionError}</p></div></div>}
      {state.status === 'ready' && (state.items.length === 0
        ? <EmptyState title="No claims yet">When someone claims this item, their explanation will appear here.</EmptyState>
        : (
          <ul className="list">
            {state.items.map((c) => (
              <li key={c.id} className="claim-card">
                <div className="claim-card__head">
                  <strong>{c.claimant?.display_name}</strong>
                  <ClaimStatusBadge status={c.status} />
                </div>
                <p className="claim-card__message">{c.message}</p>
                <p className="claim-card__meta">
                  Sent {formatDate(c.created_at)}{c.reviewed_at && <> · Reviewed {formatDate(c.reviewed_at)}</>}
                  {c.review_note && <> · Note: {c.review_note}</>}
                </p>
                {c.counterparty && (
                  <div className="private-box" style={{ marginBottom: 0 }}>
                    <strong>Hand-over contact: {c.counterparty.display_name}</strong>
                    <p style={{ margin: 0 }}>{c.counterparty.contact_info || 'They have not added contact details yet.'}</p>
                  </div>
                )}
                {c.status === 'pending' && (
                  <>
                    <label className="field__label" htmlFor={`note-${c.id}`}>Note to the claimant <span className="field__optional">(optional)</span></label>
                    <input id={`note-${c.id}`} className="input" maxLength={500} value={notes[c.id] || ''}
                      onChange={(e) => setNotes((n) => ({ ...n, [c.id]: e.target.value }))} />
                    {confirming === c.id ? (
                      <div className="alert alert--info" role="alertdialog" aria-label="Confirm approving this claim">
                        <div>
                          <p>Approve this claim? The report will be marked <strong>resolved</strong> and any other pending claims will be rejected. This can’t be undone.</p>
                          <div className="claim-card__actions" style={{ marginTop: 'var(--space-3)' }}>
                            <Button size="small" variant="dark" disabled={busy} onClick={() => decide(c, 'approve')}>{busy ? 'Approving…' : 'Yes, approve'}</Button>
                            <Button size="small" disabled={busy} onClick={() => setConfirming(null)}>Cancel</Button>
                          </div>
                        </div>
                      </div>
                    ) : (
                      <div className="claim-card__actions">
                        <Button size="small" variant="primary" disabled={busy} onClick={() => setConfirming(c.id)}>Approve</Button>
                        <Button size="small" disabled={busy} onClick={() => decide(c, 'reject')}>Reject</Button>
                      </div>
                    )}
                  </>
                )}
              </li>
            ))}
          </ul>
        ))}
    </section>
  )
}
