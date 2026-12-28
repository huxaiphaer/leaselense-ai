import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, ApiError, UNAUTHORIZED_EVENT } from '@/lib/api'
import type { SessionUser } from '@/lib/types'

interface AuthValue {
  /** undefined while the session is being checked, null when signed out. */
  user: SessionUser | null | undefined
  /** Set when the session check itself failed (server unreachable), which is not "signed out". */
  error: Error | undefined
  retry: () => void
  signIn: (email: string, password: string) => Promise<void>
  signOut: () => Promise<void>
}

const Ctx = createContext<AuthValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<SessionUser | null>()
  const [error, setError] = useState<Error>()

  const check = useCallback(() => {
    api
      .me()
      .then((u) => {
        setUser(u)
        setError(undefined)
      })
      .catch((e: unknown) => {
        if (e instanceof ApiError && e.status === 401) setUser(null)
        else setError(e instanceof Error ? e : new Error(String(e)))
      })
  }, [])

  useEffect(() => {
    check()
    // Any request answered with 401 means the session ended: show the sign-in page.
    const onUnauthorized = () => setUser(null)
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
  }, [check])

  const value = useMemo<AuthValue>(
    () => ({
      user,
      error,
      retry: check,
      signIn: async (email, password) => setUser(await api.login(email, password)),
      signOut: async () => {
        await api.logout()
        setUser(null)
      },
    }),
    [user, error, check],
  )
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useAuth(): AuthValue {
  const v = useContext(Ctx)
  if (!v) throw new Error('useAuth must be used inside AuthProvider')
  return v
}
