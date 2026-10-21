import { useCallback, useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import PageHead from '../components/PageHead.jsx'
import SearchFilterBar from '../components/SearchFilterBar.jsx'
import ReportCard from '../components/ReportCard.jsx'
import Pagination from '../components/Pagination.jsx'
import Button from '../components/Button.jsx'
import { EmptyState, ErrorState, LoadingState } from '../components/States.jsx'
import { getReports } from '../services/reportsService.js'
import useDocumentTitle from '../hooks/useDocumentTitle.js'

const KEYS = ['q', 'type', 'category', 'location', 'since', 'status']
const PAGE_SIZE = 12

export default function Browse() {
  useDocumentTitle('Browse reports')
  // Filters and page live in the URL (?type=lost&q=blue&page=2) so they survive a refresh and can be shared.
  const [params, setParams] = useSearchParams()
  const filters = useMemo(() => Object.fromEntries(KEYS.map((k) => [k, params.get(k) || ''])), [params])
  const page = Math.max(1, parseInt(params.get('page') || '1', 10) || 1)

  // `loaded` stays true after the first load so the old list remains visible while a new search runs.
  const [state, setState] = useState({ status: 'loading', loaded: false, data: null, error: '' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setState((s) => ({ ...s, status: 'loading' }))
    getReports(filters, { page, pageSize: PAGE_SIZE, signal: controller.signal })
      .then((data) => setState({ status: 'ready', loaded: true, data, error: '' }))
      .catch((err) => {
        if (err.name !== 'AbortError') setState({ status: 'error', loaded: false, data: null, error: err.message })
      })
    return () => controller.abort()
  }, [filters, page, attempt])

  const onChange = useCallback((next) => {
    const nextParams = new URLSearchParams()
    KEYS.forEach((k) => next[k] && nextParams.set(k, next[k])) // changing a filter goes back to page 1
    setParams(nextParams, { replace: true })
  }, [setParams])

  const goToPage = (n) => {
    const p = new URLSearchParams(params)
    p.set('page', String(n))
    setParams(p)
    window.scrollTo({ top: 0 })
  }

  const hasFilters = KEYS.some((k) => filters[k])
  const clear = () => setParams({}, { replace: true })
  const data = state.data

  return (
    <div className="container">
      <PageHead eyebrow="Browse" title="Lost &amp; found reports">
        Search titles and descriptions, and narrow the list by type, category, location, date or status.
      </PageHead>
      <SearchFilterBar filters={filters} onChange={onChange} onClear={clear} hasFilters={hasFilters} />

      {state.status === 'loading' && !state.loaded && <LoadingState label="Loading reports…" />}
      {state.status === 'error' && (
        <ErrorState title="Couldn’t load reports" message={state.error} onRetry={() => setAttempt((a) => a + 1)} />
      )}
      {state.loaded && state.status !== 'error' && (
        data.total === 0 ? (
          <EmptyState
            title={hasFilters ? 'No reports match your search' : 'No reports yet'}
            action={hasFilters ? <Button variant="primary" onClick={clear}>Clear filters</Button> : <Button to="/report" variant="primary">Report an item</Button>}
          >
            {hasFilters ? 'Try fewer filters or different keywords.' : 'Be the first to report a lost or found item.'}
          </EmptyState>
        ) : (
          <div aria-busy={state.status === 'loading'}>
            <p className="results-count" aria-live="polite">
              Showing {(data.page - 1) * data.page_size + 1}–{(data.page - 1) * data.page_size + data.items.length} of {data.total} {data.total === 1 ? 'report' : 'reports'}
            </p>
            <div style={{ height: 'var(--space-4)' }} />
            <div className="grid grid--cards">
              {data.items.map((r) => <ReportCard key={r.id} report={r} />)}
            </div>
            <Pagination page={data.page} totalPages={data.total_pages} onChange={goToPage} />
          </div>
        )
      )}
    </div>
  )
}
