import { describe, expect, it } from 'vitest'
import { daysUntil, formatDate, formatMoney, formatMoneyDelta, formatPeriod } from '@/lib/format'

describe('money formatting (en-DE style, matches backend text)', () => {
  it('formats decimal strings from the API', () => {
    expect(formatMoney('2700.00')).toBe('€2,700.00')
    expect(formatMoney('36600')).toBe('€36,600.00')
    expect(formatMoney('22.5')).toBe('€22.50')
    expect(formatMoney(0)).toBe('€0.00')
  })

  it('never invents a value for missing data', () => {
    expect(formatMoney(null)).toBe('n/a')
    expect(formatMoney(undefined)).toBe('n/a')
    expect(formatMoney('not a number')).toBe('n/a')
    expect(formatMoney(null, 'Not stated')).toBe('Not stated')
  })

  it('signs differences', () => {
    expect(formatMoneyDelta('100.00')).toBe('+€100.00')
    expect(formatMoneyDelta('-20.5')).toBe('-€20.50')
    expect(formatMoneyDelta('0.00')).toBe('€0.00')
  })
})

describe('dates', () => {
  it('formats ISO dates without timezone drift', () => {
    expect(formatDate('2030-06-30')).toBe('30 Jun 2030')
    expect(formatPeriod('2027-02')).toBe('Feb 2027')
    expect(formatPeriod('2027-02-01')).toBe('Feb 2027')
  })

  it('counts days until a deadline', () => {
    expect(daysUntil('2027-01-01', new Date('2026-12-28T15:00:00Z'))).toBe(4)
    expect(daysUntil('2026-12-27', new Date('2026-12-28T15:00:00Z'))).toBe(-1)
  })
})
