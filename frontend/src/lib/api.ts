import type {
  AnalyzeResponse,
  ChatResponse,
  ContractDetail,
  ContractSummary,
  Dashboard,
  DocumentDetail,
  DocumentOut,
  Finding,
  FinancialAnalysis,
  Report,
} from './types'

export const API_BASE: string = import.meta.env.VITE_API_BASE ?? '/api/v1'
export const DEFAULT_API_KEY: string = import.meta.env.VITE_API_KEY || 'demo-berlin-coffee-key'
const STORAGE_KEY = 'leaselens.apiKey'

export function getApiKey(): string {
  try {
    return localStorage.getItem(STORAGE_KEY) || DEFAULT_API_KEY
  } catch {
    return DEFAULT_API_KEY
  }
}

export function setApiKey(key: string | null) {
  try {
    if (key && key.trim()) localStorage.setItem(STORAGE_KEY, key.trim())
    else localStorage.removeItem(STORAGE_KEY)
  } catch {
    /* storage unavailable */
  }
  window.dispatchEvent(new Event('leaselens:apikey'))
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

/** Turns FastAPI error bodies ({detail: string | [{msg}]}) into one readable sentence. */
export function errorMessage(status: number, body: unknown): string {
  if (body && typeof body === 'object' && 'detail' in body) {
    const detail = (body as { detail: unknown }).detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail)) {
      const msgs = detail
        .map((d) => (d && typeof d === 'object' && 'msg' in d ? String((d as { msg: unknown }).msg) : null))
        .filter(Boolean)
      if (msgs.length) return msgs.join('; ')
    }
  }
  if (status === 401) return 'The API key was rejected. Check it in Settings.'
  if (status === 404) return 'Not found.'
  if (status === 413) return 'The file is too large.'
  if (status >= 500) return 'The server had a problem. Please try again in a moment.'
  return `Request failed (HTTP ${status}).`
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  headers.set('X-API-Key', getApiKey())
  if (init.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  let res: Response
  try {
    res = await fetch(`${API_BASE}${path}`, { ...init, headers })
  } catch {
    throw new ApiError(0, 'Cannot reach the LeaseLens API. Is the backend running?')
  }
  if (!res.ok) {
    let body: unknown = null
    try {
      body = await res.json()
    } catch {
      /* non-JSON error */
    }
    throw new ApiError(res.status, errorMessage(res.status, body))
  }
  if (res.status === 204) return undefined as T
  const type = res.headers.get('content-type') ?? ''
  if (type.includes('application/json')) return (await res.json()) as T
  return (await res.blob()) as T
}

const json = (body: unknown): RequestInit => ({ method: 'POST', body: JSON.stringify(body) })

export const api = {
  dashboard: () => request<Dashboard>('/dashboard'),
  contracts: () => request<ContractSummary[]>('/contracts'),
  contract: (id: string) => request<ContractDetail>(`/contracts/${id}`),
  risks: (id: string) => request<Finding[]>(`/contracts/${id}/risks`),
  financial: (id: string) => request<FinancialAnalysis>(`/contracts/${id}/financial-analysis`),
  report: (id: string) => request<Report>(`/contracts/${id}/report`),
  chat: (id: string, question: string) => request<ChatResponse>(`/contracts/${id}/chat`, json({ question })),
  documents: (contractId?: string) =>
    request<DocumentOut[]>(`/documents${contractId ? `?contract_id=${encodeURIComponent(contractId)}` : ''}`),
  document: (id: string) => request<DocumentDetail>(`/documents/${id}`),
  documentFile: (id: string) => request<Blob>(`/documents/${id}/file`),
  analyze: (id: string) => request<AnalyzeResponse>(`/documents/${id}/analyze`, { method: 'POST' }),
  upload: (file: File, opts: { contractId?: string; analyze?: boolean } = {}) => {
    const form = new FormData()
    form.append('file', file)
    if (opts.contractId) form.append('contract_id', opts.contractId)
    form.append('analyze', String(opts.analyze ?? true))
    return request<DocumentOut>('/documents/upload', { method: 'POST', body: form })
  },
  review: (findingId: string, decision: 'approve' | 'reject', note?: string) =>
    request<Finding>(`/findings/${findingId}/review`, json({ decision, note: note?.trim() || null })),
  loadDemo: () => request<unknown>('/demo/load', { method: 'POST' }),
  health: () =>
    fetch('/health')
      .then((r) => r.json() as Promise<{ status: string; llm_enabled: boolean; model: string | null }>)
      .catch(() => null),
}
