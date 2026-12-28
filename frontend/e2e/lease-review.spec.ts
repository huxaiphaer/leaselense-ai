import { expect, test, type Page } from '@playwright/test'

const EMAIL = process.env.E2E_EMAIL ?? 'demo@leaselens.local'
const PASSWORD = process.env.E2E_PASSWORD ?? 'leaselens-demo'

async function signIn(page: Page, password = PASSWORD) {
  await page.getByLabel('Email').fill(EMAIL)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
}

test('the app is closed to visitors, opens the requested page after sign-in, and closes again', async ({ page }) => {
  await page.goto('/documents')
  await signIn(page, 'wrong-password')
  await expect(page.getByRole('alert')).toHaveText('E-mail or password is incorrect')

  await signIn(page)
  await expect(page.getByRole('heading', { name: 'Documents', level: 1 })).toBeVisible()
  await expect(page).toHaveURL(/\/documents$/)

  await page.getByRole('button', { name: 'Account' }).click()
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByLabel('Email')).toBeVisible()
  expect((await page.request.get('/api/v1/contracts')).status()).toBe(401)
})

test('three PDFs become a proven overpayment: dashboard, highlighted source, cited answer', async ({ page }) => {
  await page.goto('/')
  await signIn(page)
  await expect(page.getByRole('button', { name: 'Account' })).toBeVisible()
  // This wipes the account's documents: point the suite at a disposable stack only.
  expect((await page.request.post('/api/v1/demo/reset')).ok()).toBe(true)
  await page.reload()

  await test.step('analyse the lease, the amendment and the invoice', async () => {
    await page.getByRole('button', { name: /Load demo data/ }).first().click()
    await expect(page.getByText('You may be overpaying €100.00 per month')).toBeVisible({ timeout: 60_000 })
    await expect(page.getByText('€3,050.00').first()).toBeVisible()
  })

  await test.step('open the sentence in the PDF that proves a term', async () => {
    await page.getByRole('link', { name: 'Contract details' }).click()
    await page.getByRole('button', { name: /^Show source: .*Nachtrag.*, page 1$/ }).first().click()
    await expect(page.getByTestId('quote-callout')).toBeVisible()
    await expect(page.locator('mark.ll-hl').first()).toBeVisible()
  })

  await test.step('ask the assistant and get an answer with citations', async () => {
    await page.getByRole('link', { name: 'AI assistant' }).click()
    await page.getByLabel('Your question').fill('Am I being overcharged?')
    await page.getByRole('button', { name: 'Send' }).click()
    await expect(page.getByTestId('answer-text')).toContainText('100.00', { timeout: 45_000 })
    await expect(page.getByTestId('citation-item').first()).toBeVisible()
  })
})
