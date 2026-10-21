import Button from '../components/Button.jsx'
import Icon from '../components/Icon.jsx'
import useDocumentTitle from '../hooks/useDocumentTitle.js'

const STEPS = [
  { title: 'Report', text: 'Describe what you lost or found: what it looks like, where, and when. Add a photo if it is safe to share.' },
  { title: 'Look for matches', text: 'Browse and search reports, and see experimental match suggestions for your own reports.' },
  { title: 'Verify and claim', text: 'The owner proves it is theirs by answering a question only they know. Contact details stay private until approved.' },
  { title: 'Get it back', text: 'Meet safely on campus, hand it over, and mark the report resolved.' },
]

export default function Landing() {
  useDocumentTitle('')
  return (
    <>
      <section className="hero">
        <svg className="hero__squiggle" viewBox="0 0 400 200" fill="none" aria-hidden="true">
          <path d="M0 150C60 40 130 30 190 100S320 190 400 60" stroke="#111" strokeWidth="3" strokeLinecap="round" />
        </svg>
        <div className="container hero__grid">
          <div>
            <span className="eyebrow">Student lost &amp; found</span>
            <h1>
              Lost it? Found it? <span className="highlight">Let’s get it home.</span>
            </h1>
            <p className="hero__lead">
              CampusConnect helps students report lost belongings, hand in found items and ask each other for help,
              all in one place.
            </p>
            <div className="hero__actions">
              <Button to="/report?type=lost" variant="primary">I lost something</Button>
              <Button to="/report?type=found" variant="dark">I found something</Button>
              <Button to="/browse">Browse reports</Button>
            </div>
          </div>
          <div className="hero-card" aria-label="Illustration of a possible match">
            <div className="hero-card__inner">
              <p className="hero-card__label">Illustration only, not real reports</p>
              <div className="hero-card__item">
                <span className="badge badge--lost" style={{ justifySelf: 'start' }}>Lost</span>
                <strong>Blue college ID card</strong>
                <span className="chip" style={{ justifySelf: 'start' }}>Main gate</span>
              </div>
              <div className="hero-card__link">↕ could be the same item</div>
              <div className="hero-card__item">
                <span className="badge badge--found" style={{ justifySelf: 'start' }}>Found</span>
                <strong>Student identity card</strong>
                <span className="chip" style={{ justifySelf: 'start' }}>Near the gate</span>
              </div>
            </div>
          </div>
        </div>
      </section>

      <section className="section" aria-labelledby="how-title">
        <div className="container">
          <div className="section__head">
            <span className="eyebrow">How it works</span>
            <h2 id="how-title">Four simple steps</h2>
          </div>
          <ol className="steps">
            {STEPS.map((s) => (
              <li key={s.title} className="card step">
                <h3>{s.title}</h3>
                <p>{s.text}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className="section" aria-labelledby="match-title">
        <div className="container">
          <div className="match-section">
            <div>
              <span className="eyebrow">Match suggestions</span>
              <h2 id="match-title">Different words, same item</h2>
              <p>
                People describe things differently: “ID card” or “student identity card”. CampusConnect is being
                built to read reports and <strong>suggest</strong> which ones may belong together, so owners and
                finders find each other faster.
              </p>
              <ul>
                <li><Icon name="check" /> Suggestions are ranked and come with a short explanation.</li>
                <li><Icon name="check" /> A suggestion is a hint, never proof. People still verify ownership.</li>
                <li><Icon name="check" /> Nothing is marked as returned automatically.</li>
              </ul>
              <p className="field__hint">Suggestions are experimental: they compare the wording of reports and have not yet been tested on real campus reports.</p>
            </div>
            <div className="card match-demo" aria-label="Example of how a suggestion may look">
              <span className="badge badge--demo" style={{ justifySelf: 'start' }}>Illustration</span>
              <div className="match-demo__pair">
                <div><strong>Blue scientific calculator</strong><br /><span className="chip">Lost</span></div>
                <span className="match-demo__arrow" aria-hidden="true">↔</span>
                <div><strong>Calculator (blue)</strong><br /><span className="chip">Found</span></div>
              </div>
              <div className="match-demo__why">
                <span className="chip">Same category</span>
                <span className="chip">Shared words</span>
                <span className="chip">Nearby location</span>
              </div>
            </div>
          </div>
        </div>
      </section>

      <section className="section" aria-labelledby="cta-title">
        <div className="container">
          <div className="cta-band">
            <h2 id="cta-title">Ready to get started?</h2>
            <p>Create an account to keep track of your reports, or just browse what has been reported.</p>
            <div className="cta-band__actions">
              <Button to="/register" variant="dark">Create an account</Button>
              <Button to="/login">Log in</Button>
            </div>
          </div>
        </div>
      </section>
    </>
  )
}
