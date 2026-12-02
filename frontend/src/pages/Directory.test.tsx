import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { mockClient, renderWith } from '../test-utils'
import Directory from './Directory'

const person = (id: number, fullName: string, country = { code: 'SG', name: 'Singapore' }) => ({
  node: { id: String(id), fullName, jobTitle: 'Engineer', email: `p${id}@x.example`, country },
})

function setup() {
  return mockClient({
    Countries: () => ({ countries: [{ code: 'SG', name: 'Singapore', currency: 'SGD' }, { code: 'JP', name: 'Japan', currency: 'JPY' }] }),
    Directory: ({ after, filter }) => {
      const f = filter as { search: string | null; countryCode: string | null }
      if (f.countryCode === 'JP')
        return { employees: { totalCount: 1, pageInfo: { hasNextPage: false, endCursor: 'c9' }, edges: [person(9, 'Aiko Ueda', { code: 'JP', name: 'Japan' })] } }
      if (after === 'c2')
        return { employees: { totalCount: 3, pageInfo: { hasNextPage: false, endCursor: 'c3' }, edges: [person(3, 'Chen Tan')] } }
      return { employees: { totalCount: 3, pageInfo: { hasNextPage: true, endCursor: 'c2' }, edges: [person(1, 'Ana Cruz'), person(2, 'Bea Lee')] } }
    },
  })
}

describe('Directory', () => {
  it('lists employees as links with a total count', async () => {
    const { client } = setup()
    renderWith(<Directory />, client)
    expect(await screen.findByText('3 employees')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Ana Cruz' })).toHaveAttribute('href', '/employees/1')
  })

  it('loads the next page with the end cursor', async () => {
    const { client, calls } = setup()
    renderWith(<Directory />, client)
    await userEvent.click(await screen.findByRole('button', { name: 'Load more' }))
    expect(await screen.findByRole('link', { name: 'Chen Tan' })).toBeInTheDocument()
    expect(calls('Directory').map((v) => v.after)).toEqual([null, 'c2'])
    expect(screen.queryByRole('button', { name: 'Load more' })).not.toBeInTheDocument()
    expect(screen.getAllByRole('link')).toHaveLength(3)
  })

  it('filters by country and restarts pagination', async () => {
    const { client, calls } = setup()
    renderWith(<Directory />, client)
    await userEvent.selectOptions(await screen.findByLabelText('Country'), 'JP')
    expect(await screen.findByRole('link', { name: 'Aiko Ueda' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Ana Cruz' })).not.toBeInTheDocument()
    expect(calls('Directory').at(-1)).toMatchObject({ after: null, filter: { countryCode: 'JP' } })
  })

  it('sends the search text as a filter', async () => {
    const { client, calls } = setup()
    renderWith(<Directory />, client)
    await userEvent.type(screen.getByRole('searchbox', { name: 'Search' }), 'bea')
    await screen.findByText('3 employees')
    expect(calls('Directory').at(-1)).toMatchObject({ filter: { search: 'bea' } })
  })
})
