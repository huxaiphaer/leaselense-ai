import { useParams } from 'react-router'
import { AlertTriangle, ArrowRight, CheckCircle2, Receipt } from 'lucide-react'
import { BasisBadge, SeverityBadge } from '@/components/badges'
import { EvidenceLink, EvidenceQuote } from '@/components/evidence'
import { BlockSkeleton, CardsSkeleton, EmptyState, ErrorState, PageHeader } from '@/components/states'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableFooter, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api } from '@/lib/api'
import { formatDate, formatMoney, formatMoneyDelta, formatNumber, formatPeriod, toAmount } from '@/lib/format'
import type { Evidence, InvoiceComparison } from '@/lib/types'
import { useAsync } from '@/lib/useAsync'
import { cn } from '@/lib/utils'

function TermTile({ label, value, sub, evidence, contractId, basis, emphasis }: { label: string; value: string; sub?: string; evidence?: Evidence | null; contractId: string; basis: 'contractual_fact' | 'calculation'; emphasis?: boolean }) {
  return (
    <div className={cn('flex flex-col justify-between gap-3 rounded-xl border p-4', emphasis ? 'border-navy-900 bg-navy-900 text-white' : 'border-slate-200 bg-white')}>
      <div className="flex flex-col items-start gap-2">
        <p className={cn('text-[13px] font-medium', emphasis ? 'text-slate-300' : 'text-slate-500')}>{label}</p>
        <BasisBadge basis={basis} className={emphasis ? 'border-white/20 bg-white/10 text-white' : undefined} />
      </div>
      <div>
        <p className={cn('tabular text-2xl font-semibold tracking-tight', emphasis ? 'text-white' : 'text-navy-900')}>{value}</p>
        <div className="mt-1.5 flex flex-wrap items-center gap-2">
          {sub && <span className={cn('text-xs', emphasis ? 'text-slate-400' : 'text-slate-500')}>{sub}</span>}
          {evidence && <EvidenceLink contractId={contractId} evidence={evidence} />}
        </div>
      </div>
    </div>
  )
}

function InvoiceTable({ inv, contractId }: { inv: InvoiceComparison; contractId: string }) {
  const over = toAmount(inv.monthly_overpayment)
  return (
    <Card data-testid="invoice-card">
      <CardHeader className="flex-row flex-wrap items-start justify-between gap-3">
        <div>
          <CardTitle className="flex items-center gap-2">
            <Receipt className="size-4 text-slate-400" /> Invoice {inv.invoice_number ?? 'n/a'}
          </CardTitle>
          <CardDescription>Billing period {formatPeriod(inv.billing_period)}</CardDescription>
        </div>
        <div className="flex items-center gap-2">
          <BasisBadge basis="calculation" />
          {over > 0 ? (
            <Badge variant="danger">
              <AlertTriangle /> Overcharged {formatMoney(over)}
            </Badge>
          ) : over < 0 ? (
            <Badge variant="info">Undercharged {formatMoney(-over)}</Badge>
          ) : (
            <Badge variant="success">
              <CheckCircle2 /> Matches contract
            </Badge>
          )}
        </div>
      </CardHeader>
      <CardContent className="px-0 sm:px-2">
        <Table className="tabular">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead className="pl-5">Line item</TableHead>
              <TableHead className="text-right">Expected (contract)</TableHead>
              <TableHead className="text-right">Charged (invoice)</TableHead>
              <TableHead className="pr-5 text-right">Difference</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {inv.lines.map((l, i) => {
              const d = toAmount(l.difference)
              return (
                <TableRow key={i} className={cn(d > 0 && 'bg-red-50/60 hover:bg-red-50')} data-status={l.status}>
                  <TableCell className="pl-5 font-medium text-navy-900">
                    <span className="flex items-center gap-2">
                      {d > 0 ? <AlertTriangle className="size-3.5 text-red-500" /> : <CheckCircle2 className="size-3.5 text-emerald-500" />}
                      {l.item}
                    </span>
                  </TableCell>
                  <TableCell className="text-right text-slate-600">{formatMoney(l.expected)}</TableCell>
                  <TableCell className={cn('text-right', d > 0 ? 'font-semibold text-red-700' : 'text-slate-600')}>{formatMoney(l.charged)}</TableCell>
                  <TableCell className={cn('pr-5 text-right font-semibold', d > 0 ? 'text-red-600' : d < 0 ? 'text-sky-700' : 'text-slate-400')}>{formatMoneyDelta(l.difference)}</TableCell>
                </TableRow>
              )
            })}
          </TableBody>
          <TableFooter>
            <TableRow className="hover:bg-transparent">
              <TableCell className="pl-5 font-semibold text-navy-900">Total</TableCell>
              <TableCell className="text-right font-semibold">{formatMoney(inv.expected_total)}</TableCell>
              <TableCell className="text-right font-semibold">{formatMoney(inv.charged_total)}</TableCell>
              <TableCell className={cn('pr-5 text-right font-bold', over > 0 ? 'text-red-600' : 'text-slate-500')}>{formatMoneyDelta(inv.monthly_overpayment)}</TableCell>
            </TableRow>
          </TableFooter>
        </Table>
        <div className="flex flex-wrap items-center justify-between gap-2 px-5 pt-3 text-xs text-slate-500">
          <span>
            Annual impact if repeated: <span className={cn('tabular font-semibold', over > 0 ? 'text-red-600' : 'text-slate-700')}>{formatMoney(inv.annual_impact)}</span>
          </span>
          <EvidenceLink contractId={contractId} evidence={{ document_id: inv.document_id, document: `Invoice ${inv.invoice_number ?? ''}`, page: 1, quote: '' }} showDoc={false} />
        </div>
      </CardContent>
    </Card>
  )
}

