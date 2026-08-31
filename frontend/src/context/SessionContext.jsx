import { createContext, useCallback, useContext, useMemo, useState } from 'react'

/**
 * Holds the `session_id` the backend hands back from `/api/ask` (Phase 11
 * requirement 9: "session-local context is enough" -- no login, no persistent
 * user memory). Kept in `sessionStorage` so a page refresh within the same tab
 * still gets follow-up context, but a new tab or the next day starts fresh.
 */
const SessionContext = createContext(null)

const STORAGE_KEY = 'ipl-intelligence-session-id'

export function SessionProvider({ children }) {
  const [sessionId, setSessionIdState] = useState(() => {
    try {
      return sessionStorage.getItem(STORAGE_KEY) || null
    } catch {
      return null
    }
  })

  const setSessionId = useCallback((id) => {
    setSessionIdState(id)
    try {
      if (id) sessionStorage.setItem(STORAGE_KEY, id)
    } catch {
      // Private-browsing/storage-disabled contexts -- session context simply
      // won't persist across a refresh, which is a graceful degradation, not a
      // crash.
    }
  }, [])

  const resetSession = useCallback(() => {
    setSessionIdState(null)
    try {
      sessionStorage.removeItem(STORAGE_KEY)
    } catch {
      // ignore
    }
  }, [])

  const value = useMemo(() => ({ sessionId, setSessionId, resetSession }), [sessionId, setSessionId, resetSession])
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>
}

export function useSession() {
  const ctx = useContext(SessionContext)
  if (!ctx) throw new Error('useSession must be used within a SessionProvider')
  return ctx
}
