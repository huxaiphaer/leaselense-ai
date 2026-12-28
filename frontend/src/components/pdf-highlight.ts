/** Pure helpers for locating a quote inside a PDF page's text items (unit-tested). */

export function normalizeText(s: string): string {
  return s
    .normalize('NFKC')
    .replace(/[\u00ad]/g, '')
    .replace(/[\u2018\u2019\u201a\u201b]/g, "'")
    .replace(/[\u201c\u201d\u201e\u201f]/g, '"')
    .replace(/[\u2010-\u2015]/g, '-')
    .replace(/\s+/g, ' ')
    .trim()
    .toLowerCase()
}

/**
 * Returns the indices of text items that make up `quote`.
 * Items are joined with single spaces (as pdf.js splits runs), and the quote is looked up in full;
 * if not found, its head and tail are tried so partial matches across odd line breaks still light up.
 */
export function findQuoteItems(items: string[], quote: string | null | undefined): Set<number> {
  const out = new Set<number>()
  if (!quote) return out
  const q = normalizeText(quote)
  if (q.length < 3) return out

  const spans: Array<{ start: number; end: number }> = []
  let text = ''
  items.forEach((raw) => {
    const t = normalizeText(raw)
    if (!t) {
      spans.push({ start: -1, end: -1 })
      return
    }
    if (text.length) text += ' '
    const start = text.length
    text += t
    spans.push({ start, end: text.length })
  })

  const mark = (from: number, to: number) => {
    spans.forEach((s, i) => {
      if (s.start >= 0 && s.start < to && s.end > from) out.add(i)
    })
  }

  const tryFind = (needle: string) => {
    if (needle.length < 8 && needle !== q) return false
    const at = text.indexOf(needle)
    if (at >= 0) {
      mark(at, at + needle.length)
      return true
    }
    return false
  }

  if (tryFind(q)) return out
  // Fallbacks: head and tail of the quote (handles hyphenation or a stray character mid-quote).
  const n = Math.min(60, Math.floor(q.length / 2))
  if (n >= 12) {
    tryFind(q.slice(0, n))
    tryFind(q.slice(-n))
  }
  return out
}

export function escapeHtml(s: string): string {
  return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')
}
