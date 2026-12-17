import ChartRenderer from '../charts/ChartRenderer'
import ClaimCard from '../evidence/ClaimCard'
import MetricCardGrid from '../evidence/MetricCardGrid'
import MethodologyPanel from '../evidence/MethodologyPanel'
import DimensionLeadershipTable from './DimensionLeadershipTable'
import WeightedScorePanel from './WeightedScorePanel'
import './structured.css'

const SECTION_ORDER = { headline: 0, verdict: 0, evidence: 1, chart: 2, finding: 3, caveat: 4, methodology: 5 }

/**
 * Renders a full `story.models.StoryResult` (Phase 11 requirement 12: "the backend
 * story/result contract should determine composition" -- this component iterates
 * `story.sections` rather than a hardcoded layout, mirroring `story/report.py`'s own
 * visual-hierarchy ordering).
 */
export default function StoryView({ story, visualizations }) {
  const evidenceById = Object.fromEntries((story.evidence || []).map((e) => [e.evidence_id, e]))
  const claimById = Object.fromEntries((story.claims || []).map((c) => [c.claim_id, c]))
  const orderedSections = [...(story.sections || [])].sort(
    (a, b) => (SECTION_ORDER[a.kind] ?? 3) - (SECTION_ORDER[b.kind] ?? 3)
  )

  return (
    <div className="story-view">
      <div className="verdict-panel">
        <p className="verdict-text">{story.conclusion}</p>
      </div>

      {story.dimension_results?.length > 1 && <DimensionLeadershipTable dimensions={story.dimension_results} />}

      {orderedSections.map((section, idx) => (
        <section className="story-section" key={idx}>
          {section.title && section.kind !== 'headline' && <h3>{section.title}</h3>}
          {/* the verdict panel above already shows the conclusion -- never repeat it */}
          {section.body && section.body !== story.conclusion && <p className="story-section-body">{section.body}</p>}
          <MetricCardGrid cards={section.metric_cards} />
          {section.visualization_ref && visualizations?.[section.visualization_ref] && (
            <ChartRenderer spec={visualizations[section.visualization_ref]} title={section.title} />
          )}
          {section.claim_ids?.map((id) => claimById[id] && (
            <ClaimCard key={id} claim={claimById[id]} evidenceById={evidenceById} hideStatement={claimById[id].statement === story.conclusion} />
          ))}
        </section>
      ))}

      {story.weighted_score && <WeightedScorePanel weightedScore={story.weighted_score} />}

      <MethodologyPanel methodology={story.methodology} limitations={story.limitations} />
    </div>
  )
}
