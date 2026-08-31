import { useCallback, useEffect, useRef, useState } from 'react'

/**
 * Small fetch-on-mount/deps-change hook (this phase's requirement 38: avoid
 * repeated identical calls, avoid a heavy state library "unless complexity
 * genuinely requires it" -- plain hooks are enough here). Cancels the in-flight
 * request on unmount/deps-change via AbortController.
 *
 * @param {(signal: AbortSignal) => Promise<any>} fetcher
 * @param {Array<any>} deps
 * @param {{skip?: boolean}} [options]
 */
export function useAsync(fetcher, deps, options = {}) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(!options.skip)
  const fetcherRef = useRef(fetcher)
  fetcherRef.current = fetcher
  const [reloadToken, setReloadToken] = useState(0)

  useEffect(() => {
    if (options.skip) {
      setLoading(false)
      return undefined
    }
    const controller = new AbortController()
    setLoading(true)
    setError(null)
    fetcherRef
      .current(controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) {
          setData(result)
          setLoading(false)
        }
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          setError(err)
          setLoading(false)
        }
      })
    return () => controller.abort()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, reloadToken, options.skip])

  const retry = useCallback(() => setReloadToken((t) => t + 1), [])

  return { data, error, loading, retry }
}
