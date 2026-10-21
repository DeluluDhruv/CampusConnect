import { useEffect, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router-dom'
import Button from '../components/Button.jsx'
import Icon from '../components/Icon.jsx'
import { formatDate } from '../components/ReportCard.jsx'
import { StatusBadge, TypeBadge } from '../components/StatusBadge.jsx'
import { ErrorState, LoadingState } from '../components/States.jsx'
import ClaimPanel from '../components/ClaimPanel.jsx'
import IncomingClaims from '../components/IncomingClaims.jsx'
import SuggestionsPanel from '../components/SuggestionsPanel.jsx'
import { changeReportStatus, getReport, photoUrl } from '../services/reportsService.js'
import useDocumentTitle from '../hooks/useDocumentTitle.js'

export default function ReportDetail() {
  const { id } = useParams()
  const location = useLocation()
  const [state, setState] = useState({ status: 'loading', report: null, error: '', notFound: false })
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState('')
  const [confirmClose, setConfirmClose] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [claimsVersion, setClaimsVersion] = useState(0) // bumped to make the claims list reload
  useDocumentTitle(state.report ? state.report.title : 'Report')

  useEffect(() => {
    const controller = new AbortController()
    setState((s) => (s.report ? s : { ...s, status: 'loading' })) // a refresh keeps the page on screen
    getReport(id, controller.signal)
      .then((report) => setState({ status: 'ready', report, error: '', notFound: false }))
      .catch((err) => err.name !== 'AbortError' && setState({ status: 'error', report: null, error: err.message, notFound: err.status === 404 || err.status === 422 }))
    return () => controller.abort()
  }, [id, attempt])

  const changeStatus = async (status) => {
    setBusy(true)
    setActionError('')
    try {
      const report = await changeReportStatus(id, status)
      setState({ status: 'ready', report, error: '', notFound: false })
      setConfirmClose(false)
    } catch (err) {
      setActionError(err.message)
    } finally {
      setBusy(false)
    }
  }

  if (state.status === 'loading') return <div className="container" style={{ paddingTop: 'var(--space-7)' }}><LoadingState label="Loading report…" /></div>
  if (state.status === 'error') {
    return (
      <div className="container" style={{ paddingTop: 'var(--space-7)' }}>
        <ErrorState title={state.notFound ? 'Report not found' : 'Couldn’t load this report'}
          message={state.notFound ? 'This report does not exist or is no longer available.' : state.error}
          onRetry={state.notFound ? undefined : () => setAttempt((a) => a + 1)} />
        <p style={{ textAlign: 'center', marginTop: 'var(--space-4)' }}><Link to="/browse">Back to all reports</Link></p>
      </div>
    )
  }

  const r = state.report
  return (
    <div className="container detail">
      <p className="detail__back"><Link to="/browse">← All reports</Link></p>
      {location.state?.notice && (location.state.noticeKind === 'warning'
        ? <div className="alert alert--error" role="alert"><Icon name="alert" size={20} /><div><p>{location.state.notice}</p></div></div>
        : <div className="alert alert--success" role="status"><Icon name="check" size={20} /><div><p>{location.state.notice}</p></div></div>)}

      <div className="detail__grid">
        <div>
        <article className="card detail__main" aria-labelledby="report-heading">
          <div className="report-card__top"><TypeBadge type={r.report_type} /><StatusBadge status={r.status} /></div>
          <h1 id="report-heading" style={{ fontSize: 'var(--text-2xl)' }}>{r.title}</h1>
          {r.has_photo && <img className="detail__photo" src={photoUrl(r.id)} alt={`Photo of ${r.title}`} />}
          <h2 className="detail__label">Description</h2>
          <p>{r.description}</p>
          {r.distinguishing_details && (<><h2 className="detail__label">Distinguishing details</h2><p>{r.distinguishing_details}</p></>)}
          <ul className="meta-list" style={{ marginTop: 'var(--space-4)' }}>
            <li><Icon name="tag" size={16} /> {r.category}</li>
            <li><Icon name="pin" size={16} /> {r.location}</li>
            <li><Icon name="calendar" size={16} /> {r.report_type === 'lost' ? 'Lost' : 'Found'} on <time dateTime={r.event_date}>{formatDate(r.event_date)}</time></li>
            <li><Icon name="clock" size={16} /> Reported {formatDate(r.created_at)}{r.resolved_at && <> · Resolved {formatDate(r.resolved_at)}</>}</li>
          </ul>
        </article>
        {r.is_owner && r.report_type === 'found' && (
          <IncomingClaims reportId={r.id} version={claimsVersion} onChanged={() => setAttempt((a) => a + 1)} />
        )}
        {r.is_owner && ['open', 'claim_pending'].includes(r.status) && <SuggestionsPanel reportId={r.id} />}
        </div>

        <aside className="detail__side" aria-label="Report actions">
          {r.is_owner ? (
            <div className="card">
              <h2 style={{ fontSize: 'var(--text-lg)' }}>Your report</h2>
              {r.private_verification_detail && (
                <div className="private-box">
                  <strong>Private verification detail</strong>
                  <p style={{ margin: 0 }}>{r.private_verification_detail}</p>
                  <p className="field__hint" style={{ margin: 0 }}>Only you can see this.</p>
                </div>
              )}
              {r.verification_question && <p className="field__hint"><strong>Question asked of claimants:</strong> {r.verification_question}</p>}
              {actionError && <div className="alert alert--error" role="alert"><Icon name="alert" size={18} /><div><p>{actionError}</p></div></div>}
              <div className="detail__actions">
                {r.status === 'open' && (
                  <>
                    <Button to={`/reports/${r.id}/edit`}>Edit report</Button>
                    <Button variant="primary" onClick={() => changeStatus('resolved')} disabled={busy}>
                      {r.report_type === 'lost' ? 'Mark as found / resolved' : 'Mark as returned / resolved'}
                    </Button>
                    {!confirmClose
                      ? <Button onClick={() => setConfirmClose(true)} disabled={busy}>Close report</Button>
                      : (
                        <div className="alert alert--info" role="alertdialog" aria-label="Confirm closing the report">
                          <div>
                            <p>Close this report? It will be hidden from other people. You can reopen it later.</p>
                            <div style={{ display: 'flex', gap: 'var(--space-2)', marginTop: 'var(--space-3)' }}>
                              <Button size="small" variant="dark" onClick={() => changeStatus('closed')} disabled={busy}>Yes, close it</Button>
                              <Button size="small" onClick={() => setConfirmClose(false)} disabled={busy}>Keep open</Button>
                            </div>
                          </div>
                        </div>
                      )}
                  </>
                )}
                {r.status === 'claim_pending' && <p className="field__hint">Someone has claimed this item. Review the claim(s) below. You can’t close or resolve the report until every claim is decided.</p>}
                {r.status === 'closed' &&<Button variant="primary" onClick={() => changeStatus('open')} disabled={busy}>Reopen report</Button>}
                {r.status === 'resolved' && <p className="field__hint">This report is resolved and can no longer be changed.</p>}
              </div>
            </div>
          ) : r.report_type === 'found' ? (
            <ClaimPanel report={r} loginState={{ from: location.pathname }} onChanged={() => { setAttempt((a) => a + 1); setClaimsVersion((v) => v + 1) }} />
          ) : (
            <div className="card">
              <h2 style={{ fontSize: 'var(--text-lg)' }}>Did you find this?</h2>
              <p className="field__hint">If you found it, create a “found” report so the owner can claim it. Contacting people directly is not part of the app.</p>
            </div>
          )}
        </aside>
      </div>
    </div>
  )
}
