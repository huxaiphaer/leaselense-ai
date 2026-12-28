import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { api } from '@/lib/api'
import type { ChatResponse, Finding } from '@/lib/types'
import { AnswerCard } from '@/pages/assistant'
import { ReviewControls } from '@/pages/risks'
import { renderWithProviders } from './utils'

const base: ChatResponse = {
  answer: 'Your base rent is €2,700.00 [S1].',
  citations: [{ id: 'S1', document_id: 'd1', document: '02_Nachtrag.pdf', page: 1, quote: 'auf 2.700,00 €' }],
  insufficient_evidence: false,
  basis: 'contractual_fact',
  mode: 'deterministic',
  disclaimer: 'Not legal advice.',
  usage: {},
}

describe('assistant answers', () => {
  it('shows basis, citations list and disclaimer', () => {
    renderWithProviders(<AnswerCard response={base} onCite={() => {}} />)
    expect(screen.getByText('Contractual fact')).toBeInTheDocument()
    expect(screen.getByTestId('citation-item')).toHaveTextContent('p. 1')
    expect(screen.getByText('Not legal advice.')).toBeInTheDocument()
  })

  it('shows the amber insufficient-evidence state instead of an answer', () => {
    renderWithProviders(<AnswerCard response={{ ...base, insufficient_evidence: true, citations: [], answer: 'I could not find enough evidence.' }} onCite={() => {}} />)
    expect(screen.getByTestId('insufficient-evidence')).toHaveTextContent('Insufficient evidence')
    expect(screen.queryByTestId('citation-item')).toBeNull()
  })
})

describe('human review', () => {
  it('sends approve with the note, then refetches', async () => {
    const spy = vi.spyOn(api, 'review').mockResolvedValue({} as Finding)
    const onDone = vi.fn()
    renderWithProviders(<ReviewControls finding={{ id: 'f1' } as Finding} onDone={onDone} />)
    await userEvent.type(screen.getByLabelText('Note (optional)'), 'Checked with landlord')
    await userEvent.click(screen.getByRole('button', { name: /Approve/ }))
    expect(spy).toHaveBeenCalledWith('f1', 'approve', 'Checked with landlord')
    await waitFor(() => expect(onDone).toHaveBeenCalled())
  })
})
