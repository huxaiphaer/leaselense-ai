import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import App from '@/App'
import { api, ApiError, UNAUTHORIZED_EVENT } from '@/lib/api'

const user = { email: 'ada@example.test', name: 'Ada', organisation: 'Acme' }
const signedOut = () => vi.spyOn(api, 'me').mockRejectedValue(new ApiError(401, 'Not signed in'))

afterEach(() => {
  vi.restoreAllMocks()
  window.history.pushState({}, '', '/')
})

it('asks for sign-in, loads nothing before it, and then opens the requested page', async () => {
  signedOut()
  const contracts = vi.spyOn(api, 'contracts').mockResolvedValue([])
  vi.spyOn(api, 'documents').mockResolvedValue([])
  const login = vi.spyOn(api, 'login').mockResolvedValue(user)
  window.history.pushState({}, '', '/documents')
  render(<App />)

  await userEvent.type(await screen.findByLabelText('Email'), user.email)
  expect(contracts).not.toHaveBeenCalled()
  await userEvent.type(screen.getByLabelText('Password'), 'secret')
  await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))

  expect(login).toHaveBeenCalledWith(user.email, 'secret')
  expect(await screen.findByRole('button', { name: 'Account' })).toBeInTheDocument()
  expect(window.location.pathname).toBe('/documents')

  // the session ends while the app is open
  window.dispatchEvent(new Event(UNAUTHORIZED_EVENT))
  expect(await screen.findByRole('button', { name: 'Sign in' })).toBeInTheDocument()
})

it('shows why sign-in failed and lets the user try again', async () => {
  signedOut()
  vi.spyOn(api, 'login').mockRejectedValue(new ApiError(401, 'E-mail or password is incorrect'))
  render(<App />)
  await userEvent.type(await screen.findByLabelText('Email'), user.email)
  await userEvent.type(screen.getByLabelText('Password'), 'wrong')
  await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('E-mail or password is incorrect')
  expect(screen.getByRole('button', { name: 'Sign in' })).toBeEnabled()
})

it('does not mistake an unreachable server for being signed out', async () => {
  vi.spyOn(api, 'me').mockRejectedValue(new ApiError(0, 'Cannot reach the LeaseLens API.'))
  render(<App />)
  expect(await screen.findByText('Cannot reach the LeaseLens API.')).toBeInTheDocument()
  expect(screen.queryByLabelText('Password')).toBeNull()
})
