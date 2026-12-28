import { FileText, Quote } from 'lucide-react'
import { Link } from 'react-router'
import { Tip } from '@/components/ui/tooltip'
import type { Evidence } from '@/lib/types'
import { cn } from '@/lib/utils'

/** URL of the split-screen viewer opened at a given document, page and supporting quote. */
export function evidenceHref(contractId: string, ev: Pick<Evidence, 'document_id' | 'page' | 'quote'>): string {
  const params = new URLSearchParams()
  if (ev.document_id) params.set('doc', ev.document_id)
  if (ev.page) params.set('page', String(ev.page))
  if (ev.quote) params.set('q', ev.quote.replace(/\s+/g, ' ').trim().slice(0, 600))
  const qs = params.toString()
  return `/contracts/${contractId}${qs ? `?${qs}` : ''}`
}

export function shortDocName(name: string | null | undefined): string {
  if (!name) return 'Document'
  return name.replace(/\.pdf$/i, '').replace(/^\d+_/, '').replace(/_/g, ' ')
}

/** Small "p. 2" chip that opens the viewer at the cited page. */
export function EvidenceLink({ contractId, evidence, showDoc = true, className }: { contractId: string; evidence: Evidence; showDoc?: boolean; className?: string }) {
  if (!evidence.document_id) return null
  return (
    <Tip content={evidence.quote ? <span className="italic">&ldquo;{truncate(evidence.quote, 220)}&rdquo;</span> : 'Open in the document viewer'}>
      <Link
        to={evidenceHref(contractId, evidence)}
        className={cn(
          'inline-flex max-w-full items-center gap-1 rounded-md border border-emerald-200 bg-emerald-50/70 px-1.5 py-0.5 text-xs font-medium text-emerald-800 transition hover:border-emerald-300 hover:bg-emerald-100',
          className,
        )}
        data-testid="evidence-link"
      >
        <FileText className="size-3 shrink-0" />
        {showDoc && <span className="truncate">{shortDocName(evidence.document)},</span>}
        <span className="tabular shrink-0">p. {evidence.page ?? '?'}</span>
      </Link>
    </Tip>
  )
}

/** Quoted source text with document + page link underneath. */
export function EvidenceQuote({ contractId, evidence, className }: { contractId: string; evidence: Evidence; className?: string }) {
  return (
    <figure className={cn('rounded-lg border border-slate-200 bg-slate-50/70 p-3', className)}>
      <blockquote className="flex gap-2 text-[13px] leading-relaxed text-slate-700">
        <Quote className="mt-0.5 size-3.5 shrink-0 text-slate-400" />
        <span lang="de">{evidence.quote.replace(/\s{2,}/g, '  ')}</span>
      </blockquote>
      <figcaption className="mt-2 flex items-center gap-2 pl-5.5">
        <EvidenceLink contractId={contractId} evidence={evidence} />
        {evidence.verified && <span className="text-xs text-emerald-700">Quote verified</span>}
      </figcaption>
    </figure>
  )
}

export function truncate(s: string, n: number): string {
  const t = s.replace(/\s+/g, ' ').trim()
  return t.length > n ? `${t.slice(0, n - 1)}…` : t
}
