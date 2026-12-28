import { useMemo, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { ArrowRight, CalendarRange, ChevronDown, FileText, History, Quote, Sparkles, X } from 'lucide-react'
import { BasisBadge, DocStatusBadge, DocTypeBadge, ValidationBadge } from '@/components/badges'
import { shortDocName } from '@/components/evidence'
import { PdfViewer } from '@/components/pdf-viewer'
import { BlockSkeleton, EmptyState, ErrorState, PageHeader } from '@/components/states'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { api } from '@/lib/api'
import { formatFieldValue, groupFields, resolveTimeline } from '@/lib/fields'
import { docTypeLabel, formatDate, formatMoney, formatPercent } from '@/lib/format'
import type { ContractDetail, ExtractedField, TimelineEntry } from '@/lib/types'
import { useAsync } from '@/lib/useAsync'
import { cn } from '@/lib/utils'

type Jump = (ev: { document_id?: string | null; page?: number | null; quote?: string | null }) => void

function SourceRef({ ev, onJump, active, showDoc }: { ev: { document_id?: string | null; document?: string | null; page: number | null; quote?: string | null }; onJump: Jump; active?: boolean; showDoc?: boolean }) {
  if (!ev.document_id || !ev.page) return null
  return (
    <button
      type="button"
      onClick={() => onJump(ev)}
      data-testid="source-ref"
      className={cn(
        'inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-md border px-1.5 py-0.5 text-xs font-medium transition',
        active ? 'border-emerald-600 bg-emerald-600 text-white' : 'border-emerald-200 bg-emerald-50 text-emerald-800 hover:border-emerald-300 hover:bg-emerald-100',
      )}
      aria-label={`Show source: ${ev.document ?? 'document'}, page ${ev.page}`}
    >
      <FileText className="size-3" />
      {showDoc && ev.document && <span className="max-w-[120px] truncate">{shortDocName(ev.document)},</span>}
      <span className="tabular">p. {ev.page}</span>
    </button>
  )
}

function FieldRow({
  fkey,
  field,
  onJump,
  activeQuote,
  supersededBy,
  leaseDocId,
}: {
  fkey: string
  field: ExtractedField
  onJump: Jump
  activeQuote: string | null
  supersededBy?: TimelineEntry | null
  leaseDocId?: string
}) {
  const [open, setOpen] = useState(false)
  const isClause = field.kind === 'clause'
  const verified = field.validation_status === 'verified' && field.value !== null
  const value = verified ? formatFieldValue(fkey, field.kind, field.value) : null
  const isActive = !!activeQuote && !!field.quote && norm(activeQuote) === norm(field.quote)
  const newer = supersededBy && supersededBy.evidence

  return (
    <div className={cn('group rounded-lg border px-3 py-2.5 transition', isActive ? 'border-emerald-300 bg-emerald-50/50 ring-1 ring-emerald-200' : 'border-transparent hover:border-slate-200 hover:bg-slate-50/60')} data-testid={`field-${fkey}`}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <p className="text-xs font-medium text-slate-500">{field.label}</p>
          {value === null ? (
            <p className="mt-0.5 text-sm italic text-slate-400">{field.validation_status === 'not_found' ? 'Not stated in the document' : 'No verified value'}</p>
          ) : isClause ? (
            <p className={cn('mt-0.5 text-sm leading-relaxed text-slate-800', !open && 'line-clamp-2')}>{value}</p>
          ) : newer ? (
            <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1">
              <span className="tabular text-sm text-slate-400 line-through decoration-slate-400">{value}</span>
              <Badge variant="secondary" className="text-[10px] uppercase tracking-wide">superseded</Badge>
              <ArrowRight className="size-3 text-slate-400" />
              <span className="tabular text-[15px] font-semibold text-navy-900">{formatFieldValue(fkey, field.kind, supersededBy.value)}</span>
              <span className="text-xs text-slate-500">from {formatDate(supersededBy.effective_from)}</span>
              <SourceRef ev={newer} onJump={onJump} showDoc active={!!activeQuote && norm(activeQuote) === norm(newer.quote)} />
            </div>
          ) : (
            <p className={cn('tabular mt-0.5 text-[15px] font-semibold text-navy-900', field.kind === 'text' && 'font-medium')}>{value}</p>
          )}
          {isClause && value && (
            <button className="mt-1 inline-flex cursor-pointer items-center gap-0.5 text-xs font-medium text-emerald-700 hover:underline" onClick={() => setOpen((o) => !o)}>
              {open ? 'Show less' : 'Show more'} <ChevronDown className={cn('size-3 transition', open && 'rotate-180')} />
            </button>
          )}
          {!verified && field.reason && <p className="mt-1 text-xs text-amber-700">{field.reason}</p>}
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1.5">
          <div className="flex items-center gap-1.5">
            {field.confidence != null && verified && <span className="tabular text-[11px] text-slate-400" title={`Method: ${field.method ?? 'n/a'}`}>{formatPercent(field.confidence)}</span>}
            <ValidationBadge status={field.validation_status} reason={field.reason} />
          </div>
          <SourceRef
            ev={{ document_id: field.source_document_id ?? leaseDocId, document: field.source_document, page: field.page, quote: field.quote }}
            onJump={onJump}
            active={isActive}
          />
        </div>
      </div>
    </div>
  )
}

const DOC_ORDER = ['lease_agreement', 'amendment', 'invoice', 'service_charge_statement']
function docRank(t: string | null) {
  const i = DOC_ORDER.indexOf(t ?? '')
  return i < 0 ? DOC_ORDER.length : i
}

function norm(s: string | null | undefined) {
  return (s ?? '').replace(/\s+/g, ' ').trim()
}

const TIMELINE_LABELS: Record<string, string> = {
  monthly_base_rent: 'Monthly base rent',
  monthly_service_charges: 'Monthly service charges',
  end_date: 'End date',
}

function TermsTimeline({ contract, onJump, refDate }: { contract: ContractDetail; onJump: Jump; refDate: string }) {
  const timeline = contract.terms?.timeline ?? {}
  const keys = Object.keys(timeline)
  if (!keys.length) return <p className="py-6 text-center text-sm text-slate-500">No dated terms found.</p>
  return (
    <div className="space-y-5">
      <p className="text-xs text-slate-500">
        Terms in force on <span className="font-medium text-slate-700">{formatDate(refDate)}</span> (date of the latest invoice). Amendments supersede the original lease from their effective date.
      </p>
      {keys.map((k) => {
        const kind = k.includes('date') ? 'date' : 'money'
        const r = resolveTimeline(timeline[k], refDate)
        const all = [...r.superseded, ...(r.current ? [r.current] : []), ...r.scheduled]
        return (
          <div key={k}>
            <h4 className="mb-2 text-sm font-semibold text-navy-900">{TIMELINE_LABELS[k] ?? k}</h4>
            <ol className="relative space-y-3 border-l-2 border-slate-200 pl-5">
              {all.map((e, i) => {
                const state = e === r.current ? 'current' : r.superseded.includes(e) ? 'superseded' : 'scheduled'
                return (
                  <li key={i} className="relative" data-testid={`timeline-${state}`}>
                    <span
                      className={cn('absolute -left-[27px] top-1.5 size-3 rounded-full ring-4 ring-white', {
                        'bg-emerald-500': state === 'current',
                        'bg-slate-300': state === 'superseded',
                        'border-2 border-sky-400 bg-white': state === 'scheduled',
                      })}
                    />
                    <div className="flex flex-wrap items-center gap-2">
                      <span className={cn('tabular text-[15px] font-semibold', state === 'superseded' ? 'text-slate-400 line-through' : 'text-navy-900')}>{formatFieldValue(k, kind, e.value)}</span>
                      {state === 'current' && <Badge variant="success">In force</Badge>}
                      {state === 'superseded' && <Badge variant="secondary">Superseded</Badge>}
                      {state === 'scheduled' && <Badge variant="info">Scheduled</Badge>}
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                      <span>From {formatDate(e.effective_from)}</span>
                      <span>·</span>
                      <span>{docTypeLabel(e.source)}</span>
                      {e.evidence && <SourceRef ev={e.evidence} onJump={onJump} />}
                      {e.effective_evidence && (
                        <span className="inline-flex items-center gap-1">
                          effective date <SourceRef ev={e.effective_evidence} onJump={onJump} />
                        </span>
                      )}
                    </div>
                  </li>
                )
              })}
            </ol>
          </div>
        )
      })}
    </div>
  )
}

function DocumentFields({ docId, onJump, activeQuote }: { docId: string; onJump: Jump; activeQuote: string | null }) {
  const { data, error, loading } = useAsync(() => api.document(docId), [docId])
  if (error) return <ErrorState error={error} />
  if (loading && !data) return <BlockSkeleton className="border-0 shadow-none" />
  if (!data) return null
  const entries = Object.entries(data.fields ?? {})
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2 rounded-lg bg-slate-50 p-3 text-sm">
        <DocTypeBadge type={data.doc_type} />
        <DocStatusBadge status={data.status} />
        <span className="text-xs text-slate-500">
          {data.page_count} {data.page_count === 1 ? 'page' : 'pages'}, method {data.extraction_method ?? 'n/a'}
        </span>
      </div>
      {entries.length === 0 ? (
        <p className="py-4 text-center text-sm text-slate-500">No fields extracted from this document.</p>
      ) : (
        entries.map(([k, f]) => <FieldRow key={k} fkey={k} field={{ ...f, source_document_id: f.source_document_id ?? docId }} onJump={onJump} activeQuote={activeQuote} />)
      )}
    </div>
  )
}

