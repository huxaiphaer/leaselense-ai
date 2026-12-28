import { Link } from 'react-router'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { AlertTriangle, ArrowRight, Building2, CalendarClock, Coins, Cpu, Euro, FileSearch, Ruler, ShieldAlert, TrendingUp, UserCheck } from 'lucide-react'
import { SeverityBadge } from '@/components/badges'
import { LoadDemoButton } from '@/components/load-demo-button'
import { CardsSkeleton, EmptyState, ErrorState, PageHeader } from '@/components/states'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { api } from '@/lib/api'
import { daysUntil, formatDate, formatMoney, formatMoneyCompact, formatNumber, formatPeriod, toAmount } from '@/lib/format'
import type { Dashboard, Severity } from '@/lib/types'
import { useAsync } from '@/lib/useAsync'
import { cn } from '@/lib/utils'

const EXPECTED = '#4a6fb5'
const CHARGED = '#d97706'

function Kpi({ label, value, sub, icon: Icon, tone = 'default', to }: { label: string; value: string; sub?: string; icon: typeof Euro; tone?: 'default' | 'danger' | 'warning' | 'success'; to?: string }) {
  const body = (
    <Card className={cn('h-full p-5 transition', to && 'hover:border-slate-300 hover:shadow-md')}>
      <div className="flex items-start justify-between gap-3">
        <p className="text-[13px] font-medium text-slate-500">{label}</p>
        <div
          className={cn('flex size-8 items-center justify-center rounded-lg [&_svg]:size-4', {
            'bg-navy-50 text-navy-700': tone === 'default',
            'bg-red-50 text-red-600': tone === 'danger',
            'bg-amber-50 text-amber-600': tone === 'warning',
            'bg-emerald-50 text-emerald-600': tone === 'success',
          })}
        >
          <Icon />
        </div>
      </div>
      <p className={cn('tabular mt-2 text-[26px] font-semibold leading-none tracking-tight', tone === 'danger' ? 'text-red-600' : 'text-navy-900')}>{value}</p>
      {sub && <p className="mt-2 text-xs text-slate-500">{sub}</p>}
    </Card>
  )
  return to ? (
    <Link to={to} className="block rounded-xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500/40">
      {body}
    </Link>
  ) : (
    body
  )
}

function DiscrepancyChart({ data }: { data: Dashboard['discrepancy_chart'] }) {
  const rows = data.map((d) => ({
    name: formatPeriod(d.period),
    invoice: d.invoice,
    Expected: toAmount(d.expected),
    Charged: toAmount(d.charged),
    overpayment: toAmount(d.overpayment),
  }))
  if (!rows.length) {
    return <EmptyState className="py-10" icon={<Coins />} title="No invoices compared yet" description="Upload an invoice to compare what you were charged with what your contract says." />
  }
  const max = Math.max(...rows.flatMap((r) => [r.Expected, r.Charged]))
  return (
    <div className="h-72" role="img" aria-label="Expected versus charged amount per invoice period">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={rows} margin={{ top: 24, right: 8, left: 8, bottom: 0 }} barGap={2} barCategoryGap="30%">
          <CartesianGrid vertical={false} stroke="#eef2f7" />
          <XAxis dataKey="name" tickLine={false} axisLine={{ stroke: '#e2e8f0' }} tick={{ fill: '#64748b', fontSize: 12 }} />
          <YAxis
            tickLine={false}
            axisLine={false}
            width={64}
            domain={[0, Math.ceil((max * 1.12) / 500) * 500]}
            tickFormatter={(v: number) => formatMoneyCompact(v)}
            tick={{ fill: '#64748b', fontSize: 12 }}
          />
          <Tooltip
            cursor={{ fill: 'rgba(148,163,184,0.12)' }}
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null
              const r = payload[0].payload as (typeof rows)[number]
              return (
                <div className="rounded-lg border border-slate-200 bg-white p-3 text-xs shadow-lg">
                  <p className="font-semibold text-navy-900">
                    {r.name} <span className="font-normal text-slate-500">({r.invoice})</span>
                  </p>
                  <div className="tabular mt-2 grid grid-cols-[auto_auto] gap-x-4 gap-y-1">
                    <span className="flex items-center gap-1.5 text-slate-600"><span className="size-2 rounded-sm" style={{ background: EXPECTED }} />Expected</span>
                    <span className="text-right font-medium text-slate-900">{formatMoney(r.Expected)}</span>
                    <span className="flex items-center gap-1.5 text-slate-600"><span className="size-2 rounded-sm" style={{ background: CHARGED }} />Charged</span>
                    <span className="text-right font-medium text-slate-900">{formatMoney(r.Charged)}</span>
                    <span className="text-slate-600">Difference</span>
                    <span className={cn('text-right font-semibold', r.overpayment > 0 ? 'text-red-600' : 'text-emerald-700')}>{formatMoney(r.overpayment)}</span>
                  </div>
                </div>
              )
            }}
          />
          <Legend iconType="square" iconSize={10} wrapperStyle={{ fontSize: 12, color: '#475569' }} />
          <Bar dataKey="Expected" fill={EXPECTED} radius={[4, 4, 0, 0]} maxBarSize={44} />
          <Bar
            dataKey="Charged"
            fill={CHARGED}
            radius={[4, 4, 0, 0]}
            maxBarSize={44}
            label={{
              position: 'top',
              fontSize: 11,
              fill: '#b91c1c',
              fontWeight: 600,
              valueAccessor: (entry: { payload?: { overpayment?: number } }) => {
                const o = entry.payload?.overpayment ?? 0
                return o > 0 ? `+${formatMoney(o)}` : ''
              },
            }}
          />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

