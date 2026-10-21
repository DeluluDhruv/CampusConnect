import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import DashboardLayout from '../layouts/DashboardLayout.jsx'
import Button from '../components/Button.jsx'
import { EmptyState, ErrorState, LoadingState } from '../components/States.jsx'
import { formatDate } from '../components/ReportCard.jsx'
import { ClaimStatusBadge, StatusBadge, TypeBadge } from '../components/StatusBadge.jsx'
import { getMyReports, getSuggestions } from '../services/reportsService.js'
import { SuggestionItem } from '../components/SuggestionsPanel.jsx'
import ContactForm from '../components/ContactForm.jsx'
import { getIncomingClaims, getMyClaims } from '../services/claimsService.js'
import { useAuth } from '../context/AuthContext.jsx'
import useDocumentTitle from '../hooks/useDocumentTitle.js'

export default function Dashboard() {
  useDocumentTitle('Dashboard')
  const { user } = useAuth() // this page is wrapped in <RequireAuth>, so a user always exists here
  const [mine, setMine] = useState({ status: 'loading', data: null, error: '' })
  const [incoming, setIncoming] = useState({ status: 'loading', data: null, error: '' })
  const [submitted, setSubmitted] = useState({ status: 'loading', data: null, error: '' })
  const [matches, setMatches] = useState({ status: 'loading', items: [], error: '' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setMine({ status: 'loading', data: null, error: '' })
    getMyReports({ signal: controller.signal })
      .then((data) => setMine({ status: 'ready', data, error: '' }))
      .catch((err) => err.name !== 'AbortError' && setMine({ status: 'error', data: null, error: err.message }))
    getIncomingClaims({ signal: controller.signal })
      .then((data) => setIncoming({ status: 'ready', data, error: '' }))
      .catch((err) => err.name !== 'AbortError' && setIncoming({ status: 'error', data: null, error: err.message }))
    getMyClaims({ signal: controller.signal })
      .then((data) => setSubmitted({ status: 'ready', data, error: '' }))
      .catch((err) => err.name !== 'AbortError' && setSubmitted({ status: 'error', data: null, error: err.message }))
    return () => controller.abort()
  }, [attempt])

  // Possible matches: suggestions for (up to) my 5 newest open reports. A failure for one report does not hide the others.
  useEffect(() => {
    if (mine.status !== 'ready') return undefined
    const controller = new AbortController()
    const open = mine.data.items.filter((r) => r.status === 'open').slice(0, 5)
    if (open.length === 0) { setMatches({ status: 'ready', items: [], error: '' }); return undefined }
    setMatches({ status: 'loading', items: [], error: '' })
    Promise.allSettled(open.map((r) => getSuggestions(r.id, { limit: 2, signal: controller.signal }).then((d) => ({ report: r, suggestions: d.suggestions }))))
      .then((results) => {
        if (controller.signal.aborted) return
        const ok = results.filter((x) => x.status === 'fulfilled').map((x) => x.value).filter((x) => x.suggestions.length)
        const failed = results.find((x) => x.status === 'rejected')
        setMatches({ status: ok.length === 0 && failed ? 'error' : 'ready', items: ok, error: failed ? failed.reason.message : '' })
      })
    return () => controller.abort()
  }, [mine])

  // Recent activity: real events from data already loaded above (no extra API, nothing invented).
  const activity = [
    ...(mine.data?.items || []).map((r) => ({ key: `r${r.id}`, when: r.created_at, text: `You reported a ${r.report_type} item: ${r.title}` })),
    ...(submitted.data?.items || []).flatMap((c) => [
      { key: `cs${c.id}`, when: c.created_at, text: `You claimed: ${c.report.title}` },
      ...(c.reviewed_at ? [{ key: `cr${c.id}`, when: c.reviewed_at, text: `Your claim on “${c.report.title}” was ${c.status}` }] : []),
    ]),
    ...(incoming.data?.items || []).flatMap((c) => [
      { key: `ic${c.id}`, when: c.created_at, text: `${c.claimant?.display_name || 'Someone'} claimed: ${c.report.title}` },
      ...(c.reviewed_at ? [{ key: `ir${c.id}`, when: c.reviewed_at, text: `You ${c.status} the claim on “${c.report.title}”` }] : []),
    ]),
  ].sort((a, b) => String(b.when).localeCompare(String(a.when))).slice(0, 8)

  return (
    <DashboardLayout>
      <div id="overview" className="dash__section">
        <h1 style={{ fontSize: 'var(--text-2xl)' }}>Welcome, {user.display_name}</h1>
      </div>

      <section id="my-reports" className="dash__section" aria-labelledby="my-reports-title">
        <h2 id="my-reports-title" style={{ fontSize: 'var(--text-xl)' }}>My reports</h2>
        {mine.status === 'loading' && <LoadingState label="Loading your reports…" />}
        {mine.status === 'error' && <ErrorState title="Couldn’t load your reports" message={mine.error} onRetry={() => setAttempt((a) => a + 1)} />}
        {mine.status === 'ready' && (mine.data.total === 0 ? (
          <EmptyState title="No reports yet" action={<Button to="/report" variant="primary">Report an item</Button>}>
            Reports you create will appear here.
          </EmptyState>
        ) : (
          <>
            <p className="results-count">{mine.data.total} {mine.data.total === 1 ? 'report' : 'reports'}{mine.data.total_pages > 1 && ` (showing the latest ${mine.data.items.length})`}</p>
            <ul className="list" style={{ marginTop: 'var(--space-3)' }}>
              {mine.data.items.map((r) => (
                <li key={r.id} className="list__item">
                  <div>
                    <h3><Link to={`/reports/${r.id}`}>{r.title}</Link></h3>
                    <p>{r.category} · {r.location}</p>
                  </div>
                  <div style={{ display: 'flex', gap: 'var(--space-2)' }}><TypeBadge type={r.report_type} /><StatusBadge status={r.status} /></div>
                </li>
              ))}
            </ul>
            <div style={{ marginTop: 'var(--space-4)' }}><Button to="/report" variant="primary">Report an item</Button></div>
          </>
        ))}
      </section>

      <section id="incoming-claims" className="dash__section" aria-labelledby="incoming-title">
        <h2 id="incoming-title" style={{ fontSize: 'var(--text-xl)' }}>Incoming claims</h2>
        <p className="field__hint" style={{ marginBottom: 'var(--space-3)' }}>People who say a found item you posted is theirs. Open the report to review.</p>
        {incoming.status === 'loading' && <LoadingState label="Loading claims…" />}
        {incoming.status === 'error' && <ErrorState title="Couldn’t load incoming claims" message={incoming.error} onRetry={() => setAttempt((a) => a + 1)} />}
        {incoming.status === 'ready' && (incoming.data.total === 0
          ? <EmptyState title="No incoming claims">Claims on your found reports will appear here.</EmptyState>
          : (
            <ul className="list">
              {incoming.data.items.map((c) => (
                <li key={c.id} className="list__item">
                  <div>
                    <h3><Link to={`/reports/${c.report.id}`}>{c.report.title}</Link></h3>
                    <p>Claimed by {c.claimant?.display_name}</p>
                  </div>
                  <ClaimStatusBadge status={c.status} />
                </li>
              ))}
            </ul>
          ))}
      </section>

      <section id="my-claims" className="dash__section" aria-labelledby="my-claims-title">
        <h2 id="my-claims-title" style={{ fontSize: 'var(--text-xl)' }}>My claims</h2>
        <p className="field__hint" style={{ marginBottom: 'var(--space-3)' }}>Found items you have claimed, and the owner’s decision.</p>
        {submitted.status === 'loading' && <LoadingState label="Loading your claims…" />}
        {submitted.status === 'error' && <ErrorState title="Couldn’t load your claims" message={submitted.error} onRetry={() => setAttempt((a) => a + 1)} />}
        {submitted.status === 'ready' && (submitted.data.total === 0
          ? <EmptyState title="No claims yet" action={<Button to="/browse?type=found" variant="primary">Browse found items</Button>}>If you spot something of yours, open the report and claim it.</EmptyState>
          : (
            <ul className="list">
              {submitted.data.items.map((c) => (
                <li key={c.id} className="list__item">
                  <div>
                    <h3><Link to={`/reports/${c.report.id}`}>{c.report.title}</Link></h3>
                    <p>{c.review_note ? `Note: ${c.review_note}` : 'Waiting for the owner’s decision'}</p>
                  </div>
                  <ClaimStatusBadge status={c.status} />
                </li>
              ))}
            </ul>
          ))}
      </section>

      <section id="matches" className="dash__section" aria-labelledby="matches-title">
        <h2 id="matches-title" style={{ fontSize: 'var(--text-xl)' }}>Possible matches</h2>
        <p className="field__hint" style={{ marginBottom: 'var(--space-3)' }}>
          Experimental: reports of the opposite type with similar wording to your open reports. They are hints to check, never proof, and nothing is approved automatically.
        </p>
        {matches.status === 'loading' && <LoadingState label="Looking for similar reports…" />}
        {matches.status === 'error' && <ErrorState title="Couldn’t load possible matches" message={matches.error} />}
        {matches.status === 'ready' && (matches.items.length === 0
          ? <EmptyState title="No possible matches yet">When someone reports something similar to one of your open reports, it will show up here.</EmptyState>
          : matches.items.map(({ report, suggestions }) => (
            <div key={report.id} style={{ marginBottom: 'var(--space-4)' }}>
              <h3 style={{ fontSize: 'var(--text-base)', marginBottom: 'var(--space-2)' }}>For your report: <Link to={`/reports/${report.id}`}>{report.title}</Link></h3>
              <ul className="list">{suggestions.map((s) => <SuggestionItem key={s.id} s={s} />)}</ul>
            </div>
          )))}
      </section>

      <section id="contact" className="dash__section" aria-labelledby="contact-title">
        <h2 id="contact-title" style={{ fontSize: 'var(--text-xl)' }}>Hand-over contact</h2>
        <ContactForm />
      </section>

      <section id="activity" className="dash__section" aria-labelledby="activity-title">
        <h2 id="activity-title" style={{ fontSize: 'var(--text-xl)' }}>Recent activity</h2>
        <p className="field__hint" style={{ marginBottom: 'var(--space-3)' }}>Built from your own reports and claims.</p>
        {mine.status === 'loading' || incoming.status === 'loading' || submitted.status === 'loading'
          ? <LoadingState label="Loading activity…" />
          : activity.length === 0
            ? <EmptyState title="No activity yet">Create a report or submit a claim and it will show up here.</EmptyState>
            : (
              <ul className="timeline">
                {activity.map((a) => <li key={a.key}><time dateTime={a.when}>{formatDate(a.when)}</time>{a.text}</li>)}
              </ul>
            )}
      </section>
    </DashboardLayout>
  )
}
