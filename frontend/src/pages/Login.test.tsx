import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AuthProvider } from '../auth'
import Login from './Login'

afterEach(() => vi.unstubAllGlobals())

describe('Login', () => {
  it('shows an alert on wrong credentials', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 401 })))
    render(<AuthProvider initial={null}><Login /></AuthProvider>)
    await userEvent.type(screen.getByLabelText('Email'), 'admin@acme.example')
    await userEvent.type(screen.getByLabelText('Password'), 'nope')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Wrong email or password.')
  })

  it('demo buttons fill the form', async () => {
    render(<AuthProvider initial={null}><Login /></AuthProvider>)
    await userEvent.click(screen.getByRole('button', { name: 'Use employee' }))
    expect(screen.getByLabelText('Email')).toHaveValue('employee1@acme.example')
  })
})
