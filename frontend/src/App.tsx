import { useEffect } from 'react'
import { NavLink, Navigate, Route, Routes } from 'react-router-dom'
import { useQuery } from 'urql'
import s from './App.module.css'
import { useAuth } from './auth'
import { graphql } from './gql'
import Directory from './pages/Directory'
import EmployeeDetail from './pages/EmployeeDetail'
import Leave from './pages/Leave'
import Login from './pages/Login'
import Payroll from './pages/Payroll'
import PayrollRunDetail from './pages/PayrollRunDetail'

const MeQuery = graphql(`
  query Me {
    me {
      role
      companyName
      employee {
        id
        fullName
      }
    }
  }
`)

export default function App() {
  const { session } = useAuth()
  if (!session) return <Login />
  return <Shell />
}

function Shell() {
  const { logout } = useAuth()
  const [{ data, error }] = useQuery({ query: MeQuery })
  const me = data?.me
  const isAdmin = me?.role === 'ADMIN'
  const expired = !!error?.graphQLErrors.some((e) => e.message === 'Sign in required.')
  useEffect(() => {
    if (expired) logout() // token expired or secret rotated: back to sign-in
  }, [expired, logout])
  return (
    <div className={s.shell}>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className={s.header}>
        <div className={s.brand}>
          <span className={s.logo} aria-hidden="true" />
          <span>borderless</span>
        </div>
        <nav aria-label="Main" className={s.nav}>
          <NavLink to="/employees" end>Directory</NavLink>
          {me?.employee && <NavLink to={`/employees/${me.employee.id}`}>My profile</NavLink>}
          <NavLink to="/leave">Leave</NavLink>
          {isAdmin && <NavLink to="/payroll">Payroll</NavLink>}
        </nav>
        <div className={s.account}>
          <span className={s.company}>
            {me ? `${me.employee?.fullName ?? 'Admin'} · ${me.companyName}` : ' '}
          </span>
          <button type="button" className="btn btn-ghost" onClick={logout}>
            Sign out
          </button>
        </div>
      </header>
      <main id="main" className={s.main} tabIndex={-1}>
        <Routes>
          <Route path="/" element={<Navigate to="/employees" replace />} />
          <Route path="/employees" element={<Directory />} />
          <Route path="/employees/:id" element={<EmployeeDetail />} />
          <Route path="/leave" element={<Leave isAdmin={isAdmin} />} />
          <Route path="/payroll" element={isAdmin ? <Payroll /> : <Navigate to="/employees" replace />} />
          <Route path="/payroll/:id" element={<PayrollRunDetail />} />
          <Route path="*" element={<p>Page not found.</p>} />
        </Routes>
      </main>
      <footer className={s.footer}>Demo with synthetic data. Tax rates are illustrative, not tax advice.</footer>
    </div>
  )
}
