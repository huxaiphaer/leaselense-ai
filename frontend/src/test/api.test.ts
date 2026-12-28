import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError, errorMessage, setApiKey } from '@/lib/api'

function mockFetch(status = 200, body: unknown = {}) {
  const fn = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } }))
  vi.stubGlobal('fetch', fn)
  return fn
}

afterEach(() => vi.unstubAllGlobals())

describe('API client', () => {
  it('sends the default X-API-Key on every request', async () => {
    const fetch = mockFetch(200, [])
    await api.contracts()
    const [url, init] = fetch.mock.calls[0]
    expect(url).toBe('/api/v1/contracts')
    expect(new Headers(init?.headers).get('X-API-Key')).toBe('demo-berlin-coffee-key')
  })

  it('uses the key saved in Settings (localStorage)', async () => {
    setApiKey('my-own-key')
    const fetch = mockFetch(200, {})
    await api.dashboard()
    expect(new Headers(fetch.mock.calls[0][1]?.headers).get('X-API-Key')).toBe('my-own-key')
  })

  it('posts chat questions as JSON', async () => {
    const fetch = mockFetch(200, { answer: 'x', citations: [] })
    await api.chat('c1', 'Am I being overcharged?')
    const [url, init] = fetch.mock.calls[0]
    expect(url).toBe('/api/v1/contracts/c1/chat')
    expect(init?.method).toBe('POST')
    expect(new Headers(init?.headers).get('Content-Type')).toBe('application/json')
    expect(JSON.parse(String(init?.body))).toEqual({ question: 'Am I being overcharged?' })
  })

  it('uploads multipart form data with the key but without forcing a JSON content type', async () => {
    const fetch = mockFetch(201, { id: 'd1' })
    await api.upload(new File(['%PDF'], 'lease.pdf', { type: 'application/pdf' }), { contractId: 'c1' })
    const init = fetch.mock.calls[0][1]!
    const body = init.body as FormData
    expect(body.get('contract_id')).toBe('c1')
    expect(body.get('analyze')).toBe('true')
    expect(new Headers(init.headers).get('Content-Type')).toBeNull()
    expect(new Headers(init.headers).get('X-API-Key')).toBe('demo-berlin-coffee-key')
  })

  it('surfaces the 422 detail text from FastAPI', async () => {
    mockFetch(422, { detail: 'Only PDF files are supported.' })
    await expect(api.upload(new File(['x'], 'a.pdf'))).rejects.toEqual(new ApiError(422, 'Only PDF files are supported.'))
  })

  it('joins validation error lists into one message', () => {
    expect(errorMessage(422, { detail: [{ msg: 'field required' }, { msg: 'bad uuid' }] })).toBe('field required; bad uuid')
    expect(errorMessage(401, null)).toMatch(/API key/)
  })
})
