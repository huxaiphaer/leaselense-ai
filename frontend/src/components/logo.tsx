import { ScanSearch } from 'lucide-react'
import { cn } from '@/lib/utils'

export function Logo({ className, dark = false }: { className?: string; dark?: boolean }) {
  return (
    <div className={cn('flex items-center gap-2.5', className)}>
      <div className="flex size-8 items-center justify-center rounded-lg bg-gradient-to-br from-emerald-400 to-emerald-600 text-white shadow-sm shadow-emerald-900/30">
        <ScanSearch className="size-[18px]" strokeWidth={2.25} />
      </div>
      <div className="leading-none">
        <span className={cn('text-[15px] font-semibold tracking-tight', dark ? 'text-navy-900' : 'text-white')}>LeaseLens</span>
        <span className="ml-1 rounded bg-emerald-500/15 px-1 py-0.5 text-[10px] font-bold tracking-wide text-emerald-400">AI</span>
      </div>
    </div>
  )
}