export default function ContractDetailsPage() {
  const { contractId = '' } = useParams()
  const [params, setParams] = useSearchParams()
  const { data, error, loading, reload } = useAsync(() => api.contract(contractId), [contractId])

  const docs = data?.documents ?? []
  const orderedDocs = [...docs].sort((a, b) => docRank(a.doc_type) - docRank(b.doc_type) || a.created_at.localeCompare(b.created_at))
  const leaseDoc = docs.find((d) => d.doc_type === 'lease_agreement') ?? docs[docs.length - 1]
  const docId = params.get('doc') ?? leaseDoc?.id
  const page = Math.max(1, Number(params.get('page')) || 1)
  const quote = params.get('q')
  const currentDoc = docs.find((d) => d.id === docId)
  const refDate = data?.financial?.current?.reference_date ?? new Date().toISOString().slice(0, 10)

  const jump: Jump = (ev) => {
    const next = new URLSearchParams(params)
    if (ev.document_id) next.set('doc', ev.document_id)
    next.set('page', String(ev.page ?? 1))
    if (ev.quote) next.set('q', norm(ev.quote).slice(0, 600))
    else next.delete('q')
    setParams(next, { replace: true })
  }

  const setPage = (p: number) => {
    const next = new URLSearchParams(params)
    if (docId) next.set('doc', docId)
    next.set('page', String(p))
    setParams(next, { replace: true })
  }

  const selectDoc = (id: string) => {
    const next = new URLSearchParams()
    next.set('doc', id)
    next.set('page', '1')
    setParams(next, { replace: true })
  }

  const groups = useMemo(() => groupFields(data?.fields ?? {}), [data?.fields])
  const supersedes = useMemo(() => {
    const out: Record<string, TimelineEntry | null> = {}
    for (const [k, entries] of Object.entries(data?.terms?.timeline ?? {})) {
      const r = resolveTimeline(entries, refDate)
      // A lease value is superseded when an amendment entry is the one in force.
      if (r.current && r.current.source !== 'lease_agreement') out[k] = r.current
    }
    return out
  }, [data?.terms?.timeline, refDate])

  if (error && !data) return <ErrorState error={error} onRetry={reload} />
  if (loading && !data) {
    return (
      <>
        <Skeleton className="mb-6 h-12 w-96" />
        <div className="grid gap-4 xl:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
          <Skeleton className="h-[70vh]" />
          <BlockSkeleton />
        </div>
      </>
    )
  }
  if (!data) return null

  return (
    <>
      <PageHeader
        eyebrow={data.reference ? `Contract ${data.reference}` : 'Contract'}
        title={data.tenant_name ?? data.title}
        description={
          <>
            {data.property_address}
            {data.landlord_name && <> · Landlord: {data.landlord_name}</>}
          </>
        }
        actions={
          <>
            <Badge variant={data.review_status === 'needs_review' ? 'warning' : 'success'} className="h-7 px-2.5">
              {data.review_status === 'needs_review' ? 'Needs review' : 'Review clear'}
            </Badge>
            <Button variant="outline" asChild>
              <Link to={`/contracts/${contractId}/assistant`}>
                <Sparkles /> Ask the assistant
              </Link>
            </Button>
          </>
        }
      />

      {docs.length === 0 ? (
        <EmptyState icon={<FileText />} title="No documents for this contract" description="Upload the lease agreement on the Documents page." action={<Button asChild><Link to="/documents">Go to Documents</Link></Button>} />
      ) : (
        <div className="grid gap-4 xl:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
          {/* Left: PDF viewer */}
          <Card className="flex h-[calc(100dvh-7.5rem)] min-h-[560px] flex-col overflow-hidden xl:sticky xl:top-20">
            <div className="flex gap-1.5 overflow-x-auto border-b border-slate-200 bg-slate-50/60 p-2" role="tablist" aria-label="Contract documents">
              {orderedDocs.map((d) => (
                  <button
                    key={d.id}
                    role="tab"
                    aria-selected={d.id === docId}
                    onClick={() => selectDoc(d.id)}
                    className={cn(
                      'flex min-w-[120px] flex-1 cursor-pointer items-center gap-2 rounded-lg px-3 py-1.5 text-left text-xs transition',
                      d.id === docId ? 'bg-white text-navy-900 shadow-sm ring-1 ring-slate-200' : 'text-slate-500 hover:bg-white/70 hover:text-slate-800',
                    )}
                  >
                    <FileText className={cn('size-3.5', d.id === docId ? 'text-emerald-600' : 'text-slate-400')} />
                    <span className="min-w-0">
                      <span className="block font-medium">{docTypeLabel(d.doc_type)}</span>
                      <span className="block truncate text-[11px] text-slate-400">{d.filename}</span>
                    </span>
                  </button>
                ))}
            </div>

            {quote && (
              <div className="border-b border-emerald-200 bg-emerald-50/80 px-4 py-3" data-testid="quote-callout">
                <div className="flex items-start gap-2">
                  <Quote className="mt-0.5 size-4 shrink-0 text-emerald-600" />
                  <div className="min-w-0 flex-1">
                    <p className="text-[11px] font-semibold uppercase tracking-wide text-emerald-800">
                      Supporting quote · {shortDocName(currentDoc?.filename)}, p. {page}
                    </p>
                    <p lang="de" className="mt-1 text-sm leading-relaxed text-emerald-950">
                      <mark className="rounded bg-emerald-200/70 px-0.5 text-emerald-950">{quote}</mark>
                    </p>
                  </div>
                  <button
                    aria-label="Clear highlight"
                    className="cursor-pointer rounded p-1 text-emerald-700 hover:bg-emerald-100"
                    onClick={() => {
                      const next = new URLSearchParams(params)
                      next.delete('q')
                      setParams(next, { replace: true })
                    }}
                  >
                    <X className="size-4" />
                  </button>
                </div>
              </div>
            )}

            <div className="min-h-0 flex-1">{docId ? <PdfViewer docId={docId} page={page} quote={quote} onPageChange={setPage} /> : null}</div>
          </Card>

          {/* Right: extracted data */}
          <Card className="min-w-0">
            <Tabs defaultValue="fields" className="gap-0">
              <CardHeader className="gap-3 border-b border-slate-100 pb-4">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <CardTitle>Extracted terms</CardTitle>
                    <CardDescription>Click a page reference to see the source in the document.</CardDescription>
                  </div>
                  <BasisBadge basis="contractual_fact" />
                </div>
                <TabsList>
                  <TabsTrigger value="fields">Lease fields</TabsTrigger>
                  <TabsTrigger value="timeline">
                    <History /> Terms timeline
                  </TabsTrigger>
                  <TabsTrigger value="document">
                    <CalendarRange /> This document
                  </TabsTrigger>
                </TabsList>
              </CardHeader>
              <CardContent className="pt-4">
                <TabsContent value="fields" className="space-y-5">
                  {groups.length === 0 && <p className="py-6 text-center text-sm text-slate-500">No lease fields extracted yet.</p>}
                  {groups.map((g) => (
                    <section key={g.id}>
                      <h3 className="mb-1 px-3 text-[11px] font-semibold uppercase tracking-wider text-slate-400">{g.label}</h3>
                      <div className="space-y-0.5">
                        {g.entries.map(([k, f]) => (
                          <FieldRow key={k} fkey={k} field={f} onJump={jump} activeQuote={quote} supersededBy={supersedes[k]} leaseDocId={leaseDoc?.id} />
                        ))}
                      </div>
                    </section>
                  ))}
                </TabsContent>
                <TabsContent value="timeline">
                  <TermsTimeline contract={data} onJump={jump} refDate={refDate} />
                  {data.financial?.current && (
                    <div className="mt-6 rounded-lg border border-slate-200 bg-slate-50 p-4">
                      <div className="mb-2 flex items-center justify-between">
                        <p className="text-sm font-semibold text-navy-900">Expected monthly payment</p>
                        <BasisBadge basis="calculation" />
                      </div>
                      <p className="tabular text-2xl font-semibold text-navy-900">{formatMoney(data.financial.current.monthly_total)}</p>
                      <p className="tabular mt-1 text-xs text-slate-500">
                        {formatMoney(data.financial.current.monthly_base_rent)} base rent + {formatMoney(data.financial.current.monthly_service_charges)} service charges
                      </p>
                    </div>
                  )}
                </TabsContent>
                <TabsContent value="document">{docId && <DocumentFields docId={docId} onJump={jump} activeQuote={quote} />}</TabsContent>
              </CardContent>
            </Tabs>
          </Card>
        </div>
      )}
    </>
  )
}

