import { useState, type FormEvent } from 'react'
import { useAuth } from '../auth'
import s from './Login.module.css'

const DEMO = [
  { label: 'Company admin', email: 'admin@acme.example' },
  { label: 'Employee', email: 'employee1@acme.example' },
]

export default function Login() {
  const { login } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await login(email, password)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className={s.wrap}>
      <section className={`card ${s.card}`} aria-labelledby="login-title">
        <h1 id="login-title">Sign in to borderless</h1>
        <p className="hint">Demo Employer-of-Record console. All people and numbers are synthetic.</p>
        <form onSubmit={submit} className={s.form} noValidate>
          <div className="field">
            <label htmlFor="email">Email</label>
            <input id="email" type="email" autoComplete="username" required value={email}
              onChange={(e) => setEmail(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="password">Password</label>
            <input id="password" type="password" autoComplete="current-password" required value={password}
              onChange={(e) => setPassword(e.target.value)} />
          </div>
          {error && (
            <p role="alert" className="alert alert-error">
              {error}
            </p>
          )}
          <button className="btn" type="submit" disabled={busy}>
            {busy ? 'Signing in…' : 'Sign in'}
          </button>
        </form>
        <div className={s.demo}>
          <p className="hint">Demo accounts (password <code>demo-password</code>):</p>
          <div className={s.demoButtons}>
            {DEMO.map((d) => (
              <button key={d.email} type="button" className="btn btn-ghost"
                onClick={() => { setEmail(d.email); setPassword('demo-password') }}>
                Use {d.label.toLowerCase()}
              </button>
            ))}
          </div>
        </div>
      </section>
    </main>
  )
}
