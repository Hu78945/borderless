import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { Client, Provider, cacheExchange, fetchExchange } from 'urql'
import App from './App'
import { AuthProvider, currentToken } from './auth'
import './index.css'

const client = new Client({
  url: '/graphql',
  exchanges: [cacheExchange, fetchExchange],
  fetchOptions: (): RequestInit => {
    const token = currentToken()
    return { headers: token ? { authorization: `Bearer ${token}` } : {} }
  },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AuthProvider>
      <Provider value={client}>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </Provider>
    </AuthProvider>
  </StrictMode>,
)
