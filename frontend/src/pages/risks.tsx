import { useState, type ReactNode } from 'react'
import { useParams } from 'react-router'
import { CalendarClock, Check, CheckCircle2, Coins, FileWarning, Loader2, ShieldAlert, ShieldCheck, UserCheck, X } from 'lucide-react'
import { BasisBadge, SeverityBadge } from '@/components/badges'
import { EvidenceQuote } from '@/components/evidence'
import { BlockSkeleton, EmptyState, ErrorState, PageHeader } from '@/components/states'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Textarea } from '@/components/ui/textarea'
import { api } from '@/lib/api'
import { daysUntil, formatDate, formatMoney, formatNumber, humanize } from '@/lib/format'
import type { Finding, Severity } from '@/lib/types'
import { notifyDataChanged, useAsync } from '@/lib/useAsync'
import { cn } from '@/lib/utils'

const KIND_ICON: Record<string, typeof ShieldAlert> = { overpayment: Coins, risk: ShieldAlert, deadline: CalendarClock, missing_document: FileWarning }

function KindBadge({ kind }: { kind: string }) {
  const Icon = KIND_ICON[kind] ?? ShieldAlert
  return (
    <Badge variant="outline" className="text-slate-600">
      <Icon /> {humanize(kind)}
    </Badge>
  )
}

function StatusBadge({ f }: { f: Finding }) {
  if (f.status === 'approved') return <Badge variant="success"><Check /> Approved</Badge>
  if (f.status === 'rejected') return <Badge variant="secondary"><X /> Rejected</Badge>
  if (f.status === 'pending_review') return <Badge variant="warning"><UserCheck /> Needs review</Badge>
  return null
}

function FindingCard({ f, contractId, children }: { f: Finding; contractId: string; children?: ReactNode }) {
  const days = f.due_date ? daysUntil(f.due_date) : null
  return (
    <Card className={cn('p-5', f.status === 'rejected' && 'opacity-60')} data-testid="finding-card">
      <div className="flex flex-wrap items-center gap-2">
        <SeverityBadge severity={f.severity} />
        <KindBadge kind={f.kind} />
        <BasisBadge basis={f.basis} />
        <StatusBadge f={f} />
        {f.due_date && (
          <span className={cn('ml-auto inline-flex items-center gap-1 text-xs', days !== null && days >= 0 && days <= 90 ? 'font-semibold text-amber-700' : 'text-slate-500')}>
            <CalendarClock className="size-3.5" /> Due {formatDate(f.due_date)}
            {days !== null && days >= 0 && <span className="tabular text-slate-400">({formatNumber(days)} days)</span>}
          </span>
        )}
      </div>
      <h3 className="mt-3 font-semibold text-navy-900">{f.title}</h3>
      <p className="mt-1 text-sm leading-relaxed text-slate-600">{f.description}</p>
      {f.amount && (
        <p className="tabular mt-2 text-sm text-slate-700">
          Amount: <span className="font-semibold text-red-600">{formatMoney(f.amount)}</span>
          {f.annual_impact && <> · Annual impact: <span className="font-semibold text-red-600">{formatMoney(f.annual_impact)}</span></>}
        </p>
      )}
      {f.review_note && <p className="mt-2 rounded-md bg-slate-50 px-3 py-2 text-xs text-slate-600">Review note: {f.review_note}</p>}
      {f.evidence.length > 0 ? (
        <div className="mt-4 grid gap-2 lg:grid-cols-2">
          {f.evidence.map((e, i) => (
            <EvidenceQuote key={i} contractId={contractId} evidence={e} />
          ))}
        </div>
      ) : (
        <p className="mt-3 text-xs italic text-slate-400">No document evidence attached.</p>
      )}
      {children}
    </Card>
  )
}

