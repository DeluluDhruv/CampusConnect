import { Link } from 'react-router-dom'

export default function Brand() {
  return (
    <Link to="/" className="brand" aria-label="CampusConnect home">
      campusconnect<span className="brand__star" aria-hidden="true">*</span>
    </Link>
  )
}
