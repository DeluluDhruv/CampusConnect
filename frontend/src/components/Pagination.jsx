import Button from './Button.jsx'

// Previous / Next with a "Page 2 of 5" label. Hidden when everything fits on one page.
export default function Pagination({ page, totalPages, onChange }) {
  if (totalPages <= 1) return null
  return (
    <nav className="pagination" aria-label="Pages of results">
      <Button size="small" onClick={() => onChange(page - 1)} disabled={page <= 1}>Previous</Button>
      <span className="pagination__label" aria-current="page">Page {page} of {totalPages}</span>
      <Button size="small" onClick={() => onChange(page + 1)} disabled={page >= totalPages}>Next</Button>
    </nav>
  )
}
