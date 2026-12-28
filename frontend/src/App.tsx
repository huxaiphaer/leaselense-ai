import { lazy, Suspense } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router'
import { FileText } from 'lucide-react'
import { AuthProvider, useAuth } from '@/components/auth-context'
import { AppShell } from '@/components/app-shell'
import { ContractsProvider, useContracts } from '@/components/contracts-context'
import { LoadDemoButton } from '@/components/load-demo-button'
import { CardsSkeleton, EmptyState, ErrorState } from '@/components/states'
import { TooltipProvider } from '@/components/ui/tooltip'
import DocumentsPage from '@/pages/documents'
import FinancialPage from '@/pages/financial'
import AssistantPage from '@/pages/assistant'
import RisksPage from '@/pages/risks'
import ReportPage from '@/pages/report'
import LoginPage from '@/pages/login'

// Heavy pages (recharts, pdf.js) are split into their own chunks.
const DashboardPage = lazy(() => import('@/pages/dashboard'))
const ContractDetailsPage = lazy(() => import('@/pages/contract-details'))

function ContractIndex() {
  const { currentId, loading, error, reload, contracts } = useContracts()
  if (error) return <ErrorState error={error} onRetry={reload} />
  if (loading && !contracts) return <CardsSkeleton />
  if (currentId) return <Navigate to={`/contracts/${currentId}`} replace />
  return <NoContracts />
}

export function NoContracts() {
  return (
    <EmptyState
      icon={<FileText />}
      title="No contracts yet"
      description="Upload a lease agreement on the Documents page, or load the Berlin Coffee GmbH demo to explore LeaseLens AI."
      action={<LoadDemoButton />}
    />
  )
}

function AppRoutes() {
  return (
    <ContractsProvider>
      <Routes>
        <Route element={<AppShell />}>
          <Route index element={<Suspense fallback={<CardsSkeleton count={8} />}><DashboardPage /></Suspense>} />
          <Route path="documents" element={<DocumentsPage />} />
          <Route path="contracts" element={<ContractIndex />} />
          <Route path="contracts/:contractId" element={<Suspense fallback={<CardsSkeleton count={2} className="xl:grid-cols-2" />}><ContractDetailsPage /></Suspense>} />
          <Route path="contracts/:contractId/financial" element={<FinancialPage />} />
          <Route path="contracts/:contractId/assistant" element={<AssistantPage />} />
          <Route path="contracts/:contractId/risks" element={<RisksPage />} />
          <Route path="contracts/:contractId/report" element={<ReportPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </ContractsProvider>
  )
}

/** Signed-out visitors get the sign-in page at whatever URL they opened, so deep links survive. */
function Gate() {
  const { user, error, retry } = useAuth()
  if (user) return <AppRoutes />
  if (user === null) return <LoginPage />
  if (error) return <div className="mx-auto max-w-lg p-6 pt-24"><ErrorState error={error} onRetry={retry} /></div>
  return null
}

export default function App() {
  return (
    <TooltipProvider>
      <BrowserRouter>
        <AuthProvider>
          <Gate />
        </AuthProvider>
      </BrowserRouter>
    </TooltipProvider>
  )
}
