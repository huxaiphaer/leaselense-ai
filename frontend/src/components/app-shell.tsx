import { useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { Bot, ChevronsUpDown, FileText, FileUp, LayoutDashboard, Menu, Receipt, Scale, ShieldAlert, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Tip } from '@/components/ui/tooltip'
import { cn } from '@/lib/utils'
import { useContracts } from './contracts-context'
import { Logo } from './logo'
import { SettingsDialog } from './settings-dialog'

interface NavItem {
  label: string
  to: (contractId?: string) => string
  icon: typeof LayoutDashboard
  contract?: boolean
  end?: boolean
}

const NAV: NavItem[] = [
  { label: 'Dashboard', to: () => '/', icon: LayoutDashboard, end: true },
  { label: 'Documents', to: () => '/documents', icon: FileUp },
  { label: 'Contract details', to: (id) => (id ? `/contracts/${id}` : '/contracts'), icon: FileText, contract: true, end: true },
  { label: 'Financial analysis', to: (id) => (id ? `/contracts/${id}/financial` : '/contracts'), icon: Receipt, contract: true },
  { label: 'AI assistant', to: (id) => (id ? `/contracts/${id}/assistant` : '/contracts'), icon: Bot, contract: true },
  { label: 'Risk assessment', to: (id) => (id ? `/contracts/${id}/risks` : '/contracts'), icon: ShieldAlert, contract: true },
  { label: 'Reports', to: (id) => (id ? `/contracts/${id}/report` : '/contracts'), icon: Scale, contract: true },
]

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { currentId, current, contracts } = useContracts()
  const navigate = useNavigate()
  const location = useLocation()

  return (
    <div className="flex h-full flex-col bg-navy-900 text-slate-300">
      <div className="flex h-16 items-center px-5">
        <Logo />
      </div>

      {contracts && contracts.length > 0 && (
        <div className="px-3 pb-2">
          <label className="mb-1.5 block px-2 text-[11px] font-medium uppercase tracking-wider text-slate-500">Contract</label>
          <div className="relative">
            <select
              aria-label="Select contract"
              value={currentId ?? ''}
              onChange={(e) => {
                const id = e.target.value
                const rest = location.pathname.match(/^\/contracts\/[^/]+(\/[^/]+)?/)?.[1] ?? ''
                navigate(`/contracts/${id}${rest}`)
                onNavigate?.()
              }}
              className="h-auto w-full cursor-pointer appearance-none rounded-lg border border-white/10 bg-white/5 py-2 pl-3 pr-8 text-left text-sm text-white outline-none transition hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-emerald-500/50"
            >
              {contracts.map((c) => (
                <option key={c.id} value={c.id} className="text-navy-900">
                  {c.tenant_name ?? c.title}
                </option>
              ))}
            </select>
            <ChevronsUpDown className="pointer-events-none absolute right-2.5 top-1/2 size-4 -translate-y-1/2 text-slate-500" />
          </div>
          {current && (
            <p className="mt-1.5 truncate px-2 text-xs text-slate-500">
              {[current.reference, current.property_address].filter(Boolean).join(' · ')}
            </p>
          )}
        </div>
      )}

      <nav className="mt-3 flex-1 space-y-0.5 px-3" aria-label="Main">
        {NAV.map((item, i) => (
          <div key={item.label}>
            {i === 2 && <div className="mb-1.5 mt-4 px-2 text-[11px] font-medium uppercase tracking-wider text-slate-500">Analysis</div>}
            <NavLink
              to={item.to(currentId)}
              end={item.end}
              onClick={onNavigate}
              className={({ isActive }) =>
                cn(
                  'group flex items-center gap-3 rounded-lg px-2.5 py-2 text-sm font-medium transition',
                  isActive ? 'bg-white/10 text-white shadow-[inset_2px_0_0_0_#10b981]' : 'text-slate-400 hover:bg-white/5 hover:text-white',
                )
              }
            >
              {({ isActive }) => (
                <>
                  <item.icon className={cn('size-[18px]', isActive ? 'text-emerald-400' : 'text-slate-500 group-hover:text-slate-300')} />
                  {item.label}
                </>
              )}
            </NavLink>
          </div>
        ))}
      </nav>

      <div className="m-3 rounded-lg border border-white/10 bg-white/[0.03] p-3 text-xs leading-relaxed text-slate-400">
        <div className="mb-1 flex items-center gap-1.5 font-medium text-slate-200">
          <Scale className="size-3.5 text-emerald-400" /> Not legal advice
        </div>
        Automated analysis of your documents. Have a qualified adviser confirm AI interpretations before you act.
      </div>
    </div>
  )
}

export function AppShell() {
  const [open, setOpen] = useState(false)
  const location = useLocation()

  useEffect(() => {
    document.body.style.overflow = open ? 'hidden' : ''
  }, [open])

  useEffect(() => {
    window.scrollTo({ top: 0 })
  }, [location.pathname])

  return (
    <div className="min-h-dvh">
      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 lg:block print:hidden">
        <Sidebar />
      </aside>

      {/* Mobile drawer */}
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden print:hidden">
          <div className="absolute inset-0 bg-navy-950/50" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-72 shadow-2xl">
            <Sidebar onNavigate={() => setOpen(false)} />
            <button className="absolute right-3 top-4 rounded-md p-1.5 text-slate-400 hover:bg-white/10" onClick={() => setOpen(false)} aria-label="Close menu">
              <X className="size-5" />
            </button>
          </aside>
        </div>
      )}

      <div className="lg:pl-64 print:pl-0">
        <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-slate-200/80 bg-white/85 px-4 backdrop-blur sm:px-6 print:hidden">
          <Button variant="ghost" size="icon" className="lg:hidden" onClick={() => setOpen(true)} aria-label="Open menu">
            <Menu />
          </Button>
          <div className="lg:hidden">
            <Logo dark />
          </div>
          <div className="ml-auto flex items-center gap-2">
            <Tip content="LeaseLens AI analyses your documents automatically. It does not replace advice from a lawyer.">
              <span className="hidden cursor-help items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-1 text-xs font-medium text-amber-800 sm:inline-flex">
                <Scale className="size-3.5" /> Not legal advice
              </span>
            </Tip>
            <SettingsDialog />
          </div>
        </header>
        <main className="mx-auto w-full max-w-[1400px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8 print:max-w-none print:p-0">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
