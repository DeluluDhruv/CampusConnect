import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import PageHead from '../components/PageHead.jsx'
import ReportForm from '../components/ReportForm.jsx'
import Button from '../components/Button.jsx'
import { ErrorState, LoadingState } from '../components/States.jsx'
import { getReport, removeReportPhoto, updateReport, uploadReportPhoto } from '../services/reportsService.js'
import useDocumentTitle from '../hooks/useDocumentTitle.js'

export default function ReportEdit() {
  useDocumentTitle('Edit report')
  const { id } = useParams()
  const navigate = useNavigate()
  const [state, setState] = useState({ status: 'loading', report: null, error: '' })

  useEffect(() => {
    const controller = new AbortController()
    getReport(id, controller.signal)
      .then((report) => setState({ status: 'ready', report, error: '' }))
      .catch((err) => err.name !== 'AbortError' && setState({ status: 'error', report: null, error: err.message }))
    return () => controller.abort()
  }, [id])

  if (state.status === 'loading') return <div className="container" style={{ paddingTop: 'var(--space-7)' }}><LoadingState label="Loading report…" /></div>
  if (state.status === 'error') {
    return <div className="container" style={{ paddingTop: 'var(--space-7)' }}><ErrorState title="Couldn’t load this report" message={state.error} /></div>
  }

  const report = state.report
  if (!report.is_owner || report.status !== 'open') {
    return (
      <div className="container" style={{ paddingTop: 'var(--space-7)' }}>
        <ErrorState title="This report can’t be edited" message={!report.is_owner ? 'You can only edit your own reports.' : 'Only open reports can be edited. Reopen it first if it was closed.'} />
        <p style={{ textAlign: 'center', marginTop: 'var(--space-4)' }}><Link to={`/reports/${report.id}`}>Back to the report</Link></p>
      </div>
    )
  }

  const onSubmit = async ({ fields, photo, removePhoto }) => {
    await updateReport(report.id, fields)
    let notice = 'Your changes were saved.'
    let noticeKind = 'success'
    try {
      if (photo) await uploadReportPhoto(report.id, photo)
      else if (removePhoto) await removeReportPhoto(report.id)
    } catch (err) {
      notice = `Your changes were saved, but the photo was not updated: ${err.message}`
      noticeKind = 'warning'
    }
    navigate(`/reports/${report.id}`, { state: { notice, noticeKind }, replace: true })
  }

  return (
    <div className="container">
      <PageHead eyebrow="Edit" title="Edit your report">The report type ({report.report_type === 'lost' ? 'lost' : 'found'}) cannot be changed.</PageHead>
      <div className="form-layout">
        <ReportForm type={report.report_type} submitLabel="Save changes" existingPhotoId={report.has_photo ? report.id : null}
          initial={{
            title: report.title, category: report.category, description: report.description, location: report.location,
            event_date: report.event_date, distinguishing_details: report.distinguishing_details || '',
            private_verification_detail: report.private_verification_detail || '',
            verification_question: report.verification_question || '',
          }}
          onSubmit={onSubmit} />
        <aside className="card aside-card"><h2>Changed your mind?</h2><p><Button to={`/reports/${report.id}`}>Cancel</Button></p></aside>
      </div>
    </div>
  )
}
