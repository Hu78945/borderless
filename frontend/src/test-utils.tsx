import { render } from '@testing-library/react'
import type { DocumentNode, OperationDefinitionNode } from 'graphql'
import type { ReactElement } from 'react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { Provider, type Client } from 'urql'
import { vi } from 'vitest'
import { fromValue, never } from 'wonka'

type Handler = (variables: Record<string, unknown>) => unknown

/** A fake urql client: each operation name maps to a function returning that operation's `data`. */
export function mockClient(handlers: Record<string, Handler>) {
  const name = (q: DocumentNode) =>
    (q.definitions.find((d) => d.kind === 'OperationDefinition') as OperationDefinitionNode).name!.value
  const exec = vi.fn(({ query, variables }: { query: DocumentNode; variables: Record<string, unknown> }) => {
    const h = handlers[name(query)]
    return h ? fromValue({ data: h(variables ?? {}), stale: false, hasNext: false }) : never
  })
  const client = { executeQuery: exec, executeMutation: exec, executeSubscription: vi.fn(() => never) }
  return { client: client as unknown as Client, exec, calls: (op: string) => exec.mock.calls.filter(([o]) => name(o.query) === op).map(([o]) => o.variables) }
}

export function renderWith(ui: ReactElement, client: Client, { path = '/', route = '/' } = {}) {
  return render(
    <Provider value={client}>
      <MemoryRouter initialEntries={[route]}>
        <Routes>
          <Route path={path} element={ui} />
        </Routes>
      </MemoryRouter>
    </Provider>,
  )
}
