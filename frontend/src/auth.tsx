import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react'

export type Role = 'admin' | 'employee'
type Session = { token: string; role: Role }

const KEY = 'borderless.session'

function load(): Session | null {
  try {
    const raw = localStorage.getItem(KEY)
    return raw ? (JSON.parse(raw) as Session) : null
  } catch {
    return null
  }
}

export function currentToken(): string | null {
  return load()?.token ?? null
}

type AuthValue = {
  session: Session | null
  login: (email: string, password: string) => Promise<void>
  logout: () => void
}

const AuthContext = createContext<AuthValue | null>(null)

export function AuthProvider({ children, initial = load() }: { children: ReactNode; initial?: Session | null }) {
  const [session, setSession] = useState<Session | null>(initial)

  const login = useCallback(async (email: string, password: string) => {
    const res = await fetch('/auth/login', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ email, password }),
    })
    if (!res.ok) throw new Error(res.status === 401 ? 'Wrong email or password.' : `Sign-in failed (${res.status}).`)
    const body = await res.json()
    const next: Session = { token: body.access_token, role: body.role }
    try {
      localStorage.setItem(KEY, JSON.stringify(next))
    } catch {
      /* private mode: session lasts for this tab only */
    }
    setSession(next)
  }, [])

  const logout = useCallback(() => {
    try {
      localStorage.removeItem(KEY)
    } catch {
      /* ignore */
    }
    setSession(null)
  }, [])

  const value = useMemo(() => ({ session, login, logout }), [session, login, logout])
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthValue {
  const v = useContext(AuthContext)
  if (!v) throw new Error('useAuth outside AuthProvider')
  return v
}
