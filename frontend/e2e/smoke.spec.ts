import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'

async function signIn(page: Page, email: string) {
  await page.goto('/')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill('demo-password')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('navigation', { name: 'Main' })).toBeVisible()
}

/** WCAG 2.1 A/AA rules from axe-core, in both colour schemes. */
async function expectNoA11yViolations(page: Page, label: string) {
  for (const colorScheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: 'reduce' }) // no mid-transition colours
    const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
    const summary = violations.map((v) => `${v.id}: ${v.help} -> ${v.nodes.slice(0, 3).map((n) => `${n.target.join(" ")} ${n.any[0]?.message ?? ""}`).join(" | ")}`)
    expect(summary, `${label} [${colorScheme}]`).toEqual([])
  }
}

function nextMonday(daysAhead: number): Date {
  const d = new Date()
  d.setDate(d.getDate() + daysAhead)
  d.setDate(d.getDate() + ((8 - d.getDay()) % 7))
  return d
}
const iso = (d: Date) => d.toISOString().slice(0, 10)

test('sign-in page is accessible', async ({ page }) => {
  await page.goto('/')
  await expectNoA11yViolations(page, 'login')
})

test('admin: directory, filters, employee detail, payroll run', async ({ page }) => {
  await signIn(page, 'admin@acme.example')
  await expect(page.getByText('240 employees')).toBeVisible()
  await expectNoA11yViolations(page, 'directory')

  await page.getByLabel('Country').selectOption('JP')
  await expect(page.getByText(/^\d+ employees$/)).not.toHaveText('240 employees')

  await page.getByRole('list', { name: 'Employees' }).getByRole('link').first().click()
  await expect(page.getByRole('heading', { name: 'Payslips' })).toBeVisible()
  await expectNoA11yViolations(page, 'employee detail')

  await page.getByRole('link', { name: 'Payroll', exact: true }).click()
  await expectNoA11yViolations(page, 'payroll')
  await page.getByRole('region', { name: 'Runs' }).getByRole('link').first().click()
  await expect(page.getByText('Total employer cost')).toBeVisible()
  await expectNoA11yViolations(page, 'payroll run')
  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Export CSV' }).click()
  expect((await download).suggestedFilename()).toMatch(/^payslips-\d{4}-\d{2}\.csv$/)
})

test('leave: employee requests, admin approves', async ({ browser }) => {
  const mon = nextMonday(90 + 7 * Math.floor(Math.random() * 300)) // re-runnable without a re-seed
  const wed = new Date(mon)
  wed.setDate(mon.getDate() + 2)

  const note = `e2e smoke ${Date.now()}`
  const emp = await (await browser.newContext()).newPage()
  await signIn(emp, 'employee2@acme.example')
  await emp.getByRole('link', { name: 'Leave' }).click()
  await expectNoA11yViolations(emp, 'leave form')
  await emp.getByLabel('Type').selectOption('UNPAID')
  await emp.getByLabel('First day').fill(iso(mon))
  await emp.getByLabel('Last day').fill(iso(wed))
  await emp.getByLabel('Note').fill(note)
  await emp.getByRole('button', { name: 'Request leave' }).click()
  await expect(emp.getByRole('status').filter({ hasText: 'pending approval' })).toContainText('3 working days')

  const admin = await (await browser.newContext()).newPage()
  await signIn(admin, 'admin@acme.example')
  await admin.getByRole('link', { name: 'Leave' }).click()
  await expectNoA11yViolations(admin, 'approval queue')
  const item = admin.getByRole('listitem').filter({ hasText: note })
  await item.getByRole('button', { name: /^Approve leave for/ }).click()
  await expect(admin.getByRole('status').filter({ hasText: 'Approved leave for' })).toBeVisible()
  await expect(item).toHaveCount(0) // gone from the pending tab
})
