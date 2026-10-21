import { useEffect, useRef, useState } from 'react'
import Button from './Button.jsx'
import Icon from './Icon.jsx'
import { TextArea } from './Fields.jsx'
import { ClaimStatusBadge } from './StatusBadge.jsx'
import { formatDate } from './ReportCard.jsx'
import { LoadingState } from './States.jsx'
import { useAuth } from '../context/AuthContext.jsx'
import { getMyClaims, submitClaim } from '../services/claimsService.js'

const NEXT_STEP = {
  pending: 'The person who posted this item will review your claim. Check back here for the decision.',
  approved: 'Your claim was approved and the report is now resolved. Use the contact details below to arrange the hand-over.',
  rejected: 'Your claim was not approved.',
}

/** What a logged-in or logged-out visitor (not the owner) sees on a FOUND report: claim form, claim status, or why not. */
export default function ClaimPanel({ report, onChanged, loginState }) {
  const { status: authStatus } = useAuth()
  const [mine, setMine] = useState({ status: 'idle', claim: null, error: '' })
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const errorRef = useRef(null)

  useEffect(() => {
    if (authStatus !== 'authenticated') return undefined
    const controller = new AbortController()
    setMine({ status: 'loading', claim: null, error: '' })
    getMyClaims({ reportId: report.id, signal: controller.signal })
      .then((d) => setMine({ status: 'ready', claim: d.items[0] || null, error: '' }))
      .catch((err) => err.name !== 'AbortError' && setMine({ status: 'error', claim: null, error: err.message }))
    return () => controller.abort()
  }, [authStatus, report.id])

  const claimable = ['open', 'claim_pending'].includes(report.status)

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    const text = message.trim()
    if (text.length < 10) { setError('Describe what only the owner would know (at least 10 characters).'); return }
    setSubmitting(true)
    try {
      const claim = await submitClaim(report.id, text)
      setMine({ status: 'ready', claim, error: '' })
      setMessage('')
      onChanged?.() // the report moves to "claim pending"
    } catch (err) {
      const field = err.code === 'validation_error' ? err.fieldMessage('message') : ''
      setError(field || err.message)
      setTimeout(() => errorRef.current?.focus(), 0)
    } finally {
      setSubmitting(false)
    }
  }

  const heading = <h2 style={{ fontSize: 'var(--text-lg)' }}>Is this yours?</h2>

  if (authStatus === 'loading' || mine.status === 'loading') return <div className="card">{heading}<LoadingState label="Checking…" /></div>

  if (authStatus === 'unavailable') {
    return <div className="card">{heading}<p className="field__hint">We can’t check your login right now, so claiming is unavailable. Please try again in a moment.</p></div>
  }

  if (authStatus !== 'authenticated') {
    return (
      <div className="card">
        {heading}
        {claimable
          ? <><p className="field__hint">Log in to claim this item. You will be asked to describe something only the owner would know.</p>
              <Button to="/login" state={loginState} variant="primary">Log in to claim</Button></>
          : <p className="field__hint">This item is no longer available to claim.</p>}
      </div>
    )
  }

  if (mine.status === 'error') {
    return <div className="card">{heading}<div className="alert alert--error" role="alert"><Icon name="alert" size={18} /><div><p>{mine.error}</p></div></div></div>
  }

  if (mine.claim) {
    const c = mine.claim
    return (
      <div className="card">
        <h2 style={{ fontSize: 'var(--text-lg)' }}>Your claim</h2>
        <div className="claim-card">
          <div className="claim-card__head"><ClaimStatusBadge status={c.status} /><span className="claim-card__meta">Sent {formatDate(c.created_at)}</span></div>
          <p className="claim-card__message">{c.message}</p>
          {c.review_note && <p className="claim-card__meta"><strong>Note from the owner:</strong> {c.review_note}</p>}
          {c.counterparty && (
            <div className="private-box" style={{ marginBottom: 0 }}>
              <strong>Hand-over contact: {c.counterparty.display_name}</strong>
              <p style={{ margin: 0 }}>{c.counterparty.contact_info || 'They have not added contact details yet. Check back later.'}</p>
            </div>
          )}
          <p className="field__hint" style={{ margin: 0 }}>{NEXT_STEP[c.status]}</p>
        </div>
      </div>
    )
  }

  if (!claimable) {
    return <div className="card">{heading}<p className="field__hint">This item is no longer available to claim.</p></div>
  }

  return (
    <div className="card">
      {heading}
      {report.verification_question && <p><strong>The finder asks:</strong> {report.verification_question}</p>}
      <p className="field__hint">To claim this item, describe something only its owner would know (for example a mark, a sticker or what is inside). Don’t include ID or phone numbers.</p>
      {error && <div className="alert alert--error" role="alert" ref={errorRef} tabIndex={-1}><Icon name="alert" size={18} /><div><p>{error}</p></div></div>}
      <form onSubmit={submit} noValidate>
        <TextArea label="Why is this yours?" required rows={4} maxLength={500} value={message}
          onChange={(e) => { setMessage(e.target.value); setError('') }} />
        <Button type="submit" variant="primary" disabled={submitting}>{submitting ? 'Sending…' : 'Claim this item'}</Button>
      </form>
    </div>
  )
}
