import { Link, useParams } from 'react-router-dom'
import { useQuery } from 'urql'
import { day, money, month } from '../format'
import { graphql } from '../gql'
import s from './EmployeeDetail.module.css'

const EmployeeQuery = graphql(`
  query Employee($id: ID!) {
    employee(id: $id) {
      id
      fullName
      email
      jobTitle
      startDate
      country {
        name
        currency
      }
      currentContract {
        annualSalary
        currency
      }
      contracts {
        id
        currency
        annualSalary
        startDate
        endDate
        isActive
      }
      payslips {
        id
        period
        currency
        gross
        employerTax
        incomeTax
        net
      }
      leaveRequests {
        id
        leaveType
        startDate
        endDate
        days
        status
      }
    }
  }
`)

export default function EmployeeDetail() {
  const { id = '' } = useParams()
  const [{ data, fetching, error }] = useQuery({ query: EmployeeQuery, variables: { id } })
  if (fetching && !data) return <p aria-busy="true">Loading…</p>
  const emp = data?.employee
  if (!emp) return <p className="alert alert-error" role="alert">{error && !data ? error.message : 'Employee not found.'}</p>
  // Private fields come back null (with a GraphQL error) unless the viewer is the admin or this employee.
  const isPrivate = emp.contracts === null

  return (
    <div className="stack">
      <p>
        <Link to="/employees">← Directory</Link>
      </p>
      <section className={`card ${s.hero}`} aria-labelledby="emp-name">
        <span className={s.avatar} aria-hidden="true">
          {emp.fullName.split(' ').map((w) => w[0]).join('')}
        </span>
        <div>
          <h1 id="emp-name">{emp.fullName}</h1>
          <p className="muted">
            {emp.jobTitle} · {emp.country.name} · since {day(emp.startDate)}
          </p>
          <p className="muted">{emp.email}</p>
        </div>
        {emp.currentContract && (
          <dl className={s.salary}>
            <dt>Annual salary</dt>
            <dd>{money(emp.currentContract.annualSalary, emp.currentContract.currency)}</dd>
          </dl>
        )}
      </section>

      {isPrivate ? (
        <p className="card muted">Contracts, payslips and leave are visible only to company admins and the employee.</p>
      ) : (
        <>
          <Section title="Contracts">
            <table>
              <thead>
                <tr>
                  <th scope="col">Start</th>
                  <th scope="col">End</th>
                  <th scope="col" className="num">Annual salary</th>
                  <th scope="col">Status</th>
                </tr>
              </thead>
              <tbody>
                {emp.contracts!.map((c) => (
                  <tr key={c.id}>
                    <td>{day(c.startDate)}</td>
                    <td>{c.endDate ? day(c.endDate) : '—'}</td>
                    <td className="num">{money(c.annualSalary, c.currency)}</td>
                    <td>
                      <span className={`badge ${c.isActive ? 'badge-approved' : ''}`}>{c.isActive ? 'active' : 'ended'}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Section>

          <Section title="Payslips">
            {emp.payslips!.length === 0 ? (
              <p className="muted">No payslips yet.</p>
            ) : (
              <table>
                <thead>
                  <tr>
                    <th scope="col">Period</th>
                    <th scope="col" className="num">Gross</th>
                    <th scope="col" className="num">Income tax</th>
                    <th scope="col" className="num">Net</th>
                    <th scope="col" className="num">Employer tax</th>
                  </tr>
                </thead>
                <tbody>
                  {emp.payslips!.map((p) => (
                    <tr key={p.id}>
                      <td>{month(p.period)}</td>
                      <td className="num">{money(p.gross, p.currency)}</td>
                      <td className="num">{money(p.incomeTax, p.currency)}</td>
                      <td className="num">
                        <strong>{money(p.net, p.currency)}</strong>
                      </td>
                      <td className="num">{money(p.employerTax, p.currency)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Section>

          <Section title="Leave">
            {emp.leaveRequests!.length === 0 ? (
              <p className="muted">No leave requests.</p>
            ) : (
              <table>
                <thead>
                  <tr>
                    <th scope="col">Type</th>
                    <th scope="col">Dates</th>
                    <th scope="col" className="num">Working days</th>
                    <th scope="col">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {emp.leaveRequests!.map((r) => (
                    <tr key={r.id}>
                      <td>{r.leaveType.toLowerCase()}</td>
                      <td>
                        {day(r.startDate)} – {day(r.endDate)}
                      </td>
                      <td className="num">{r.days}</td>
                      <td>
                        <span className={`badge badge-${r.status.toLowerCase()}`}>{r.status.toLowerCase()}</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Section>
        </>
      )}
    </div>
  )
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  const id = `sec-${title.toLowerCase()}`
  return (
    <section aria-labelledby={id}>
      <h2 id={id}>{title}</h2>
      <div className="table-wrap" role="region" aria-labelledby={id} tabIndex={0}>
        {children}
      </div>
    </section>
  )
}
