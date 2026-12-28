import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { AlertCircle, CheckCircle2, CircleDot, FileText, FileUp, Info, Loader2, Play, RotateCcw, ShieldAlert, UploadCloud, XCircle } from 'lucide-react'
import { DocStatusBadge, DocTypeBadge, SecurityFlagBadge, ValidationBadge } from '@/components/badges'
import { useContracts } from '@/components/contracts-context'
import { LoadDemoButton } from '@/components/load-demo-button'
import { BlockSkeleton, EmptyState, ErrorState, PageHeader } from '@/components/states'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Progress } from '@/components/ui/progress'
import { NativeSelect } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api } from '@/lib/api'
import { formatBytes, formatDate, formatPercent, humanize, languageLabel } from '@/lib/format'
import type { DocumentDetail, DocumentOut } from '@/lib/types'
import { notifyDataChanged, useAsync } from '@/lib/useAsync'
import { cn } from '@/lib/utils'
import { formatFieldValue } from '@/lib/fields'

const ACTIVE = new Set(['queued', 'processing'])

/** Human explanation for a document that cannot be (fully) analysed. */
export function documentProblem(doc: Pick<DocumentOut, 'status' | 'error' | 'ocr_required' | 'progress_message'>): string | null {
  if (doc.status === 'ocr_required' || doc.ocr_required) return 'Scanned document, OCR required. The PDF has no text layer, so LeaseLens AI cannot read it. Please upload a text-based PDF.'
  if (doc.status === 'failed') return doc.error ? `Analysis failed: ${doc.error}` : 'Analysis failed. Please try again.'
  if (doc.status === 'needs_review') return doc.progress_message || 'Some values could not be verified. Please review the extracted fields.'
  return null
}

function Dropzone({ onFiles, busy }: { onFiles: (files: File[]) => void; busy: boolean }) {
  const [over, setOver] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  return (
    <div
      role="button"
      tabIndex={0}
      onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && input.current?.click()}
      onClick={() => input.current?.click()}
      onDragOver={(e) => {
        e.preventDefault()
        setOver(true)
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault()
        setOver(false)
        onFiles(Array.from(e.dataTransfer.files))
      }}
      className={cn(
        'flex cursor-pointer flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed px-6 py-10 text-center transition outline-none focus-visible:ring-2 focus-visible:ring-emerald-500/40',
        over ? 'border-emerald-500 bg-emerald-50' : 'border-slate-300 bg-slate-50/50 hover:border-emerald-400 hover:bg-emerald-50/40',
      )}
    >
      <div className={cn('flex size-12 items-center justify-center rounded-full transition', over ? 'bg-emerald-600 text-white' : 'bg-white text-emerald-600 shadow-sm ring-1 ring-slate-200')}>
        {busy ? <Loader2 className="size-5 animate-spin" /> : <UploadCloud className="size-5" />}
      </div>
      <div>
        <p className="font-medium text-navy-900">{busy ? 'Uploading…' : 'Drop PDF files here, or click to browse'}</p>
        <p className="mt-1 text-sm text-slate-500">Lease agreements, amendments (Nachträge), invoices, service charge statements. PDF, up to 20 MB.</p>
      </div>
      <input
        ref={input}
        type="file"
        accept="application/pdf,.pdf"
        multiple
        className="hidden"
        data-testid="file-input"
        onChange={(e) => {
          onFiles(Array.from(e.target.files ?? []))
          e.target.value = ''
        }}
      />
    </div>
  )
}

function TraceView({ trace }: { trace: NonNullable<DocumentDetail['last_run']>['trace'] }) {
  return (
    <ol className="relative space-y-2 border-l border-slate-200 pl-4">
      {trace.map((t, i) => (
        <li key={i} className="relative flex items-center justify-between gap-3 text-sm">
          <span className={cn('absolute -left-[21px] flex size-2.5 rounded-full ring-4 ring-white', t.status === 'ok' ? 'bg-emerald-500' : t.status === 'error' ? 'bg-red-500' : 'bg-amber-500')} />
          <span className="text-slate-700">{humanize(t.node)}</span>
          <span className="tabular flex items-center gap-2 text-xs text-slate-500">
            {t.llm_calls > 0 && <Badge variant="violet">{t.llm_calls} LLM</Badge>}
            {t.ms < 1000 ? `${t.ms} ms` : `${(t.ms / 1000).toFixed(1)} s`}
          </span>
        </li>
      ))}
    </ol>
  )
}

