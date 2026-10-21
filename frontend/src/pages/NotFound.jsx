import Button from '../components/Button.jsx'
import { EmptyState } from '../components/States.jsx'
import useDocumentTitle from '../hooks/useDocumentTitle.js'

export default function NotFound() {
  useDocumentTitle('Page not found')
  return (
    <div className="container" style={{ paddingTop: 'var(--space-7)' }}>
      <EmptyState title="Page not found" action={<Button to="/" variant="primary">Back to home</Button>}>
        The page you’re looking for doesn’t exist.
      </EmptyState>
    </div>
  )
}
