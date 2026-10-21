export default function PageHead({ eyebrow, title, children }) {
  return (
    <div className="page-head">
      {eyebrow && <span className="eyebrow">{eyebrow}</span>}
      <h1>{title}</h1>
      {children && <p>{children}</p>}
    </div>
  )
}

export function DemoBanner({ children }) {
  return (
    <div className="demo-banner" role="note">
      <span className="badge badge--demo">Demo</span>
      <span>{children}</span>
    </div>
  )
}
