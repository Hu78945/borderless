import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { mockClient, renderWith } from '../test-utils'
import { LeaveForm, RequestList } from './Leave'

async function fill(start: string, end: string) {
  await userEvent.type(screen.getByLabelText('First day'), start)
  await userEvent.type(screen.getByLabelText('Last day'), end)
  await userEvent.click(screen.getByRole('button', { name: 'Request leave' }))
}

describe('LeaveForm', () => {
  it('validates required dates locally without calling the API', async () => {
    const { client, calls } = mockClient({})
    renderWith(<LeaveForm />, client)
    await userEvent.click(screen.getByRole('button', { name: 'Request leave' }))
    expect(screen.getByText('Choose a start date.')).toBeInTheDocument()
    expect(screen.getByLabelText('First day')).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByLabelText('First day')).toHaveAccessibleDescription('Choose a start date.')
    expect(calls('SubmitLeave')).toHaveLength(0)
  })

  it('shows a server ValidationError on the field it names', async () => {
    const { client, calls } = mockClient({
      SubmitLeave: () => ({
        submitLeaveRequest: {
          __typename: 'ValidationError',
          message: 'the range contains no working days',
          fieldErrors: [{ field: 'endDate', message: 'the range contains no working days' }],
        },
      }),
    })
    renderWith(<LeaveForm />, client)
    await fill('2027-01-09', '2027-01-10')
    expect(await screen.findByLabelText('Last day')).toHaveAccessibleDescription('the range contains no working days')
    expect(calls('SubmitLeave')[0]).toEqual({
      input: { leaveType: 'ANNUAL', startDate: '2027-01-09', endDate: '2027-01-10', reason: '' },
    })
  })

  it('announces success and clears the form', async () => {
    const { client } = mockClient({
      SubmitLeave: () => ({
        submitLeaveRequest: { __typename: 'LeaveRequestSuccess', leaveRequest: { id: '7', days: 3, status: 'PENDING' } },
      }),
    })
    renderWith(<LeaveForm />, client)
    await fill('2027-01-04', '2027-01-06')
    expect(await screen.findByRole('status')).toHaveTextContent('3 working days, pending approval')
    expect(screen.getByLabelText('First day')).toHaveValue('')
  })
})

describe('RequestList (approval queue)', () => {
  const pending = {
    node: {
      id: '42', leaveType: 'ANNUAL', startDate: '2027-01-04', endDate: '2027-01-05', days: 2, reason: 'trip',
      status: 'PENDING', employee: { id: '3', fullName: 'Noor Patel', country: { name: 'India' } },
    },
  }

  it('approves a request and announces it', async () => {
    const { client, calls } = mockClient({
      LeaveList: () => ({ leaveRequests: { totalCount: 1, edges: [pending] } }),
      DecideLeave: () => ({ decideLeaveRequest: { __typename: 'LeaveRequestSuccess', leaveRequest: { id: '42', status: 'APPROVED' } } }),
    })
    renderWith(<RequestList status="PENDING" showEmployee />, client)
    const item = (await screen.findByRole('link', { name: 'Noor Patel' })).closest('li')!
    expect(within(item).getByText('2 working days', { exact: false })).toBeInTheDocument()
    await userEvent.click(within(item).getByRole('button', { name: 'Approve leave for Noor Patel' }))
    expect(calls('DecideLeave')).toEqual([{ id: '42', approve: true }])
    expect(await screen.findByRole('status')).toHaveTextContent('Approved leave for Noor Patel.')
  })

  it('shows no approve buttons on the employee view', async () => {
    const { client } = mockClient({ LeaveList: () => ({ leaveRequests: { totalCount: 1, edges: [pending] } }) })
    renderWith(<RequestList status={null} showEmployee={false} />, client)
    expect(await screen.findByText('pending')).toBeInTheDocument()
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })
})
