import { useDeferredValue, useId, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from 'urql'
import { graphql } from '../gql'
import { CountriesQuery } from '../queries'
import s from './Directory.module.css'

const DirectoryQuery = graphql(`
  query Directory($first: Int!, $after: String, $filter: EmployeeFilter) {
    employees(first: $first, after: $after, filter: $filter) {
      totalCount
      pageInfo {
        hasNextPage
        endCursor
      }
      edges {
        node {
          id
          fullName
          jobTitle
          email
          country {
            code
            name
          }
        }
      }
    }
  }
`)

const PAGE = 24

export default function Directory() {
  const [search, setSearch] = useState('')
  const [country, setCountry] = useState('')
  const deferredSearch = useDeferredValue(search.trim())
  const [{ data: countries }] = useQuery({ query: CountriesQuery })
  const filter = { search: deferredSearch || null, countryCode: country || null }
  const searchId = useId()
  const countryId = useId()

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Employee directory</h1>
          <p>People employed through borderless across countries.</p>
        </div>
      </div>
      <form className={s.filters} role="search" aria-label="Filter employees" onSubmit={(e) => e.preventDefault()}>
        <div className="field">
          <label htmlFor={searchId}>Search</label>
          <input id={searchId} type="search" placeholder="Name, title or email" value={search}
            onChange={(e) => setSearch(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor={countryId}>Country</label>
          <select id={countryId} value={country} onChange={(e) => setCountry(e.target.value)}>
            <option value="">All countries</option>
            {countries?.countries.map((c) => (
              <option key={c.code} value={c.code}>
                {c.name}
              </option>
            ))}
          </select>
        </div>
      </form>
      {/* Re-key on filter change so pagination restarts from the first page. */}
      <Pages key={JSON.stringify(filter)} filter={filter} />
    </div>
  )
}

type Filter = { search: string | null; countryCode: string | null }

function Pages({ filter }: { filter: Filter }) {
  const [cursors, setCursors] = useState<(string | null)[]>([null])
  return (
    <>
      <ul className={s.grid} aria-label="Employees">
        {cursors.map((after, i) => (
          <Page key={after ?? 'first'} after={after} filter={filter}
            onMore={i === cursors.length - 1 ? (c) => setCursors((cs) => [...cs, c]) : undefined} />
        ))}
      </ul>
    </>
  )
}

function Page({ after, filter, onMore }: { after: string | null; filter: Filter; onMore?: (cursor: string) => void }) {
  const [{ data, fetching, error }] = useQuery({ query: DirectoryQuery, variables: { first: PAGE, after, filter } })
  if (error) return <li className="alert alert-error" role="alert">Could not load employees: {error.message}</li>
  if (!data) return fetching ? <li className={s.loading} aria-busy="true">Loading…</li> : null
  const { edges, pageInfo, totalCount } = data.employees
  return (
    <>
      {after === null && (
        <li className={s.count} aria-live="polite">
          {totalCount === 0 ? 'No employees match these filters.' : `${totalCount} employees`}
        </li>
      )}
      {edges.map(({ node }) => (
        <li key={node.id} className={s.person}>
          <span className={s.avatar} aria-hidden="true">
            {node.fullName.split(' ').map((w) => w[0]).join('')}
          </span>
          <div className={s.meta}>
            <Link to={`/employees/${node.id}`} className={s.name}>
              {node.fullName}
            </Link>
            <span>{node.jobTitle}</span>
            <span className="muted">{node.country.name}</span>
          </div>
        </li>
      ))}
      {onMore && pageInfo.hasNextPage && pageInfo.endCursor && (
        <li className={s.more}>
          <button type="button" className="btn btn-ghost" onClick={() => onMore(pageInfo.endCursor!)}>
            Load more
          </button>
        </li>
      )}
    </>
  )
}
