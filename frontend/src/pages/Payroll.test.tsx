import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { mockClient, renderWith } from '../test-utils'
import EmployeeDetail from './EmployeeDetail'
import { RunPayrollForm } from './Payroll'
import PayrollRunDetail from './PayrollRunDetail'

describe('PayrollRunDetail', () => {
  it('shows formatted totals and one row per payslip', async () => {
    const { client, calls } = mockClient({
      PayrollRun: () => ({
        payrollRun: {
          id: '5', period: '2026-10-01', currency: 'SGD',
          country: { name: 'Singapore', employerTaxRate: '0.1700', incomeTaxRate: '0.1000' },
          totals: { headcount: 2, gross: '20000.00', employerTax: '3400.00', incomeTax: '2000.00', net: '18000.00', employerCost: '23400.00' },
          payslips: [
            { id: '1', gross: '12000.00', employerTax: '2040.00', incomeTax: '1200.00', net: '10800.00', employee: { id: '1', fullName: 'Ana Cruz', jobTitle: 'Engineer' } },
            { id: '2', gross: '8000.00', employerTax: '1360.00', incomeTax: '800.00', net: '7200.00', employee: { id: '2', fullName: 'Bea Lee', jobTitle: 'Designer' } },
          ],
        },
      }),
    })
    renderWith(<PayrollRunDetail />, client, { path: '/payroll/:id', route: '/payroll/5' })
    expect(await screen.findByRole('heading', { level: 1 })).toHaveTextContent('Singapore · October 2026')
    expect(screen.getByText('Employer tax 17.0%, income tax 10.0% (illustrative)')).toBeInTheDocument()
    expect(screen.getByText('Total employer cost').nextSibling).toHaveTextContent('SGD 23,400.00')
    expect(screen.getAllByRole('row')).toHaveLength(3) // header + 2
    expect(calls('PayrollRun')).toEqual([{ id: '5' }])
  })
})

describe('RunPayrollForm', () => {
  const countries = () => ({ countries: [{ code: 'SG', name: 'Singapore', currency: 'SGD' }] })

  it('requires a country and month before calling the API', async () => {
    const { client, calls } = mockClient({ Countries: countries })
    renderWith(<RunPayrollForm onDone={() => {}} />, client)
    await userEvent.click(screen.getByRole('button', { name: 'Run payroll' }))
    expect(screen.getByRole('alert')).toHaveTextContent('Choose a country and a month.')
    expect(calls('RunPayroll')).toHaveLength(0)
  })

  it('sends the first of the month and surfaces a duplicate-run error', async () => {
    const onDone = vi.fn()
    const { client, calls } = mockClient({
      Countries: countries,
      RunPayroll: () => ({ runPayroll: { __typename: 'ValidationError', message: 'payroll for SG 2026-11 has already been run' } }),
    })
    renderWith(<RunPayrollForm onDone={onDone} />, client)
    await userEvent.selectOptions(await screen.findByLabelText('Country'), 'SG')
    await userEvent.type(screen.getByLabelText('Month'), '2026-11')
    await userEvent.click(screen.getByRole('button', { name: 'Run payroll' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('already been run')
    expect(calls('RunPayroll')).toEqual([{ countryCode: 'SG', period: '2026-11-01' }])
    expect(onDone).not.toHaveBeenCalled()
  })
})

describe('EmployeeDetail', () => {
  it('explains private fields instead of rendering empty tables', async () => {
    const { client } = mockClient({
      Employee: () => ({
        employee: {
          id: '5', fullName: 'Jae Lee', email: 'p5@x.example', jobTitle: 'Analyst', startDate: '2026-02-16',
          country: { name: 'Japan', currency: 'JPY' }, currentContract: null, contracts: null, payslips: null, leaveRequests: null,
        },
      }),
    })
    renderWith(<EmployeeDetail />, client, { path: '/employees/:id', route: '/employees/5' })
    expect(await screen.findByText(/visible only to company admins and the employee/)).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })
})