export default function FinancialPage() {
  const { contractId = '' } = useParams()
  const { data, error, loading, reload } = useAsync(() => api.financial(contractId), [contractId])

  const header = <PageHeader title="Financial analysis" description="Your contractual rent compared line by line with what the landlord invoiced. All amounts are deterministic calculations over verified contract terms." />

  if (error && !data) return <>{header}<ErrorState error={error} onRetry={reload} /></>
  if (loading && !data) return <>{header}<CardsSkeleton count={4} /><BlockSkeleton className="mt-6 h-64" /></>
  if (!data) return null

  const c = data.current
  const ev = c?.evidence ?? {}
  const overFindings = data.findings.filter((f) => f.kind === 'overpayment')
  const over = toAmount(data.potential_monthly_overpayment)

  return (
    <>
      {header}

      {c ? (
        <section>
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-navy-900">Current terms</h2>
            <span className="text-xs text-slate-500">In force on {formatDate(c.reference_date)}</span>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
            <TermTile label="Base rent (net cold)" value={formatMoney(c.monthly_base_rent)} sub={c.superseded.length ? `was ${formatMoney(c.superseded[0].value)}` : 'per month'} evidence={ev.monthly_base_rent} contractId={contractId} basis="contractual_fact" />
            <TermTile label="Service charges" value={formatMoney(c.monthly_service_charges)} sub="advance payment / month" evidence={ev.monthly_service_charges} contractId={contractId} basis="contractual_fact" />
            <TermTile label="Expected monthly total" value={formatMoney(c.monthly_total)} sub="base rent + service charges" contractId={contractId} basis="calculation" emphasis />
            <TermTile label="Annual total" value={formatMoney(c.annual_total)} sub="12 × monthly total" contractId={contractId} basis="calculation" />
            <TermTile
              label="Rent per m²"
              value={formatMoney(c.rent_per_sqm)}
              sub={c.rental_area_sqm ? `${formatNumber(c.rental_area_sqm)} m² area` : undefined}
              evidence={ev.rental_area_sqm}
              contractId={contractId}
              basis="calculation"
            />
          </div>
          {(c.superseded.length > 0 || c.scheduled.length > 0) && (
            <Card className="mt-3 p-4">
              <div className="flex flex-col gap-2 text-sm">
                {c.superseded.map((s, i) => (
                  <div key={`s${i}`} className="flex flex-wrap items-center gap-2 text-slate-600">
                    <Badge variant="secondary">Superseded</Badge>
                    <span className="tabular text-slate-400 line-through">{formatMoney(s.value)}</span>
                    <span>base rent from {formatDate(s.effective_from)} ({s.source.replace('_', ' ')}), replaced by an amendment</span>
                    {s.evidence && <EvidenceLink contractId={contractId} evidence={s.evidence} />}
                  </div>
                ))}
                {c.scheduled.map((s, i) => (
                  <div key={`f${i}`} className="flex flex-wrap items-center gap-2 text-slate-600">
                    <Badge variant="info">Scheduled</Badge>
                    <span className="tabular font-medium">{formatMoney(s.value)}</span>
                    <span>from {formatDate(s.effective_from)}</span>
                    {s.evidence && <EvidenceLink contractId={contractId} evidence={s.evidence} />}
                  </div>
                ))}
              </div>
            </Card>
          )}
        </section>
      ) : (
        <EmptyState icon={<Receipt />} title="No verified rent terms yet" description="Upload and analyse the lease agreement to compute the expected rent." />
      )}

      <div className="mt-8 grid gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <section className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-navy-900">Invoice comparison</h2>
            <span className="text-xs text-slate-500">
              {data.invoices.length} {data.invoices.length === 1 ? 'invoice' : 'invoices'} checked
            </span>
          </div>
          {data.invoices.length === 0 ? (
            <EmptyState icon={<Receipt />} title="No invoices yet" description="Upload an invoice to compare it with your contract." />
          ) : (
            data.invoices.map((inv) => <InvoiceTable key={inv.document_id + inv.invoice_number} inv={inv} contractId={contractId} />)
          )}
        </section>

        <section className="space-y-4">
          <Card className={cn('p-5', over > 0 ? 'border-red-200 bg-gradient-to-br from-red-50 to-white' : 'border-emerald-200 bg-emerald-50/40')}>
            <p className="text-[13px] font-medium text-slate-600">Potential overpayment</p>
            <p className={cn('tabular mt-1 text-3xl font-semibold tracking-tight', over > 0 ? 'text-red-600' : 'text-emerald-700')}>
              {formatMoney(data.potential_monthly_overpayment)}
              <span className="ml-1 text-sm font-normal text-slate-500">/ month</span>
            </p>
            <div className="tabular mt-3 grid grid-cols-2 gap-3 text-sm">
              <div>
                <p className="text-xs text-slate-500">Projected annual impact</p>
                <p className="font-semibold text-navy-900">{formatMoney(data.projected_annual_impact)}</p>
              </div>
              <div>
                <p className="text-xs text-slate-500">Overpaid to date</p>
                <p className="font-semibold text-navy-900">{formatMoney(data.total_overpaid_to_date)}</p>
              </div>
            </div>
          </Card>

          <div className="flex items-center justify-between pt-2">
            <h2 className="text-sm font-semibold text-navy-900">Overpayment findings</h2>
          </div>
          {overFindings.length === 0 ? (
            <Card className="flex items-center gap-2 p-4 text-sm text-emerald-800">
              <CheckCircle2 className="size-4" /> No overpayments found.
            </Card>
          ) : (
            overFindings.map((f) => (
              <Card key={f.id} className="p-5" data-testid="overpayment-finding">
                <div className="flex flex-wrap items-center gap-2">
                  <SeverityBadge severity={f.severity} />
                  <BasisBadge basis={f.basis} />
                </div>
                <h3 className="mt-2 font-semibold text-navy-900">{f.title}</h3>
                <p className="mt-1 text-sm leading-relaxed text-slate-600">{f.description}</p>
                {f.amount && (
                  <p className="tabular mt-2 text-sm">
                    <span className="font-semibold text-red-600">{formatMoney(f.amount)}</span> per month
                    {f.annual_impact && (
                      <>
                        {' '}
                        <ArrowRight className="inline size-3 text-slate-400" /> <span className="font-semibold text-red-600">{formatMoney(f.annual_impact)}</span> per year
                      </>
                    )}
                  </p>
                )}
                <div className="mt-4 space-y-2">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">Evidence</p>
                  {f.evidence.map((e, i) => (
                    <EvidenceQuote key={i} contractId={contractId} evidence={e} />
                  ))}
                </div>
              </Card>
            ))
          )}
        </section>
      </div>
    </>
  )
}
