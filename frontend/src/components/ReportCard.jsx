import { Link } from 'react-router-dom'
import Icon from './Icon.jsx'
import { TypeBadge, StatusBadge } from './StatusBadge.jsx'
import { photoUrl } from '../services/reportsService.js'

export const formatDate = (iso) =>
  new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })

export default function ReportCard({ report }) {
  return (
    <article className="card report-card" aria-labelledby={`title-${report.id}`}>
      {report.has_photo && (
        <img className="report-card__photo" src={photoUrl(report.id)} alt={`Photo of ${report.title}`} loading="lazy" />
      )}
      <div className="report-card__top">
        <TypeBadge type={report.report_type} />
        <StatusBadge status={report.status} />
      </div>
      <h3 id={`title-${report.id}`} className="report-card__title">
        <Link to={`/reports/${report.id}`} className="report-card__link">{report.title}</Link>
      </h3>
      <p className="report-card__desc">{report.description}</p>
      <ul className="meta-list">
        <li><Icon name="tag" size={16} /> {report.category}</li>
        <li><Icon name="pin" size={16} /> {report.location}</li>
        <li><Icon name="calendar" size={16} /> <time dateTime={report.event_date}>{formatDate(report.event_date)}</time></li>
      </ul>
    </article>
  )
}
