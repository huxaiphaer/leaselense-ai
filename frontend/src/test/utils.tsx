import type { ReactElement } from 'react'
import { render } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { TooltipProvider } from '@/components/ui/tooltip'

export function renderWithProviders(ui: ReactElement, { route = '/' }: { route?: string } = {}) {
  return render(
    <TooltipProvider>
      <MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter>
    </TooltipProvider>,
  )
}
