import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useQuery } from 'urql'
import { currentToken } from '../auth'
import { money, month } from '../format'
import { graphql } from '../gql'
import s from './Payroll.module.css'

const PayrollRunQuery = graphql(`
  query PayrollRun($id: ID!) {
    payrollRun(id: $id) {
      id
      period
      currency
      country {
        name
        employerTaxRate
        incomeTaxRate
      }
      totals {
        headcount
        gross
        employerTax
        incomeTax
        net
        employerCost
      }
      payslips {
        id
        gross
        employerTax
        incomeTax
        net
        employee {
          id
          fullName
          jobTitle
        }
      }
    }
  }
`)

const pct = (rate: string) => `${(Number(rate) * 100).toFixed(1)}%`

export default function PayrollRunDetail() {
  const { id = '' } = useParams()
  const [{ data, fetching, error }] = useQuery({ query: PayrollRunQuery, variables: { id } })
  const [csvError, setCsvError] = useState<string | null>(null)
  if (fetching && !data) return <p aria-busy="true">Loading…</p>
  const run = data?.payrollRun
  if (!run) return <p className="alert alert-error" role="alert">{error?.message ?? 'Payroll run not found.'}</p>
  const cur = run.currency
  const t = run.totals

  // The CSV endpoint is REST and needs the bearer token, so fetch it and hand the browser a blob.
  async function downloadCsv() {
    setCsvError(null)
    const res = await fetch(`/payroll-runs/${id}/payslips.csv`, {
      headers: { authorization: `Bearer ${currentToken() ?? ''}` },
    })
    if (!res.ok) return setCsvError(`Export failed (${res.status}).`)
    const url = URL.createObjectURL(await res.blob())
    const a = Object.assign(document.createElement('a'), { href: url, download: `payslips-${run!.period.slice(0, 7)}.csv` })
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="stack">
      <p>
        <Link to="/payroll">← Payroll</Link>
      </p>
      <div className="page-head">
        <div>
          <h1>
            {run.country.name} · {month(run.period)}
          </h1>
          <p>
            Employer tax {pct(run.country.employerTaxRate)}, income tax {pct(run.country.incomeTaxRate)} (illustrative)
          </p>
        </div>
        <button type="button" className="btn btn-ghost" onClick={downloadCsv}>
          Export CSV
        </button>
      </div>
      {csvError && <p className="alert alert-error" role="alert">{csvError}</p>}

      <dl className={s.stats}>
        <Stat label="Headcount" value={String(t.headcount)} />
        <Stat label="Gross pay" value={money(t.gross, cur)} />
        <Stat label="Income tax withheld" value={money(t.incomeTax, cur)} />
        <Stat label="Net pay" value={money(t.net, cur)} />
        <Stat label="Employer tax" value={money(t.employerTax, cur)} />
        <Stat label="Total employer cost" value={money(t.employerCost, cur)} emphasis />
      </dl>

      <section aria-labelledby="slips">
        <h2 id="slips">Payslips</h2>
        <div className="table-wrap" role="region" aria-labelledby="slips" tabIndex={0}>
          <table>
            <thead>
              <tr>
                <th scope="col">Employee</th>
                <th scope="col" className="num">Gross</th>
                <th scope="col" className="num">Income tax</th>
                <th scope="col" className="num">Net</th>
                <th scope="col" className="num">Employer tax</th>
              </tr>
            </thead>
            <tbody>
              {run.payslips.map((p) => (
                <tr key={p.id}>
                  <td>
                    <Link to={`/employees/${p.employee.id}`}>{p.employee.fullName}</Link>
                    <span className="muted"> · {p.employee.jobTitle}</span>
                  </td>
                  <td className="num">{money(p.gross, cur)}</td>
                  <td className="num">{money(p.incomeTax, cur)}</td>
                  <td className="num">{money(p.net, cur)}</td>
                  <td className="num">{money(p.employerTax, cur)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}

function Stat({ label, value, emphasis }: { label: string; value: string; emphasis?: boolean }) {
  return (
    <div className={`${s.stat} ${emphasis ? s.emphasis : ''}`}>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  )
}
