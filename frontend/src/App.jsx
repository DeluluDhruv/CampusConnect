import { Route, Routes } from 'react-router-dom'
import PublicLayout from './layouts/PublicLayout.jsx'
import { GuestOnly, RequireAuth } from './components/RouteGuards.jsx'
import Landing from './pages/Landing.jsx'
import Browse from './pages/Browse.jsx'
import ReportItem from './pages/ReportItem.jsx'
import ReportDetail from './pages/ReportDetail.jsx'
import ReportEdit from './pages/ReportEdit.jsx'
import Login from './pages/Login.jsx'
import Register from './pages/Register.jsx'
import Dashboard from './pages/Dashboard.jsx'
import NotFound from './pages/NotFound.jsx'

// Each <Route> maps a URL to a page. They all share PublicLayout (navbar + footer).
// RequireAuth = login needed (the dashboard). GuestOnly = only for logged-out visitors.
export default function App() {
  return (
    <Routes>
      <Route element={<PublicLayout />}>
        <Route index element={<Landing />} />
        <Route path="browse" element={<Browse />} />
        <Route path="report" element={<RequireAuth><ReportItem /></RequireAuth>} />
        <Route path="reports/:id" element={<ReportDetail />} />
        <Route path="reports/:id/edit" element={<RequireAuth><ReportEdit /></RequireAuth>} />
        <Route path="login" element={<GuestOnly><Login /></GuestOnly>} />
        <Route path="register" element={<GuestOnly><Register /></GuestOnly>} />
        <Route path="dashboard" element={<RequireAuth><Dashboard /></RequireAuth>} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  )
}
