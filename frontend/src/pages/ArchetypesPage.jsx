import { api } from '../api/client'
import { useAsync } from '../utils/useAsync'
import { ErrorState, LoadingState } from '../components/common/States'
import ErrorBoundary from '../components/common/ErrorBoundary'
import ArchetypeCatalogView from '../components/dashboard/ArchetypeCatalogView'
import PageHero from '../components/layout/PageHero'

/** Phase 16: the data-discovered batting and bowling archetypes. */
export default function ArchetypesPage() {
  const { data, error, loading, retry } = useAsync(
    (signal) => Promise.all([api.archetypes('batting', signal), api.archetypes('bowling', signal)]),
    []
  )
  return (
    <div className="container">
      <PageHero eyebrow="Player DNA" title="Player" highlight="Archetypes"
        subtitle="Groups of IPL players with a similar Player DNA, discovered from the data and named from what their numbers have in common." />
      {loading && <LoadingState label="Discovering archetypes…" />}
      {error && <ErrorState error={error} onRetry={retry} />}
      {data && (
        <ErrorBoundary>
          <ArchetypeCatalogView
            catalogs={data.map((d) => d.catalog)}
            visualizations={Object.assign({}, ...data.map((d) => d.visualizations))}
          />
        </ErrorBoundary>
      )}
    </div>
  )
}
