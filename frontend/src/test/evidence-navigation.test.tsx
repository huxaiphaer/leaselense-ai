import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route, Routes } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { EvidenceLink, evidenceHref } from '@/components/evidence'
import type { ContractDetail } from '@/lib/types'
import { renderWithProviders } from './utils'

// pdf.js cannot run in jsdom: replace the viewer with a probe that shows what it was asked to display.
vi.mock('@/components/pdf-viewer', () => ({
  PdfViewer: ({ docId, page, quote }: { docId: string; page: number; quote?: string | null }) => (
    <div data-testid="viewer">
      {docId}|{page}|{quote ?? ''}
    </div>
  ),
}))

const LEASE = 'lease-1'
const AMEND = 'amend-1'

const contract = {
  id: 'c1',
  title: 'Berlin Coffee GmbH',
  reference: 'BCG-2026-001',
  tenant_name: 'Berlin Coffee GmbH',
  landlord_name: 'Spree Immobilien',
  property_address: 'Torstraße 112, 10119 Berlin',
  review_status: 'clear',
  document_count: 2,
  monthly_total: '3050.00',
  potential_monthly_overpayment: '100.00',
  open_risks: 1,
  updated_at: '2026-12-28T00:00:00Z',
  terms: { static: {}, timeline: {} },
  financial: null,
  report: null,
  documents: [
    { id: LEASE, contract_id: 'c1', filename: '01_Mietvertrag.pdf', doc_type: 'lease_agreement', doc_type_confidence: 0.9, language: 'de', page_count: 3, size_bytes: 1, ocr_required: false, status: 'analyzed', progress: 100, progress_message: null, error: null, security_flags: [], created_at: '2026-01-01', analyzed_at: null },
    { id: AMEND, contract_id: 'c1', filename: '02_Nachtrag.pdf', doc_type: 'amendment', doc_type_confidence: 0.8, language: 'de', page_count: 1, size_bytes: 1, ocr_required: false, status: 'analyzed', progress: 100, progress_message: null, error: null, security_flags: [], created_at: '2026-01-02', analyzed_at: null },
  ],
  fields: {
    monthly_service_charges: { label: 'Monthly service charges', kind: 'money', value: '350.00', source_document_id: LEASE, source_document: '01_Mietvertrag.pdf', page: 2, quote: 'Nebenkostenvorauszahlung von 350,00 €.', validation_status: 'verified', reason: null, confidence: 1, method: 'llm+rules' },
  },
} satisfies ContractDetail

vi.mock('@/lib/api', async (orig) => {
  const mod = await orig<typeof import('@/lib/api')>()
  return { ...mod, api: { ...mod.api, contract: vi.fn(async () => contract), document: vi.fn(async () => ({ ...contract.documents[0], fields: {} })) } }
})

const { default: ContractDetailsPage } = await import('@/pages/contract-details')

function App() {
  return (
    <Routes>
      <Route path="/source" element={<EvidenceLink contractId="c1" evidence={{ document_id: AMEND, document: '02_Nachtrag.pdf', page: 1, quote: 'Die Grundmiete erhöht sich auf 2.700,00 €.' }} />} />
      <Route path="/contracts/:contractId" element={<ContractDetailsPage />} />
    </Routes>
  )
}

describe('evidence links', () => {
  beforeEach(() => vi.clearAllMocks())

  it('builds the viewer URL with doc, page and quote', () => {
    expect(evidenceHref('c1', { document_id: 'd9', page: 2, quote: 'a   b' })).toBe('/contracts/c1?doc=d9&page=2&q=a+b')
  })

  it('opens the contract viewer at the cited document and page with the quote highlighted', async () => {
    renderWithProviders(<App />, { route: '/source' })
    await userEvent.click(screen.getByTestId('evidence-link'))
    await waitFor(() => expect(screen.getByTestId('viewer')).toHaveTextContent(`${AMEND}|1|Die Grundmiete erhöht sich auf 2.700,00 €.`))
    expect(screen.getByTestId('quote-callout')).toHaveTextContent('Die Grundmiete erhöht sich auf 2.700,00 €.')
  })

  it('switches the viewer when a field source reference is clicked', async () => {
    renderWithProviders(<App />, { route: '/contracts/c1' })
    // Defaults to the lease agreement, page 1.
    await waitFor(() => expect(screen.getByTestId('viewer')).toHaveTextContent(`${LEASE}|1|`))
    await userEvent.click(screen.getByRole('button', { name: /Show source: 01_Mietvertrag.pdf, page 2/ }))
    expect(screen.getByTestId('viewer')).toHaveTextContent(`${LEASE}|2|Nebenkostenvorauszahlung von 350,00 €.`)
  })
})
