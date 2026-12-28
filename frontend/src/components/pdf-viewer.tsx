import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Document, Page, pdfjs } from 'react-pdf'
import 'react-pdf/dist/Page/TextLayer.css'
import 'react-pdf/dist/Page/AnnotationLayer.css'
import workerSrc from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import { AlertCircle, ChevronLeft, ChevronRight, Loader2, ZoomIn, ZoomOut } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { api } from '@/lib/api'
import { escapeHtml, findQuoteItems } from './pdf-highlight'

pdfjs.GlobalWorkerOptions.workerSrc = workerSrc

// Blob URLs per document id, so switching between documents is instant.
const blobCache = new Map<string, Promise<string>>()

function loadPdfUrl(docId: string): Promise<string> {
  let p = blobCache.get(docId)
  if (!p) {
    p = api.documentFile(docId).then((blob) => URL.createObjectURL(blob))
    p.catch(() => blobCache.delete(docId))
    blobCache.set(docId, p)
  }
  return p
}

interface Props {
  docId: string
  page: number
  quote?: string | null
  onPageChange: (page: number) => void
  onPageCount?: (n: number) => void
}

export function PdfViewer({ docId, page, quote, onPageChange, onPageCount }: Props) {
  const [url, setUrl] = useState<{ id: string; url: string }>()
  const [loadError, setLoadError] = useState<{ id: string; message: string }>()
  const [numPages, setNumPages] = useState<number>()
  const [width, setWidth] = useState(600)
  const [zoom, setZoom] = useState(1)
  const [textItems, setTextItems] = useState<{ key: string; strs: string[] }>()
  const box = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let alive = true
    loadPdfUrl(docId).then(
      (u) => alive && setUrl({ id: docId, url: u }),
      (e: unknown) => alive && setLoadError({ id: docId, message: e instanceof Error ? e.message : String(e) }),
    )
    return () => {
      alive = false
    }
  }, [docId])

  useEffect(() => {
    const el = box.current
    if (!el) return
    const ro = new ResizeObserver(([entry]) => setWidth(Math.max(280, Math.floor(entry.contentRect.width) - 32)))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  const fileUrl = url?.id === docId ? url.url : undefined
  const error = loadError?.id === docId ? loadError.message : undefined
  const safePage = numPages ? Math.min(Math.max(1, page), numPages) : page

  const pageKey = `${docId}-${safePage}`
  const matches = useMemo(
    () => (textItems?.key === pageKey ? findQuoteItems(textItems.strs, quote) : new Set<number>()),
    [textItems, pageKey, quote],
  )

  const renderer = useCallback(
    ({ str, itemIndex }: { str: string; itemIndex: number }) => (matches.has(itemIndex) ? `<mark class="ll-hl">${escapeHtml(str)}</mark>` : escapeHtml(str)),
    [matches],
  )

  const quoteKey = useMemo(() => `${docId}|${safePage}|${quote ?? ''}`, [docId, safePage, quote])
  const scrolledFor = useRef<string>('')

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex items-center justify-between gap-2 border-b border-slate-200 bg-white px-3 py-2">
        <div className="flex items-center gap-1">
          <Button variant="ghost" size="icon" aria-label="Previous page" disabled={safePage <= 1} onClick={() => onPageChange(safePage - 1)}>
            <ChevronLeft />
          </Button>
          <span className="tabular min-w-[84px] text-center text-sm text-slate-600" data-testid="pdf-page-indicator">
            Page {safePage} / {numPages ?? '…'}
          </span>
          <Button variant="ghost" size="icon" aria-label="Next page" disabled={!numPages || safePage >= numPages} onClick={() => onPageChange(safePage + 1)}>
            <ChevronRight />
          </Button>
        </div>
        <div className="flex items-center gap-1">
          <Button variant="ghost" size="icon" aria-label="Zoom out" disabled={zoom <= 0.6} onClick={() => setZoom((z) => Math.round((z - 0.2) * 10) / 10)}>
            <ZoomOut />
          </Button>
          <span className="tabular w-11 text-center text-xs text-slate-500">{Math.round(zoom * 100)}%</span>
          <Button variant="ghost" size="icon" aria-label="Zoom in" disabled={zoom >= 2} onClick={() => setZoom((z) => Math.round((z + 0.2) * 10) / 10)}>
            <ZoomIn />
          </Button>
        </div>
      </div>
      <div ref={box} className="relative min-h-0 flex-1 overflow-auto bg-slate-100/80 p-4" data-testid="pdf-scroll">
        {error ? (
          <div className="flex h-full flex-col items-center justify-center gap-2 text-center text-sm text-red-700">
            <AlertCircle className="size-5" />
            Could not load this PDF. {error}
          </div>
        ) : !fileUrl ? (
          <Skeleton className="mx-auto aspect-[1/1.414] w-full max-w-[640px] bg-white" />
        ) : (
          <Document
            key={docId}
            file={fileUrl}
            suspense={false}
            onLoadSuccess={(pdf) => {
              setNumPages(pdf.numPages)
              onPageCount?.(pdf.numPages)
            }}
            loading={
              <div className="flex h-64 items-center justify-center text-sm text-slate-500">
                <Loader2 className="mr-2 size-4 animate-spin" /> Loading PDF…
              </div>
            }
            error={<div className="p-6 text-center text-sm text-red-700">Failed to render the PDF.</div>}
            className="flex justify-center"
          >
            <Page
              key={pageKey}
              pageNumber={safePage}
              width={Math.round(width * zoom)}
              suspense={false}
              className="overflow-hidden rounded-md shadow-[0_1px_3px_rgba(15,23,42,0.12),0_8px_24px_-8px_rgba(15,23,42,0.18)]"
              onGetTextSuccess={({ items }) => {
                setTextItems({ key: pageKey, strs: items.map((it) => ('str' in it ? it.str : '')) })
              }}
              customTextRenderer={renderer}
              onRenderTextLayerSuccess={() => {
                if (scrolledFor.current === quoteKey) return
                const container = box.current
                const mark = container?.querySelector('mark.ll-hl')
                if (container && mark) {
                  scrolledFor.current = quoteKey
                  const top = mark.getBoundingClientRect().top - container.getBoundingClientRect().top + container.scrollTop
                  container.scrollTo({ top: Math.max(0, top - container.clientHeight / 3), behavior: 'smooth' })
                }
              }}
              loading={<Skeleton className="aspect-[1/1.414] bg-white" style={{ width: Math.round(width * zoom) }} />}
            />
          </Document>
        )}
      </div>
    </div>
  )
}
