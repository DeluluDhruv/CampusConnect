import { Link } from 'react-router-dom'
import Brand from './Brand.jsx'

export default function Footer() {
  return (
    <footer className="footer">
      <div className="container">
        <div className="footer__grid">
          <div>
            <Brand />
            <p className="footer__note">A student-run way to get lost belongings back to their owners.</p>
          </div>
          <nav aria-label="Explore">
            <h2>Explore</h2>
            <ul>
              <li><Link to="/browse">Browse reports</Link></li>
              <li><Link to="/report?type=lost">Report a lost item</Link></li>
              <li><Link to="/report?type=found">Report a found item</Link></li>
            </ul>
          </nav>
          <nav aria-label="Account">
            <h2>Account</h2>
            <ul>
              <li><Link to="/login">Log in</Link></li>
              <li><Link to="/register">Register</Link></li>
              <li><Link to="/dashboard">Dashboard</Link></li>
            </ul>
          </nav>
        </div>
        <p className="footer__legal">
          Early build: lost-and-found reports, claims and experimental match suggestions work; help requests and offers are not available yet. © {new Date().getFullYear()} CampusConnect.
        </p>
      </div>
    </footer>
  )
}