export function ReviewControls({ finding, onDone }: { finding: Finding; onDone: () => void }) {
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState<'approve' | 'reject' | null>(null)
  const [error, setError] = useState<string>()
  const decide = async (decision: 'approve' | 'reject') => {
    setBusy(decision)
    setError(undefined)
    try {
      await api.review(finding.id, decision, note)
      onDone()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(null)
    }
  }
  return (
    <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50/50 p-3">
      <label className="mb-1.5 block text-xs font-medium text-amber-900" htmlFor={`note-${finding.id}`}>
        Note (optional)
      </label>
      <Textarea id={`note-${finding.id}`} value={note} onChange={(e) => setNote(e.target.value)} rows={2} maxLength={2000} placeholder="Why are you approving or rejecting this finding?" className="bg-white" />
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Button size="sm" onClick={() => decide('approve')} disabled={!!busy}>
          {busy === 'approve' ? <Loader2 className="animate-spin" /> : <Check />} Approve
        </Button>
        <Button size="sm" variant="outline" onClick={() => decide('reject')} disabled={!!busy} className="text-red-700 hover:bg-red-50 hover:text-red-800">
          {busy === 'reject' ? <Loader2 className="animate-spin" /> : <X />} Reject
        </Button>
        {error && <span role="alert" className="text-xs text-red-700">{error}</span>}
      </div>
    </div>
  )
}

const ORDER: Severity[] = ['high', 'medium', 'low']
const SEV_TITLE: Record<Severity, string> = { high: 'High severity', medium: 'Medium severity', low: 'Low severity' }

export default function RisksPage() {
  const { contractId = '' } = useParams()
  const { data, error, loading, reload } = useAsync(() => api.risks(contractId), [contractId])
  const header = <PageHeader title="Risk assessment" description="Overpayments, risky clauses and deadlines, each with its source. Items the AI is unsure about wait for your decision." />

  if (error && !data) return <>{header}<ErrorState error={error} onRetry={reload} /></>
  if (loading && !data) return <>{header}<div className="space-y-4"><BlockSkeleton /><BlockSkeleton /></div></>
  if (!data) return null

  const pending = data.filter((f) => f.status === 'pending_review')
  const rest = data.filter((f) => f.status !== 'pending_review')
  const counts = ORDER.map((s) => [s, rest.filter((f) => f.severity === s).length] as const)

  const afterReview = async () => {
    await reload()
    notifyDataChanged()
  }

  return (
    <>
      {header}

      <div className="mb-6 grid gap-3 sm:grid-cols-4">
        {counts.map(([s, n]) => (
          <a key={s} href={`#sev-${s}`} className="block">
            <Card className="flex items-center justify-between p-4 transition hover:border-slate-300">
              <SeverityBadge severity={s} />
              <span className="tabular text-2xl font-semibold text-navy-900">{n}</span>
            </Card>
          </a>
        ))}
        <a href="#review" className="block">
          <Card className={cn('flex items-center justify-between p-4 transition hover:border-slate-300', pending.length && 'border-amber-200 bg-amber-50/50')}>
            <span className="flex items-center gap-1.5 text-sm font-medium text-slate-600">
              <UserCheck className="size-4 text-amber-600" /> Needs review
            </span>
            <span className="tabular text-2xl font-semibold text-navy-900">{pending.length}</span>
          </Card>
        </a>
      </div>

      <section id="review" className="mb-8 scroll-mt-20">
        <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-navy-900">
          <UserCheck className="size-4 text-amber-600" /> Needs your review
          {pending.length > 0 && <Badge variant="warning">{pending.length}</Badge>}
        </h2>
        {pending.length === 0 ? (
          <Card className="flex items-center gap-3 border-emerald-200 bg-emerald-50/40 p-4 text-sm text-emerald-900">
            <ShieldCheck className="size-5 text-emerald-600" />
            Nothing is waiting for you. Every finding is backed by verified evidence.
          </Card>
        ) : (
          <div className="space-y-3">
            {pending.map((f) => (
              <FindingCard key={f.id} f={f} contractId={contractId}>
                <ReviewControls finding={f} onDone={afterReview} />
              </FindingCard>
            ))}
          </div>
        )}
      </section>

      {rest.length === 0 && pending.length === 0 && <EmptyState icon={<CheckCircle2 />} title="No findings" description="No risks, overpayments or deadlines were detected for this contract." />}

      {ORDER.map((s) => {
        const items = rest.filter((f) => f.severity === s)
        if (!items.length) return null
        return (
          <section key={s} id={`sev-${s}`} className="mb-8 scroll-mt-20">
            <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-navy-900">
              {SEV_TITLE[s]} <span className="tabular font-normal text-slate-400">({items.length})</span>
            </h2>
            <div className="space-y-3">
              {items.map((f) => (
                <FindingCard key={f.id} f={f} contractId={contractId} />
              ))}
            </div>
          </section>
        )
      })}
    </>
  )
}
