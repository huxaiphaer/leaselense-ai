import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { CitedText, splitCitations } from '@/components/cited-text'
import type { Citation } from '@/lib/types'
import { renderWithProviders } from './utils'

const citations: Citation[] = [
  { id: 'S1', document_id: 'amend', document: '02_Nachtrag_1_Mieterhoehung.pdf', page: 1, quote: 'Die monatliche Grundmiete erhöht sich von 2.500,00 € auf 2.700,00 €.' },
  { id: 'S2', document_id: 'inv', document: '03_Rechnung_Februar_2027.pdf', page: 1, quote: 'Grundmiete Februar 2027 2.800,00 €' },
]

describe('citation rendering', () => {
  it('splits [S1] markers out of the answer text', () => {
    expect(splitCitations('Rent is €2,700.00 [S1][S2].')).toEqual([
      { type: 'text', value: 'Rent is €2,700.00 ' },
      { type: 'cite', value: 'S1' },
      { type: 'cite', value: 'S2' },
      { type: 'text', value: '.' },
    ])
  })

  it('renders markers as clickable chips that report the citation', async () => {
    const onCite = vi.fn()
    renderWithProviders(<p data-testid="a"><CitedText text="Possibly yes. [S1][S2]" citations={citations} onCite={onCite} /></p>)
    expect(screen.getByTestId('a')).toHaveTextContent('Possibly yes.')
    expect(screen.getByTestId('a').textContent).not.toContain('[S1]')
    const chips = screen.getAllByTestId('citation-chip')
    expect(chips.map((c) => c.textContent)).toEqual(['1', '2'])
    expect(chips[1]).toHaveAccessibleName('Source 2: 03_Rechnung_Februar_2027.pdf, page 1')
    await userEvent.click(chips[1])
    expect(onCite).toHaveBeenCalledWith(citations[1])
  })

  it('does not render a chip for a marker without a citation', () => {
    renderWithProviders(<CitedText text="Hmm [S9]" citations={citations} />)
    expect(screen.queryByTestId('citation-chip')).toBeNull()
  })
})
