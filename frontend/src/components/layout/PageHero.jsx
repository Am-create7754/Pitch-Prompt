import './page-hero.css'

/** The opening of every section page: an eyebrow, a giant condensed title whose last
 * words carry the lime-to-cyan highlight, one line of what the page does, and an
 * optional aside (stats, a portrait, actions). */
export default function PageHero({ eyebrow, title, highlight, subtitle, aside, children, compact = false }) {
  return (
    <header className={`page-hero ${compact ? 'page-hero-compact' : ''}`}>
      <div className="page-hero-copy">
        {eyebrow && <span className="eyebrow"><span className="page-hero-dot" aria-hidden="true" />{eyebrow}</span>}
        <h1 className="page-hero-title">
          {title}
          {highlight && <> <span className="page-hero-hl">{highlight}</span></>}
        </h1>
        {subtitle && <p className="page-hero-sub">{subtitle}</p>}
        {children}
      </div>
      {aside && <div className="page-hero-aside">{aside}</div>}
    </header>
  )
}
