import { useNavigate, useSearchParams } from 'react-router-dom'
import PageHead from '../components/PageHead.jsx'
import ReportForm from '../components/ReportForm.jsx'
import { createReport, uploadReportPhoto } from '../services/reportsService.js'
import useDocumentTitle from '../hooks/useDocumentTitle.js'

// Create a report. This page is wrapped in <RequireAuth>, so a logged-in user always exists here.
export default function ReportItem() {
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const type = params.get('type') === 'found' ? 'found' : 'lost'
  useDocumentTitle(type === 'lost' ? 'Report a lost item' : 'Report a found item')

  const onSubmit = async ({ type: reportType, fields, photo }) => {
    // The server decides the owner from the login session. We never send a user id.
    const report = await createReport({ report_type: reportType, ...fields })
    let notice = 'Your report was saved.'
    let noticeKind = 'success'
    if (photo) {
      try {
        await uploadReportPhoto(report.id, photo)
      } catch (err) {
        notice = `Your report was saved, but the photo could not be added: ${err.message} You can add it from the Edit page.`
        noticeKind = 'warning'
      }
    }
    navigate(`/reports/${report.id}`, { state: { notice, noticeKind }, replace: true })
  }

  return (
    <div className="container">
      <PageHead eyebrow="Report" title={type === 'lost' ? 'Report a lost item' : 'Report a found item'}>
        {type === 'lost'
          ? 'Tell us what you lost. The more specific you are, the easier it is to recognise.'
          : 'Thanks for helping. Describe what you found, but keep one identifying detail private to verify the owner.'}
      </PageHead>

      <div className="form-layout">
        {/* key={type}: switching lost/found gives a fresh form so fields from the other type never leak across */}
        <ReportForm key={type} type={type} onTypeChange={(t) => setParams({ type: t }, { replace: true })}
          submitLabel="Submit report" onSubmit={onSubmit} />
        <aside className="card aside-card" aria-label="Tips">
          <h2>Tips for a good report</h2>
          <ul>
            <li>Mention colour, brand and anything unusual.</li>
            <li>Give the place and rough time.</li>
            <li>Keep personal details out of public text: no phone numbers, ID numbers or email addresses.</li>
            {type === 'found' && <li>Keep one detail private so the real owner can prove it is theirs.</li>}
          </ul>
        </aside>
      </div>
    </div>
  )
}
