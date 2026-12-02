import { useId, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery } from 'urql'
import { money, month } from '../format'
import { graphql } from '../gql'
import { CountriesQuery } from '../queries'
import s from './Payroll.module.css'

const PayrollRunsQuery = graphql(`
  query PayrollRuns($first: Int!) {
    payrollRuns(first: $first) {
      totalCount
      edges {
        node {
          id
          period
          currency
          country {
            code
            name
          }
          totals {
            headcount
            gross
            employerCost
            net
          }
        }
      }
    }
  }
`)

const RunPayrollMutation = graphql(`
  mutation RunPayroll($countryCode: String!, $period: Date!) {
    runPayroll(countryCode: $countryCode, period: $period) {
      __typename
      ... on RunPayrollSuccess {
        payrollRun {
          id
          period
          country {
            name
          }
          totals {
            headcount
          }
        }
      }
      ... on ValidationError {
        message
      }
      ... on NotAllowedError {
        message
      }
    }
  }
`)

export default function Payroll() {
  const [{ data, fetching, error }, refetch] = useQuery({ query: PayrollRunsQuery, variables: { first: 60 } })
  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Payroll</h1>
          <p>Monthly runs per country. Rates are illustrative flat rates.</p>
        </div>
      </div>
      <RunPayrollForm onDone={() => refetch({ requestPolicy: 'network-only' })} />
      <section aria-labelledby="runs">
        <h2 id="runs">Runs</h2>
        {error && <p className="alert alert-error" role="alert">{error.message}</p>}
        {!data && fetching && <p aria-busy="true">Loading…</p>}
        {data && (
          <div className="table-wrap" role="region" aria-labelledby="runs" tabIndex={0}>
            <table>
              <thead>
                <tr>
                  <th scope="col">Period</th>
                  <th scope="col">Country</th>
                  <th scope="col" className="num">Headcount</th>
                  <th scope="col" className="num">Gross</th>
                  <th scope="col" className="num">Net</th>
                  <th scope="col" className="num">Employer cost</th>
                </tr>
              </thead>
              <tbody>
                {data.payrollRuns.edges.map(({ node: r }) => (
                  <tr key={r.id}>
                    <td>
                      <Link to={`/payroll/${r.id}`}>{month(r.period)}</Link>
                    </td>
                    <td>{r.country.name}</td>
                    <td className="num">{r.totals.headcount}</td>
                    <td className="num">{money(r.totals.gross, r.currency)}</td>
                    <td className="num">{money(r.totals.net, r.currency)}</td>
                    <td className="num">{money(r.totals.employerCost, r.currency)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}

export function RunPayrollForm({ onDone }: { onDone: () => void }) {
  const [{ data: countries }] = useQuery({ query: CountriesQuery })
  const [{ fetching }, run] = useMutation(RunPayrollMutation)
  const [country, setCountry] = useState('')
  const [period, setPeriod] = useState('') // yyyy-mm from <input type="month">
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null)
  const id = useId()

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    if (!country || !period) return setResult({ ok: false, text: 'Choose a country and a month.' })
    const res = await run({ countryCode: country, period: `${period}-01` })
    const r = res.data?.runPayroll
    if (r?.__typename === 'RunPayrollSuccess') {
      const pr = r.payrollRun
      setResult({ ok: true, text: `Ran ${month(pr.period)} payroll for ${pr.country.name}: ${pr.totals.headcount} payslips.` })
      onDone()
    } else {
      setResult({ ok: false, text: (r && 'message' in r ? r.message : res.error?.message) ?? 'Something went wrong.' })
    }
  }

  return (
    <form className={`card ${s.form}`} onSubmit={onSubmit} noValidate aria-labelledby={`${id}-t`}>
      <h2 id={`${id}-t`} className={s.formTitle}>
        Run payroll
      </h2>
      <div className="field">
        <label htmlFor={`${id}-c`}>Country</label>
        <select id={`${id}-c`} value={country} onChange={(e) => setCountry(e.target.value)}>
          <option value="">Choose…</option>
          {countries?.countries.map((c) => (
            <option key={c.code} value={c.code}>
              {c.name} ({c.currency})
            </option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor={`${id}-p`}>Month</label>
        <input id={`${id}-p`} type="month" value={period} onChange={(e) => setPeriod(e.target.value)} />
      </div>
      <button className="btn" type="submit" disabled={fetching}>
        {fetching ? 'Running…' : 'Run payroll'}
      </button>
      {result && (
        <p role={result.ok ? 'status' : 'alert'} className={`alert ${result.ok ? 'alert-success' : 'alert-error'} ${s.result}`}>
          {result.text}
        </p>
      )}
    </form>
  )
}
