import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { TypeBadge } from './StatusBadge.jsx'
import { formatDate } from './ReportCard.jsx'
import { EmptyState, ErrorState, LoadingState } from './States.jsx'
import { getSuggestions } from '../services/reportsService.js'

const percent = (x) => `${Math.round(x * 100)}%`

/** One suggested report. The score is wording similarity, NOT a probability, and is shown that way. */
export function SuggestionItem({ s }) {
  return (
    <li className="match-item">
      <div style={{ display: 'flex', gap: 'var(--space-2)', alignItems: 'center', flexWrap: 'wrap' }}>
        <TypeBadge type={s.report_type} />
        <strong><Link to={`/reports/${s.id}`}>{s.title}</Link></strong>
      </div>
      <span className="field__hint" style={{ margin: 0 }}>
        {s.category}{s.same_category && ' (same category)'} · {s.location}{s.same_location && ' (same place)'} · {formatDate(s.event_date)}
      </span>
      <span>Wording similarity: <strong>{percent(s.similarity)}</strong> <span className="field__hint">(a hint, not a probability)</span></span>
      {s.shared_terms.length > 0 && (
        <span style={{ display: 'flex', gap: 'var(--space-2)', flexWrap: 'wrap', alignItems: 'center' }}>
          Shared words:
          {s.shared_terms.map((t) => <span className="chip" key={t.term}>{t.term}</span>)}
        </span>
      )}
    </li>
  )
}

/** Possible matches for ONE of my open reports, loaded from the backend. Read-only: nothing here approves or changes anything. */
export default function SuggestionsPanel({ reportId }) {
  const [state, setState] = useState({ status: 'loading', data: null, error: '' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setState({ status: 'loading', data: null, error: '' })
    getSuggestions(reportId, { signal: controller.signal })
      .then((data) => setState({ status: 'ready', data, error: '' }))
      .catch((err) => err.name !== 'AbortError' && setState({ status: 'error', data: null, error: err.message }))
    return () => controller.abort()
  }, [reportId, attempt])

  return (
    <section className="card detail__claims" aria-labelledby={`sugg-${reportId}`}>
      <h2 id={`sugg-${reportId}`} style={{ fontSize: 'var(--text-xl)' }}>Possible matches <span className="chip">Experimental</span></h2>
      {state.status === 'loading' && <LoadingState label="Looking for similar reports…" />}
      {state.status === 'error' && <ErrorState title="Couldn’t load suggestions" message={state.error} onRetry={() => setAttempt((a) => a + 1)} />}
      {state.status === 'ready' && (
        <>
          <p className="field__hint">{state.data.notice}</p>
          {state.data.suggestions.length === 0
            ? <EmptyState title="No similar reports yet">Nothing shares enough wording with this report right now. New reports are added all the time: check back later.</EmptyState>
            : <ul className="list">{state.data.suggestions.map((s) => <SuggestionItem key={s.id} s={s} />)}</ul>}
        </>
      )}
    </section>
  )
}
