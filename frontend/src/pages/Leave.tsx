import { useId, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery } from 'urql'
import { day } from '../format'
import { graphql } from '../gql'
import type { LeaveStatus, LeaveType } from '../gql/graphql'
import s from './Leave.module.css'

const LeaveListQuery = graphql(`
  query LeaveList($status: LeaveStatus, $first: Int!) {
    leaveRequests(status: $status, first: $first) {
      totalCount
      edges {
        node {
          id
          leaveType
          startDate
          endDate
          days
          reason
          status
          employee {
            id
            fullName
            country {
              name
            }
          }
        }
      }
    }
  }
`)

const SubmitLeaveMutation = graphql(`
  mutation SubmitLeave($input: LeaveRequestInput!) {
    submitLeaveRequest(input: $input) {
      __typename
      ... on LeaveRequestSuccess {
        leaveRequest {
          id
          days
          status
        }
      }
      ... on ValidationError {
        message
        fieldErrors {
          field
          message
        }
      }
      ... on NotAllowedError {
        message
      }
    }
  }
`)

const DecideLeaveMutation = graphql(`
  mutation DecideLeave($id: ID!, $approve: Boolean!) {
    decideLeaveRequest(id: $id, approve: $approve) {
      __typename
      ... on LeaveRequestSuccess {
        leaveRequest {
          id
          status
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

export default function Leave({ isAdmin }: { isAdmin: boolean }) {
  return isAdmin ? <ApprovalQueue /> : <MyLeave />
}

function MyLeave() {
  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Leave</h1>
          <p>Request time off. Your company admin approves it.</p>
        </div>
      </div>
      <div className={s.split}>
        <LeaveForm />
        <section aria-labelledby="mine">
          <h2 id="mine">My requests</h2>
          <RequestList status={null} showEmployee={false} />
        </section>
      </div>
    </div>
  )
}

type Errors = Partial<Record<'leaveType' | 'startDate' | 'endDate' | 'reason' | 'form', string>>

export function LeaveForm() {
  const [, submit] = useMutation(SubmitLeaveMutation)
  const [leaveType, setLeaveType] = useState<LeaveType>('ANNUAL')
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [reason, setReason] = useState('')
  const [errors, setErrors] = useState<Errors>({})
  const [done, setDone] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const id = useId()

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setDone(null)
    const local: Errors = {}
    if (!startDate) local.startDate = 'Choose a start date.'
    if (!endDate) local.endDate = 'Choose an end date.'
    if (startDate && endDate && endDate < startDate) local.endDate = 'End date must be on or after the start date.'
    setErrors(local)
    if (Object.keys(local).length) return
    setBusy(true)
    const res = await submit({ input: { leaveType, startDate, endDate, reason } })
    setBusy(false)
    const r = res.data?.submitLeaveRequest
    if (!r) return setErrors({ form: res.error?.message ?? 'Something went wrong.' })
    if (r.__typename === 'LeaveRequestSuccess') {
      setDone(`Request sent: ${r.leaveRequest.days} working day${r.leaveRequest.days === 1 ? '' : 's'}, pending approval.`)
      setStartDate('')
      setEndDate('')
      setReason('')
    } else if (r.__typename === 'ValidationError') {
      const next: Errors = {}
      for (const f of r.fieldErrors) next[(f.field in FIELD_LABELS ? f.field : 'form') as keyof Errors] = f.message
      if (!r.fieldErrors.length) next.form = r.message
      setErrors(next)
    } else {
      setErrors({ form: r.message })
    }
  }

  const field = (name: keyof Errors) => ({
    id: `${id}-${name}`,
    'aria-invalid': errors[name] ? true : undefined,
    'aria-describedby': errors[name] ? `${id}-${name}-err` : undefined,
  })
  const err = (name: keyof Errors) =>
    errors[name] && (
      <p id={`${id}-${name}-err`} className="field-error">
        {errors[name]}
      </p>
    )

  return (
    <form className={`card ${s.form}`} onSubmit={onSubmit} noValidate aria-labelledby={`${id}-title`}>
      <h2 id={`${id}-title`}>New request</h2>
      <div className="field">
        <label htmlFor={`${id}-leaveType`}>Type</label>
        <select {...field('leaveType')} value={leaveType} onChange={(e) => setLeaveType(e.target.value as LeaveType)}>
          <option value="ANNUAL">Annual (counts against allowance)</option>
          <option value="SICK">Sick</option>
          <option value="UNPAID">Unpaid</option>
        </select>
      </div>
      <div className={s.dates}>
        <div className="field">
          <label htmlFor={`${id}-startDate`}>First day</label>
          <input type="date" {...field('startDate')} value={startDate} onChange={(e) => setStartDate(e.target.value)} />
          {err('startDate')}
        </div>
        <div className="field">
          <label htmlFor={`${id}-endDate`}>Last day</label>
          <input type="date" {...field('endDate')} value={endDate} min={startDate || undefined}
            onChange={(e) => setEndDate(e.target.value)} />
          {err('endDate')}
        </div>
      </div>
      <div className="field">
        <label htmlFor={`${id}-reason`}>
          Note <span className="muted">(optional)</span>
        </label>
        <textarea {...field('reason')} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
        {err('reason')}
      </div>
      {errors.form && (
        <p role="alert" className="alert alert-error">
          {errors.form}
        </p>
      )}
      {done && (
        <p role="status" className="alert alert-success">
          {done}
        </p>
      )}
      <button className="btn" type="submit" disabled={busy}>
        {busy ? 'Sending…' : 'Request leave'}
      </button>
    </form>
  )
}

const FIELD_LABELS = { leaveType: 1, startDate: 1, endDate: 1, reason: 1 }

const TABS: { label: string; status: LeaveStatus | null }[] = [
  { label: 'Pending', status: 'PENDING' },
  { label: 'Approved', status: 'APPROVED' },
  { label: 'Rejected', status: 'REJECTED' },
  { label: 'All', status: null },
]

function ApprovalQueue() {
  const [tab, setTab] = useState(0)
  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Leave approvals</h1>
          <p>Requests from your company's employees.</p>
        </div>
      </div>
      <div className={s.tabs} role="group" aria-label="Filter by status">
        {TABS.map((t, i) => (
          <button key={t.label} type="button" aria-pressed={i === tab} className={s.tab} onClick={() => setTab(i)}>
            {t.label}
          </button>
        ))}
      </div>
      <RequestList status={TABS[tab].status} showEmployee />
    </div>
  )
}

export function RequestList({ status, showEmployee }: { status: LeaveStatus | null; showEmployee: boolean }) {
  const [{ data, fetching, error }, refetch] = useQuery({ query: LeaveListQuery, variables: { status, first: 50 } })
  const [{ fetching: deciding }, decide] = useMutation(DecideLeaveMutation)
  const [message, setMessage] = useState<string | null>(null)

  async function act(id: string, approve: boolean, name: string) {
    const res = await decide({ id, approve })
    const r = res.data?.decideLeaveRequest
    setMessage(
      r?.__typename === 'LeaveRequestSuccess'
        ? `${approve ? 'Approved' : 'Rejected'} leave for ${name}.`
        : (r && 'message' in r ? r.message : res.error?.message) ?? 'Something went wrong.',
    )
    refetch({ requestPolicy: 'network-only' })
  }

  if (error) return <p className="alert alert-error" role="alert">{error.message}</p>
  if (!data) return fetching ? <p aria-busy="true">Loading…</p> : null
  const rows = data.leaveRequests.edges
  return (
    <div className="stack">
      <p className="hint" role="status">
        {message}
      </p>
      {rows.length === 0 ? (
        <p className="card muted">Nothing here.</p>
      ) : (
        <ul className={s.list}>
          {rows.map(({ node: r }) => (
            <li key={r.id} className={s.item}>
              <div>
                {showEmployee && (
                  <p className={s.who}>
                    <Link to={`/employees/${r.employee.id}`}>{r.employee.fullName}</Link>
                    <span className="muted"> · {r.employee.country.name}</span>
                  </p>
                )}
                <p className={s.when}>
                  {day(r.startDate)} – {day(r.endDate)} · {r.days} working day{r.days === 1 ? '' : 's'} ·{' '}
                  {r.leaveType.toLowerCase()}
                </p>
                {r.reason && <p className="hint">{r.reason}</p>}
              </div>
              <div className={s.actions}>
                <span className={`badge badge-${r.status.toLowerCase()}`}>{r.status.toLowerCase()}</span>
                {showEmployee && r.status === 'PENDING' && (
                  <>
                    <button type="button" className="btn" disabled={deciding}
                      onClick={() => act(r.id, true, r.employee.fullName)}
                      aria-label={`Approve leave for ${r.employee.fullName}`}>
                      Approve
                    </button>
                    <button type="button" className="btn btn-danger" disabled={deciding}
                      onClick={() => act(r.id, false, r.employee.fullName)}
                      aria-label={`Reject leave for ${r.employee.fullName}`}>
                      Reject
                    </button>
                  </>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
