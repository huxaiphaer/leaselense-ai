import { describe, expect, it } from 'vitest'
import { escapeHtml, findQuoteItems } from '@/components/pdf-highlight'

describe('quote highlighting in the PDF text layer', () => {
  const items = ['§ 3 Miete und Nebenkosten', '(1) Die monatliche Grundmiete (netto kalt) beträgt 2.500,00 €', 'zuzüglich gesetzlicher Umsatzsteuer.', '(2) Für die Betriebskosten zahlt der Mieter', 'eine monatliche Nebenkostenvorauszahlung von 350,00 €.', '(3) Über die Vorauszahlungen']

  it('marks every text item that the quote spans, across line breaks', () => {
    const hit = findQuoteItems(items, 'Für die Betriebskosten zahlt der Mieter eine monatliche Nebenkostenvorauszahlung von 350,00 €.')
    expect([...hit].sort()).toEqual([3, 4])
  })

  it('tolerates whitespace differences (invoice table columns)', () => {
    const hit = findQuoteItems(['Grundmiete Februar 2027', '2.800,00 €', '350,00 €'], 'Grundmiete Februar 2027                     2.800,00 €')
    expect([...hit].sort()).toEqual([0, 1])
  })

  it('returns nothing without a quote', () => {
    expect(findQuoteItems(items, null).size).toBe(0)
    expect(findQuoteItems(items, 'Kaution').size).toBe(0)
  })

  it('escapes HTML from the document', () => {
    expect(escapeHtml('<b>&"')).toBe('&lt;b&gt;&amp;&quot;')
  })
})