function RiskBreakdown({ breakdown, flagged }: { breakdown: Dashboard['risk_breakdown']; flagged: number }) {
  const levels: Severity[] = ['high', 'medium', 'low']
  const total = levels.reduce((s, l) => s + (breakdown[l] ?? 0), 0)
  const color: Record<Severity, string> = { high: 'bg-red-500', medium: 'bg-amber-500', low: 'bg-slate-400' }
  return (
    <div className="space-y-4">
      <div className="flex h-2.5 w-full gap-0.5 overflow-hidden rounded-full bg-slate-100">
        {levels.map((l) => (breakdown[l] ? <div key={l} className={color[l]} style={{ width: `${((breakdown[l] ?? 0) / Math.max(total, 1)) * 100}%` }} /> : null))}
      </div>
      <ul className="space-y-2.5">
        {levels.map((l) => (
          <li key={l} className="flex items-center justify-between text-sm">
            <SeverityBadge severity={l} />
            <span className="tabular font-semibold text-navy-900">{breakdown[l] ?? 0}</span>
          </li>
        ))}
      </ul>
      <p className="text-xs text-slate-500">Risky clauses and deadlines. Overpayments are shown in the discrepancy chart. {flagged} flagged {flagged === 1 ? 'clause risk' : 'clause risks'} in total.</p>
    </div>
  )
}

function DeadlineList({ items }: { items: Dashboard['upcoming_deadlines'] }) {
  if (!items.length) return <p className="py-6 text-center text-sm text-slate-500">No upcoming deadlines.</p>
  return (
    <ul className="divide-y divide-slate-100">
      {items.map((d) => {
        const days = daysUntil(d.due_date)
        return (
          <li key={d.id}>
            <Link to={`/contracts/${d.contract_id}/risks`} className="flex items-center gap-3 rounded-lg px-1 py-3 transition hover:bg-slate-50">
              <div className="flex w-12 shrink-0 flex-col items-center rounded-lg border border-slate-200 bg-white py-1 text-center leading-tight">
                <span className="text-[10px] font-semibold uppercase text-emerald-700">{formatDate(d.due_date).split(' ')[1]}</span>
                <span className="tabular text-base font-semibold text-navy-900">{formatDate(d.due_date).split(' ')[0]}</span>
                <span className="tabular text-[10px] text-slate-400">{d.due_date.slice(0, 4)}</span>
              </div>
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium text-navy-900">{d.title}</p>
                <p className={cn('text-xs', days < 0 ? 'text-slate-400' : days <= 90 ? 'font-medium text-amber-700' : 'text-slate-500')}>
                  {days < 0 ? `${Math.abs(days)} days ago` : days === 0 ? 'Today' : `in ${formatNumber(days)} days`}
                </p>
              </div>
              <SeverityBadge severity={d.severity} />
            </Link>
          </li>
        )
      })}
    </ul>
  )
}

