const eur = new Intl.NumberFormat('en-DE', {
  style: 'currency',
  currency: 'EUR',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})

const eurCompact = new Intl.NumberFormat('en-DE', {
  style: 'currency',
  currency: 'EUR',
  maximumFractionDigits: 0,
})

function toNumber(value: string | number | null | undefined): number | null {
  if (value === null || value === undefined || value === '') return null
  const n = typeof value === 'number' ? value : Number(value)
  return Number.isFinite(n) ? n : null
}

/** "2700.00" -> "€2,700.00" (en-DE style, matching the backend's own text). */
export function formatMoney(value: string | number | null | undefined, fallback = 'n/a'): string {
  const n = toNumber(value)
  return n === null ? fallback : eur.format(n)
}

/** Signed difference, e.g. "+€100.00" / "-€20.00" / "€0.00". */
export function formatMoneyDelta(value: string | number | null | undefined): string {
  const n = toNumber(value)
  if (n === null) return 'n/a'
  if (n === 0) return eur.format(0)
  return (n > 0 ? '+' : '-') + eur.format(Math.abs(n))
}

export function formatMoneyCompact(value: string | number | null | undefined): string {
  const n = toNumber(value)
  return n === null ? 'n/a' : eurCompact.format(n)
}

export function toAmount(value: string | number | null | undefined): number {
  return toNumber(value) ?? 0
}

const dateFmt = new Intl.DateTimeFormat('en-GB', { day: '2-digit', month: 'short', year: 'numeric', timeZone: 'UTC' })

/** "2030-06-30" -> "30 Jun 2030" */
export function formatDate(value: string | null | undefined, fallback = 'n/a'): string {
  if (!value) return fallback
  const d = new Date(value.length === 10 ? `${value}T00:00:00Z` : value)
  return Number.isNaN(d.getTime()) ? value : dateFmt.format(d)
}

const periodFmt = new Intl.DateTimeFormat('en-GB', { month: 'short', year: 'numeric', timeZone: 'UTC' })

/** "2027-02" or "2027-02-01" -> "Feb 2027" */
export function formatPeriod(value: string | null | undefined): string {
  if (!value) return 'n/a'
  const iso = value.length === 7 ? `${value}-01` : value.slice(0, 10)
  const d = new Date(`${iso}T00:00:00Z`)
  return Number.isNaN(d.getTime()) ? value : periodFmt.format(d)
}

export function daysUntil(value: string, now: Date = new Date()): number {
  const d = new Date(`${value.slice(0, 10)}T00:00:00Z`)
  const today = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate())
  return Math.round((d.getTime() - today) / 86_400_000)
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined) return 'n/a'
  return `${Math.round(value * 100)}%`
}

export function formatNumber(value: number | string | null | undefined, digits = 0): string {
  const n = toNumber(value)
  return n === null ? 'n/a' : n.toLocaleString('en-GB', { maximumFractionDigits: digits, minimumFractionDigits: digits })
}

const DOC_TYPE_LABELS: Record<string, string> = {
  lease_agreement: 'Lease agreement',
  amendment: 'Amendment',
  invoice: 'Invoice',
  service_charge_statement: 'Service charge statement',
  correspondence: 'Correspondence',
  other: 'Other',
  unknown: 'Unclassified',
}

export function docTypeLabel(type: string | null | undefined): string {
  if (!type) return 'Unclassified'
  return DOC_TYPE_LABELS[type] ?? humanize(type)
}

export function humanize(s: string): string {
  const t = s.replace(/[_-]+/g, ' ').trim()
  return t.charAt(0).toUpperCase() + t.slice(1)
}

const LANGS: Record<string, string> = { de: 'German', en: 'English' }
export function languageLabel(code: string | null | undefined): string {
  if (!code) return 'n/a'
  return LANGS[code] ?? code.toUpperCase()
}
