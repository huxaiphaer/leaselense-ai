import { Fragment } from 'react'
import { Tip } from '@/components/ui/tooltip'
import type { Citation } from '@/lib/types'
import { truncate } from './evidence'

const MARKER = /\[(S\d+)\]/g

export interface Segment {
  type: 'text' | 'cite'
  value: string
}

/** Split "foo [S1][S2] bar" into text and citation segments. */
export function splitCitations(text: string): Segment[] {
  const out: Segment[] = []
  let last = 0
  for (const m of text.matchAll(MARKER)) {
    const idx = m.index ?? 0
    if (idx > last) out.push({ type: 'text', value: text.slice(last, idx) })
    out.push({ type: 'cite', value: m[1] })
    last = idx + m[0].length
  }
  if (last < text.length) out.push({ type: 'text', value: text.slice(last) })
  return out
}

/** Renders an answer with inline [S1] markers as small clickable citation chips. */
export function CitedText({ text, citations, onCite }: { text: string; citations: Citation[]; onCite?: (c: Citation) => void }) {
  const byId = new Map(citations.map((c) => [c.id, c]))
  return (
    <>
      {splitCitations(text).map((seg, i) => {
        if (seg.type === 'text') return <Fragment key={i}>{seg.value}</Fragment>
        const c = byId.get(seg.value)
        const n = seg.value.slice(1)
        if (!c) {
          return (
            <sup key={i} className="mx-0.5 text-[10px] text-slate-400">
              [{n}]
            </sup>
          )
        }
        return (
          <Tip key={i} content={<span><span className="font-medium">{c.document}, p. {c.page ?? '?'}</span><br /><span className="italic">&ldquo;{truncate(c.quote, 200)}&rdquo;</span></span>}>
            <button
              type="button"
              onClick={() => onCite?.(c)}
              aria-label={`Source ${n}: ${c.document}, page ${c.page ?? 'unknown'}`}
              data-testid="citation-chip"
              className="mx-0.5 inline-flex h-[18px] min-w-[18px] -translate-y-px cursor-pointer items-center justify-center rounded-full bg-emerald-100 px-1 align-middle text-[10px] font-semibold text-emerald-800 ring-1 ring-emerald-200 transition hover:bg-emerald-600 hover:text-white"
            >
              {n}
            </button>
          </Tip>
        )
      })}
    </>
  )
}