function AiUsageCard({ usage }: { usage: Dashboard['ai_usage'] }) {
  const rows = [
    { label: 'LLM calls', value: formatNumber(usage.llm_calls) },
    { label: 'Tokens', value: formatNumber(usage.prompt_tokens + usage.completion_tokens) },
    { label: 'Cost', value: `$${Number(usage.cost_usd || 0).toFixed(4)}` },
    { label: 'Avg LLM latency', value: usage.avg_llm_latency_ms != null ? `${(usage.avg_llm_latency_ms / 1000).toFixed(1)} s` : 'n/a' },
    { label: 'Avg analysis time', value: usage.avg_analysis_ms != null ? `${(usage.avg_analysis_ms / 1000).toFixed(1)} s` : 'n/a' },
  ]
  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between">
        <div>
          <CardTitle>AI usage</CardTitle>
          <CardDescription>All analysis runs and chats</CardDescription>
        </div>
        <Cpu className="size-4 text-slate-400" />
      </CardHeader>
      <CardContent>
        <dl className="grid grid-cols-2 gap-3">
          {rows.map((r) => (
            <div key={r.label} className="rounded-lg bg-slate-50 px-3 py-2">
              <dt className="text-[11px] text-slate-500">{r.label}</dt>
              <dd className="tabular text-sm font-semibold text-navy-900">{r.value}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-3 text-[11px] text-slate-500">
          Prompt {formatNumber(usage.prompt_tokens)} / completion {formatNumber(usage.completion_tokens)} tokens
        </p>
      </CardContent>
    </Card>
  )
}

export default function DashboardPage() {
  const { data, error, loading, reload } = useAsync(() => api.dashboard(), [])
  const contracts = useAsync(() => api.contracts(), [])

  if (error && !data) return <><PageHeader title="Portfolio overview" /><ErrorState error={error} onRetry={reload} /></>
  if (loading && !data) {
    return (
      <>
        <PageHeader title="Portfolio overview" description="Your commercial leases at a glance." />
        <CardsSkeleton count={8} />
        <div className="mt-6 grid gap-4 lg:grid-cols-3">
          <Skeleton className="h-80 lg:col-span-2" />
          <Skeleton className="h-80" />
        </div>
      </>
    )
  }
  if (!data) return null

  if (data.contracts_under_management === 0) {
    return (
      <>
        <PageHeader title="Portfolio overview" description="Your commercial leases at a glance." />
        <EmptyState
          icon={<FileSearch />}
          title="Welcome to LeaseLens AI"
          description="Upload a lease agreement, amendments and invoices, and LeaseLens AI extracts the terms, checks every invoice against the contract and flags risks, with page references for every fact. Start with the demo portfolio of a Berlin coffee shop."
          action={
            <div className="flex flex-col items-center gap-3 sm:flex-row">
              <LoadDemoButton size="lg" onLoaded={() => contracts.reload()} />
              <Button variant="outline" size="lg" asChild>
                <Link to="/documents">Upload documents</Link>
              </Button>
            </div>
          }
          className="py-16"
        />
      </>
    )
  }

  const firstId = contracts.data?.[0]?.id
  const overpaying = toAmount(data.potential_monthly_overpayment) > 0

  return (
    <>
      <PageHeader
        title="Portfolio overview"
        description="Your commercial leases at a glance. Every figure is calculated from verified contract terms and your invoices."
        actions={
          firstId && (
            <Button variant="outline" asChild>
              <Link to={`/contracts/${firstId}/report`}>
                View report <ArrowRight />
              </Link>
            </Button>
          )
        }
      />

      {overpaying && (
        <Card className="mb-6 flex flex-col gap-3 border-red-200 bg-gradient-to-r from-red-50 to-white p-4 sm:flex-row sm:items-center">
          <div className="flex size-9 shrink-0 items-center justify-center rounded-full bg-red-100 text-red-600">
            <AlertTriangle className="size-4" />
          </div>
          <div className="flex-1 text-sm">
            <p className="font-semibold text-red-800">You may be overpaying {formatMoney(data.potential_monthly_overpayment)} per month</p>
            <p className="text-red-700/80">That is {formatMoney(data.projected_annual_overpayment)} a year if the invoices are not corrected.</p>
          </div>
          {firstId && (
            <Button variant="destructive" size="sm" asChild>
              <Link to={`/contracts/${firstId}/financial`}>
                See the evidence <ArrowRight />
              </Link>
            </Button>
          )}
        </Card>
      )}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi label="Total monthly rent" value={formatMoney(data.total_monthly_rent)} sub="Base rent + service charges in force" icon={Euro} />
        <Kpi label="Annual rental expenditure" value={formatMoney(data.annual_rental_expenditure)} sub="12 × expected monthly payment" icon={TrendingUp} />
        <Kpi
          label="Potential overpayment (monthly)"
          value={formatMoney(data.potential_monthly_overpayment)}
          sub={`${formatMoney(data.projected_annual_overpayment)} projected per year`}
          icon={Coins}
          tone={overpaying ? 'danger' : 'success'}
          to={firstId ? `/contracts/${firstId}/financial` : undefined}
        />
        <Kpi
          label="Projected annual overpayment"
          value={formatMoney(data.projected_annual_overpayment)}
          sub="If the overcharge repeats every month"
          icon={AlertTriangle}
          tone={overpaying ? 'danger' : 'success'}
          to={firstId ? `/contracts/${firstId}/financial` : undefined}
        />
        <Kpi label="Contracts under management" value={formatNumber(data.contracts_under_management)} sub={`${formatNumber(Object.values(data.documents_by_status).reduce((a, b) => a + b, 0))} documents`} icon={Building2} to="/documents" />
        <Kpi label="Flagged risks" value={formatNumber(data.flagged_risks)} sub="Risky clauses to review" icon={ShieldAlert} tone={data.flagged_risks ? 'warning' : 'success'} to={firstId ? `/contracts/${firstId}/risks` : undefined} />
        <Kpi label="Average rent per m²" value={formatMoney(data.average_rent_per_sqm)} sub="Base rent / rental area" icon={Ruler} />
        <Kpi
          label="Pending reviews"
          value={formatNumber(data.pending_reviews)}
          sub={data.pending_reviews ? 'Findings waiting for your decision' : 'Nothing waiting for you'}
          icon={UserCheck}
          tone={data.pending_reviews ? 'warning' : 'success'}
          to={firstId ? `/contracts/${firstId}/risks` : undefined}
        />
      </div>

      <div className="mt-6 grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader className="flex-row items-start justify-between">
            <div>
              <CardTitle>Financial discrepancies</CardTitle>
              <CardDescription>Expected (per contract) vs charged (per invoice), by billing period</CardDescription>
            </div>
            {overpaying && <Badge variant="danger">{formatMoney(data.potential_monthly_overpayment)} / month</Badge>}
          </CardHeader>
          <CardContent>
            <DiscrepancyChart data={data.discrepancy_chart} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="flex-row items-center justify-between">
            <div>
              <CardTitle>Upcoming deadlines</CardTitle>
              <CardDescription>Notice periods, options and rent changes</CardDescription>
            </div>
            <CalendarClock className="size-4 text-slate-400" />
          </CardHeader>
          <CardContent>
            <DeadlineList items={data.upcoming_deadlines} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Risk severity</CardTitle>
            <CardDescription>Clauses and deadlines by severity</CardDescription>
          </CardHeader>
          <CardContent>
            <RiskBreakdown breakdown={data.risk_breakdown} flagged={data.flagged_risks} />
          </CardContent>
        </Card>
        <Card className="lg:col-span-1">
          <CardHeader>
            <CardTitle>Contracts</CardTitle>
            <CardDescription>Leases under management</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            {contracts.data?.map((c) => (
              <Link key={c.id} to={`/contracts/${c.id}`} className="block rounded-lg border border-slate-200 p-3 transition hover:border-emerald-300 hover:bg-emerald-50/30">
                <div className="flex items-center justify-between gap-2">
                  <p className="truncate text-sm font-semibold text-navy-900">{c.tenant_name ?? c.title}</p>
                  {c.review_status === 'needs_review' ? <Badge variant="warning">Needs review</Badge> : <Badge variant="success">Clear</Badge>}
                </div>
                <p className="mt-0.5 truncate text-xs text-slate-500">{c.property_address}</p>
                <div className="tabular mt-2 flex items-center justify-between text-xs">
                  <span className="text-slate-600">{formatMoney(c.monthly_total)} / month</span>
                  {toAmount(c.potential_monthly_overpayment) > 0 && <span className="font-medium text-red-600">+{formatMoney(c.potential_monthly_overpayment)} overcharged</span>}
                </div>
              </Link>
            )) ?? <Skeleton className="h-20" />}
          </CardContent>
        </Card>
        <AiUsageCard usage={data.ai_usage} />
      </div>
    </>
  )
}
