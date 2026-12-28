import { describe, expect, it } from 'vitest'
import { formatFieldValue, groupFields, resolveTimeline } from '@/lib/fields'
import type { ExtractedField, TimelineEntry } from '@/lib/types'

describe('terms timeline', () => {
  const rent: TimelineEntry[] = [
    { value: '2700.00', source: 'amendment', evidence: null, effective_from: '2027-01-01' },
    { value: '2500.00', source: 'lease_agreement', evidence: null, effective_from: '2026-01-01' },
  ]

  it('treats the amendment as in force and the lease value as superseded', () => {
    const r = resolveTimeline(rent, '2027-02-01')
    expect(r.current?.value).toBe('2700.00')
    expect(r.superseded.map((e) => e.value)).toEqual(['2500.00'])
    expect(r.scheduled).toEqual([])
  })

  it('marks future changes as scheduled', () => {
    const r = resolveTimeline(rent, '2026-06-01')
    expect(r.current?.value).toBe('2500.00')
    expect(r.scheduled.map((e) => e.value)).toEqual(['2700.00'])
  })
})

describe('field formatting and grouping', () => {
  it('formats by kind', () => {
    expect(formatFieldValue('monthly_base_rent', 'money', '2500.00')).toBe('€2,500.00')
    expect(formatFieldValue('rental_area_sqm', 'number', '120.00')).toBe('120 m²')
    expect(formatFieldValue('termination_notice_months', 'months', 6)).toBe('6 months')
    expect(formatFieldValue('end_date', 'date', '2030-12-31')).toBe('31 Dec 2030')
    expect(formatFieldValue('x', 'money', null)).toBe('n/a')
  })

  it('groups known fields and keeps unknown ones under Other', () => {
    const f = (label: string): ExtractedField => ({ label, kind: 'text', value: 'v', page: 1, quote: 'q', validation_status: 'verified', reason: null, confidence: 1, method: 'rules' })
    const groups = groupFields({ tenant_name: f('Tenant'), monthly_base_rent: f('Rent'), weird_field: f('Weird') })
    expect(groups.map((g) => g.label)).toEqual(['Parties', 'Money', 'Other'])
  })
})
