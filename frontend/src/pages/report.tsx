import { useParams } from 'react-router'
import { AlertTriangle, CheckCircle2, ClipboardList, Lightbulb, Printer, Scale, UserCheck } from 'lucide-react'
import { BasisBadge } from '@/components/badges'
import { useContracts } from '@/components/contracts-context'
import { EvidenceLink } from '@/components/evidence'
import { Logo } from '@/components/logo'
import { BlockSkeleton, ErrorState, PageHeader } from '@/components/states'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api } from '@/lib/api'
import { formatDate } from '@/lib/format'
import { useAsync } from '@/lib/useAsync'

const SUMMARY_SOURCE: Record<string, string> = {
  llm_checked: 'Summary written by AI, every number checked against the facts',
  template: 'Summary generated from verified facts (no AI)',
}

export default function ReportPage() {
  const { contractId = '' } = useParams()
  const { current } = useContracts()
  const { data, error, loading, reload } = useAsync(() => api.report(contractId), [contractId])

  const header = (
    <PageHeader
      title="Lease report"
      description="An executive summary you can share with your adviser or landlord."
      actions={
        <Button onClick={() => window.print()} disabled={!data}>
          <Printer /> Print / Save as PDF
        </Button>
      }
    />
  )

  if (error && !data) return <>{header}<ErrorState error={error} onRetry={reload} /></>
  if (loading && !data) return <>{header}<div className="space-y-4"><BlockSkeleton /><BlockSkeleton /></div></>
  if (!data) return null

  return (
    <>
      <div className="print:hidden">{header}</div>

      <article className="mx-auto max-w-4xl space-y-5">
        {/* Print-only letterhead */}
        <div className="hidden items-center justify-between border-b border-slate-300 pb-4 print:flex">
          <Logo dark />
          <span className="text-xs text-slate-500">Generated {formatDate(data.generated_at)}</span>
        </div>

        <Card className="print-shadow-none overflow-hidden">
          <div className="bg-navy-900 px-6 py-5 text-white print:bg-white print:px-0 print:text-navy-900">
            <p className="text-xs font-medium uppercase tracking-wider text-emerald-400 print:text-emerald-700">Lease analysis report</p>
            <h2 className="mt-1 text-xl font-semibold">{data.title ?? current?.title}</h2>
            <p className="mt-1 text-sm text-slate-300 print:text-slate-600">
              Generated {formatDate(data.generated_at)}
              {data.summary_source && <> · {SUMMARY_SOURCE[data.summary_source] ?? `Summary: ${data.summary_source.replace(/_/g, ' ')}`}</>}
            </p>
          </div>
          <CardContent className="pt-5 print:px-0">
            <div className="mb-2 flex items-center gap-2">
              <ClipboardList className="size-4 text-emerald-600" />
              <h3 className="font-semibold text-navy-900">Executive summary</h3>
            </div>
            <p className="text-[15px] leading-relaxed text-slate-700">{data.executive_summary}</p>
            {data.pending_review > 0 ? (
              <div className="mt-4 flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
                <UserCheck className="size-4" />
                {data.pending_review} {data.pending_review === 1 ? 'finding is' : 'findings are'} still waiting for your review and not included as confirmed.
              </div>
            ) : (
              <div className="mt-4 flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50/60 p-3 text-sm text-emerald-900">
                <CheckCircle2 className="size-4" /> No findings pending review.
              </div>
            )}
          </CardContent>
        </Card>

        <Card className="print-shadow-none break-inside-avoid">
          <CardHeader className="flex-row items-center justify-between">
            <CardTitle>Key facts</CardTitle>
            <span className="text-xs text-slate-500">{data.facts.length} facts with citations</span>
          </CardHeader>
          <CardContent className="px-0 sm:px-2">
            <Table>
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead className="pl-5">Fact</TableHead>
                  <TableHead>Value</TableHead>
                  <TableHead>Basis</TableHead>
                  <TableHead className="pr-5">Source</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.facts.map((f) => (
                  <TableRow key={f.label}>
                    <TableCell className="pl-5 text-slate-600">{f.label}</TableCell>
                    <TableCell className="tabular font-semibold text-navy-900">{f.value}</TableCell>
                    <TableCell>
                      <BasisBadge basis={f.evidence && !/expected|annual|per m/i.test(f.label) ? 'contractual_fact' : 'calculation'} />
                    </TableCell>
                    <TableCell className="pr-5">
                      {f.evidence ? (
                        <>
                          <span className="print:hidden">
                            <EvidenceLink contractId={contractId} evidence={f.evidence} />
                          </span>
                          <span className="hidden text-xs text-slate-600 print:inline">
                            {f.evidence.document}, p. {f.evidence.page}
                          </span>
                        </>
                      ) : (
                        <span className="text-xs text-slate-400">Calculated</span>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>

        <Card className="print-shadow-none break-inside-avoid">
          <CardHeader className="flex-row items-center gap-2">
            <Lightbulb className="size-4 text-emerald-600" />
            <CardTitle>Recommendations</CardTitle>
          </CardHeader>
          <CardContent>
            {data.recommendations.length === 0 ? (
              <p className="text-sm text-slate-500">No actions recommended.</p>
            ) : (
              <ol className="space-y-2.5">
                {data.recommendations.map((r, i) => (
                  <li key={i} className="flex gap-3 text-sm leading-relaxed text-slate-700">
                    <span className="tabular flex size-6 shrink-0 items-center justify-center rounded-full bg-emerald-50 text-xs font-semibold text-emerald-700 ring-1 ring-emerald-200">{i + 1}</span>
                    <span className="pt-0.5">
                      {r}
                      {/overcharg|refund|correct invoice/i.test(r) && (
                        <Badge variant="danger" className="ml-2 align-middle">
                          <AlertTriangle /> Money at stake
                        </Badge>
                      )}
                    </span>
                  </li>
                ))}
              </ol>
            )}
          </CardContent>
        </Card>

        <div className="flex gap-3 rounded-xl border border-slate-200 bg-white p-4 text-xs leading-relaxed text-slate-500 print:border-slate-300">
          <Scale className="size-4 shrink-0 text-slate-400" />
          <p>
            <span className="font-semibold text-slate-700">Not legal advice. </span>
            {data.disclaimer}
          </p>
        </div>
      </article>
    </>
  )
}
