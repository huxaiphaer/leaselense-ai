import { formatDate, formatMoney, formatNumber } from './format'
import type { ExtractedField, TimelineEntry } from './types'

export const FIELD_GROUPS: Array<{ id: string; label: string; keys: string[] }> = [
  { id: 'parties', label: 'Parties', keys: ['tenant_name', 'landlord_name', 'contract_reference'] },
  { id: 'premises', label: 'Premises', keys: ['property_address', 'rental_area_sqm'] },
  { id: 'money', label: 'Money', keys: ['monthly_base_rent', 'monthly_service_charges', 'security_deposit', 'total_amount'] },
  { id: 'term', label: 'Term', keys: ['start_date', 'end_date', 'termination_notice_months', 'renewal_options', 'amendment_effective_date'] },
  {
    id: 'clauses',
    label: 'Clauses',
    keys: ['index_clause', 'rent_increase_clause', 'maintenance_responsibilities', 'tenant_obligations', 'landlord_obligations'],
  },
]

/** Group extracted fields; anything not in a known group lands in "Other". */
export function groupFields(fields: Record<string, ExtractedField>) {
  const used = new Set<string>()
  const groups = FIELD_GROUPS.map((g) => {
    const entries = g.keys.filter((k) => fields[k]).map((k) => {
      used.add(k)
      return [k, fields[k]] as const
    })
    return { ...g, entries }
  }).filter((g) => g.entries.length)
  const rest = Object.entries(fields).filter(([k]) => !used.has(k))
  if (rest.length) groups.push({ id: 'other', label: 'Other', keys: rest.map(([k]) => k), entries: rest })
  return groups
}

export function formatFieldValue(key: string, kind: string, value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === '') return 'n/a'
  switch (kind) {
    case 'money':
      return formatMoney(value)
    case 'date':
      return formatDate(String(value))
    case 'months': {
      const n = Number(value)
      return `${n} ${n === 1 ? 'month' : 'months'}`
    }
    case 'number':
      return key.includes('sqm') ? `${formatNumber(value, Number(value) % 1 ? 2 : 0)} m²` : formatNumber(value, 2)
    default:
      return String(value)
  }
}

export interface ResolvedTimeline {
  current: TimelineEntry | null
  superseded: TimelineEntry[]
  scheduled: TimelineEntry[]
}

/** Which timeline entry is in force on `refDate`, which are superseded, which are scheduled. */
export function resolveTimeline(entries: TimelineEntry[] | undefined, refDate: string): ResolvedTimeline {
  const sorted = [...(entries ?? [])].sort((a, b) => (a.effective_from ?? '').localeCompare(b.effective_from ?? ''))
  const past = sorted.filter((e) => !e.effective_from || e.effective_from <= refDate)
  const scheduled = sorted.filter((e) => e.effective_from && e.effective_from > refDate)
  const current = past.length ? past[past.length - 1] : null
  return { current, superseded: past.slice(0, -1), scheduled }
}