function DocumentDetailDialog({ id, onOpenChange }: { id: string | null; onOpenChange: (o: boolean) => void }) {
  const { data, error, loading } = useAsync(() => (id ? api.document(id) : Promise.resolve(undefined)), [id])
  const fields = data ? Object.entries(data.fields ?? {}) : []
  return (
    <Dialog open={!!id} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[85vh] max-w-3xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="pr-6">{data?.filename ?? 'Document'}</DialogTitle>
          <DialogDescription>Extracted fields, validation and the analysis pipeline trace.</DialogDescription>
        </DialogHeader>
        {error && <ErrorState error={error} />}
        {loading && !data && <BlockSkeleton />}
        {data && (
          <div className="grid gap-5 md:grid-cols-[1fr_220px]">
            <div className="space-y-2">
              {fields.length === 0 && <p className="text-sm text-slate-500">No fields extracted yet.</p>}
              {fields.map(([key, f]) => (
                <div key={key} className="rounded-lg border border-slate-200 p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-sm font-medium text-navy-900">{f.label}</span>
                    <div className="flex items-center gap-1.5">
                      <span className="tabular text-xs text-slate-500">{formatPercent(f.confidence)}</span>
                      <ValidationBadge status={f.validation_status} reason={f.reason} />
                    </div>
                  </div>
                  <p className={cn('mt-1 text-sm', f.value == null ? 'italic text-slate-400' : 'text-slate-700')}>{f.value == null ? 'No verified value' : formatFieldValue(key, f.kind, f.value)}</p>
                  {f.quote && <p className="mt-1 line-clamp-2 text-xs italic text-slate-500">&ldquo;{f.quote}&rdquo; (p. {f.page})</p>}
                </div>
              ))}
            </div>
            <div className="space-y-4">
              <div>
                <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Pipeline</h4>
                {data.last_run?.trace?.length ? <TraceView trace={data.last_run.trace} /> : <p className="text-sm text-slate-500">Not analysed yet.</p>}
                {data.last_run?.latency_ms != null && <p className="tabular mt-3 text-xs text-slate-500">Total {(data.last_run.latency_ms / 1000).toFixed(1)} s, run {data.last_run.status}</p>}
              </div>
              {data.security_flags.length > 0 && (
                <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800">
                  <p className="mb-1 flex items-center gap-1 font-semibold">
                    <ShieldAlert className="size-3.5" /> Instruction-like text found
                  </p>
                  {data.security_flags.map((f, i) => (
                    <p key={i} className="mt-1">
                      p. {String(f.page ?? '?')}: &ldquo;{String(f.line ?? '')}&rdquo;
                    </p>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}

interface UploadNotice {
  id: number
  name: string
  kind: 'error' | 'success'
  message: string
}

export default function DocumentsPage() {
  const { contracts, reload: reloadContracts } = useContracts()
  const docs = useAsync(() => api.documents(), [])
  const [contractId, setContractId] = useState('')
  const [uploading, setUploading] = useState(false)
  const [notices, setNotices] = useState<UploadNotice[]>([])
  const [detailId, setDetailId] = useState<string | null>(null)
  const [busyIds, setBusyIds] = useState<Set<string>>(new Set())
  const { reload: reloadDocs, setData: setDocs } = docs
  const noticeSeq = useRef(0)

  const anyActive = docs.data?.some((d) => ACTIVE.has(d.status)) ?? false
  const wasActive = useRef(false)

  // Poll every second while any document is queued or processing.
  useEffect(() => {
    if (!anyActive) {
      if (wasActive.current) {
        wasActive.current = false
        notifyDataChanged()
        void reloadContracts()
      }
      return
    }
    wasActive.current = true
    const t = window.setInterval(async () => {
      try {
        setDocs(await api.documents())
      } catch {
        /* keep last state, next tick retries */
      }
    }, 1000)
    return () => window.clearInterval(t)
  }, [anyActive, setDocs, reloadContracts])

  const addNotice = useCallback((n: Omit<UploadNotice, 'id'>) => {
    setNotices((prev) => [{ ...n, id: ++noticeSeq.current }, ...prev].slice(0, 5))
  }, [])

  const upload = async (files: File[]) => {
    if (!files.length) return
    setUploading(true)
    for (const file of files) {
      if (!file.name.toLowerCase().endsWith('.pdf') && file.type !== 'application/pdf') {
        addNotice({ name: file.name, kind: 'error', message: 'Only PDF files are supported.' })
        continue
      }
      try {
        const doc = await api.upload(file, { contractId: contractId || undefined, analyze: true })
        const problem = documentProblem(doc)
        addNotice(problem ? { name: file.name, kind: 'error', message: problem } : { name: file.name, kind: 'success', message: 'Uploaded. Analysis started.' })
      } catch (e) {
        addNotice({ name: file.name, kind: 'error', message: e instanceof Error ? e.message : String(e) })
      }
    }
    setUploading(false)
    await reloadDocs()
  }

  const analyze = async (doc: DocumentOut) => {
    setBusyIds((s) => new Set(s).add(doc.id))
    try {
      const res = await api.analyze(doc.id)
      if (res.status === 'ocr_required') addNotice({ name: doc.filename, kind: 'error', message: 'Scanned document, OCR required.' })
      await reloadDocs()
    } catch (e) {
      addNotice({ name: doc.filename, kind: 'error', message: e instanceof Error ? e.message : String(e) })
    } finally {
      setBusyIds((s) => {
        const n = new Set(s)
        n.delete(doc.id)
        return n
      })
    }
  }

  const contractName = (id: string | null) => {
    if (!id) return null
    const c = contracts?.find((x) => x.id === id)
    return c ? c.tenant_name ?? c.title : null
  }

  return (
    <>
      <PageHeader
        title="Documents"
        description="Upload your lease, amendments and invoices. LeaseLens AI classifies each document, extracts the text, and runs the analysis agents."
      />

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Upload</CardTitle>
            <CardDescription>Analysis starts automatically after upload.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <Dropzone onFiles={upload} busy={uploading} />
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <label htmlFor="contract-select" className="shrink-0 text-sm font-medium text-slate-700">
                Attach to contract
              </label>
              <NativeSelect id="contract-select" value={contractId} onChange={(e) => setContractId(e.target.value)} className="sm:w-80">
                <option value="">Detect automatically (by contract reference)</option>
                {contracts?.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.tenant_name ?? c.title} {c.reference ? `(${c.reference})` : ''}
                  </option>
                ))}
              </NativeSelect>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Upload activity</CardTitle>
            <CardDescription>Results of your latest uploads</CardDescription>
          </CardHeader>
          <CardContent>
            {notices.length === 0 ? (
              <div className="flex items-start gap-2 rounded-lg bg-slate-50 p-3 text-sm text-slate-600">
                <Info className="mt-0.5 size-4 shrink-0 text-slate-400" />
                Every extracted value is checked against a verbatim quote from your document. Values that cannot be verified are left empty, never guessed.
              </div>
            ) : (
              <ul className="space-y-2" aria-live="polite">
                {notices.map((n) => (
                  <li key={n.id} role={n.kind === 'error' ? 'alert' : undefined} className={cn('flex gap-2 rounded-lg border p-3 text-sm', n.kind === 'error' ? 'border-red-200 bg-red-50 text-red-800' : 'border-emerald-200 bg-emerald-50 text-emerald-800')}>
                    {n.kind === 'error' ? <XCircle className="mt-0.5 size-4 shrink-0" /> : <CheckCircle2 className="mt-0.5 size-4 shrink-0" />}
                    <div className="min-w-0">
                      <p className="truncate font-medium">{n.name}</p>
                      <p className="text-[13px] opacity-90">{n.message}</p>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>

      <Card className="mt-6">
        <CardHeader className="flex-row items-center justify-between">
          <div>
            <CardTitle>All documents</CardTitle>
            <CardDescription>{docs.data ? `${docs.data.length} ${docs.data.length === 1 ? 'document' : 'documents'}` : 'Loading…'}</CardDescription>
          </div>
          {anyActive && (
            <Badge variant="info">
              <Loader2 className="animate-spin" /> Analysing
            </Badge>
          )}
        </CardHeader>
        <CardContent className="px-0 sm:px-2">
          {docs.error && !docs.data ? (
            <ErrorState error={docs.error} onRetry={docs.reload} className="mx-5 border-0 shadow-none" />
          ) : !docs.data ? (
            <div className="space-y-2 px-5">
              {[0, 1, 2].map((i) => (
                <Skeleton key={i} className="h-12" />
              ))}
            </div>
          ) : docs.data.length === 0 ? (
            <EmptyState className="mx-5 mb-2" icon={<FileUp />} title="No documents yet" description="Upload a PDF above, or load the demo documents." action={<LoadDemoButton variant="outline" />} />
          ) : (
            <Table>
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead className="pl-5">Document</TableHead>
                  <TableHead>Type</TableHead>
                  <TableHead>Language</TableHead>
                  <TableHead className="text-right">Pages</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead className="pr-5 text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {docs.data.map((d) => {
                  const active = ACTIVE.has(d.status)
                  const problem = documentProblem(d)
                  const cname = contractName(d.contract_id)
                  return (
                    <TableRow key={d.id} data-testid="document-row">
                      <TableCell className="max-w-[340px] pl-5">
                        <div className="flex items-start gap-3">
                          <div className="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-lg bg-red-50 text-red-600">
                            <FileText className="size-4" />
                          </div>
                          <div className="min-w-0">
                            <button className="block max-w-full cursor-pointer truncate text-left font-medium text-navy-900 hover:text-emerald-700" onClick={() => setDetailId(d.id)}>
                              {d.filename}
                            </button>
                            <p className="truncate text-xs text-slate-500">
                              {formatBytes(d.size_bytes)} · {formatDate(d.created_at)}
                              {cname && (
                                <>
                                  {' · '}
                                  <Link to={`/contracts/${d.contract_id}`} className="hover:text-emerald-700 hover:underline">
                                    {cname}
                                  </Link>
                                </>
                              )}
                            </p>
                            {d.security_flags.length > 0 && <SecurityFlagBadge count={d.security_flags.length} />}
                          </div>
                        </div>
                      </TableCell>
                      <TableCell>
                        <div className="flex flex-col items-start gap-0.5">
                          <DocTypeBadge type={d.doc_type} />
                          {d.doc_type_confidence != null && <span className="tabular text-[11px] text-slate-400">{formatPercent(d.doc_type_confidence)} confidence</span>}
                        </div>
                      </TableCell>
                      <TableCell className="text-slate-600">{languageLabel(d.language)}</TableCell>
                      <TableCell className="tabular text-right text-slate-600">{d.page_count}</TableCell>
                      <TableCell className="min-w-[220px]">
                        {active ? (
                          <div className="space-y-1.5" data-testid="doc-progress">
                            <div className="flex items-center justify-between gap-2">
                              <DocStatusBadge status={d.status} />
                              <span className="tabular text-xs font-medium text-slate-600">{d.progress}%</span>
                            </div>
                            <Progress value={d.progress} aria-label={`Analysis progress ${d.progress}%`} />
                            <p className="truncate text-xs text-slate-500">{d.progress_message ?? 'Working…'}</p>
                          </div>
                        ) : (
                          <div className="space-y-1">
                            <DocStatusBadge status={d.status} />
                            {problem && (
                              <p className={cn('flex max-w-[280px] items-start gap-1 text-xs', d.status === 'failed' ? 'text-red-700' : 'text-amber-700')}>
                                <AlertCircle className="mt-0.5 size-3 shrink-0" />
                                {problem}
                              </p>
                            )}
                            {d.status === 'analyzed' && d.analyzed_at && <p className="text-[11px] text-slate-400">{formatDate(d.analyzed_at)}</p>}
                          </div>
                        )}
                      </TableCell>
                      <TableCell className="pr-5 text-right">
                        <div className="flex justify-end gap-1.5">
                          {d.contract_id && d.status !== 'uploaded' && !active && (
                            <Button size="sm" variant="ghost" asChild>
                              <Link to={`/contracts/${d.contract_id}?doc=${d.id}&page=1`}>
                                <CircleDot /> View
                              </Link>
                            </Button>
                          )}
                          <Button
                            size="sm"
                            variant={d.status === 'uploaded' ? 'default' : 'outline'}
                            disabled={active || busyIds.has(d.id) || d.status === 'ocr_required'}
                            onClick={() => analyze(d)}
                          >
                            {busyIds.has(d.id) ? <Loader2 className="animate-spin" /> : d.status === 'uploaded' ? <Play /> : <RotateCcw />}
                            {d.status === 'uploaded' ? 'Analyse' : 'Re-analyse'}
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
      <DocumentDetailDialog id={detailId} onOpenChange={(o) => !o && setDetailId(null)} />
    </>
  )
}
