import { useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router'
import { AlertTriangle, ArrowUp, Bot, Database, FileText, Info, Loader2, MessageSquareText, RotateCcw, User } from 'lucide-react'
import { BasisBadge } from '@/components/badges'
import { CitedText } from '@/components/cited-text'
import { useContracts } from '@/components/contracts-context'
import { evidenceHref, shortDocName } from '@/components/evidence'
import { PageHeader } from '@/components/states'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import { api } from '@/lib/api'
import type { ChatResponse, Citation } from '@/lib/types'
import { cn } from '@/lib/utils'

export const SUGGESTED_QUESTIONS = [
  'When does my rental contract expire?',
  'Can my landlord increase my rent?',
  'What are my maintenance obligations?',
  'Am I being overcharged?',
  'What is my current monthly rent?',
  'Which clauses should I review?',
  'What happens if I terminate my contract early?',
]

interface Message {
  id: number
  question: string
  response?: ChatResponse
  error?: string
}

function storageKey(contractId: string) {
  return `leaselens.chat.${contractId}`
}

function loadHistory(contractId: string): Message[] {
  try {
    return JSON.parse(sessionStorage.getItem(storageKey(contractId)) ?? '[]') as Message[]
  } catch {
    return []
  }
}

export function AnswerCard({ response, onCite }: { response: ChatResponse; onCite: (c: Citation) => void }) {
  const [focused, setFocused] = useState<string | null>(null)
  if (response.insufficient_evidence) {
    return (
      <div className="rounded-xl border border-amber-200 bg-amber-50 p-4" data-testid="insufficient-evidence">
        <div className="flex items-center gap-2 text-sm font-semibold text-amber-900">
          <AlertTriangle className="size-4" /> Insufficient evidence
        </div>
        <p className="mt-1.5 text-sm leading-relaxed text-amber-900/90">{response.answer}</p>
        <p className="mt-2 text-xs text-amber-800/80">LeaseLens AI only answers from your documents. It will not guess.</p>
      </div>
    )
  }
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <BasisBadge basis={response.basis} />
        <Badge variant="outline" className="text-slate-500">
          {response.mode === 'llm' ? 'AI answer, citations verified' : 'Deterministic answer'}
        </Badge>
      </div>
      <p className="text-[15px] leading-relaxed text-slate-800" data-testid="answer-text">
        <CitedText
          text={response.answer}
          citations={response.citations}
          onCite={(c) => {
            setFocused(c.id)
            onCite(c)
          }}
        />
      </p>
      {response.citations.length > 0 && (
        <div className="mt-4 border-t border-slate-100 pt-3">
          <p className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">Sources</p>
          <ol className="space-y-2">
            {response.citations.map((c) => (
              <li key={c.id}>
                <button
                  type="button"
                  onClick={() => onCite(c)}
                  className={cn(
                    'flex w-full cursor-pointer gap-3 rounded-lg border p-2.5 text-left transition hover:border-emerald-300 hover:bg-emerald-50/40',
                    focused === c.id ? 'border-emerald-300 bg-emerald-50/50' : 'border-slate-200 bg-slate-50/50',
                  )}
                  data-testid="citation-item"
                >
                  <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-emerald-100 text-[10px] font-semibold text-emerald-800 ring-1 ring-emerald-200">{c.id.slice(1)}</span>
                  <span className="min-w-0 flex-1">
                    <span className="flex flex-wrap items-center gap-1.5 text-xs font-medium text-navy-900">
                      <FileText className="size-3 text-slate-400" />
                      {shortDocName(c.document)}
                      <span className="tabular text-emerald-700">p. {c.page ?? '?'}</span>
                    </span>
                    <span lang="de" className="mt-0.5 block text-[13px] italic leading-relaxed text-slate-600">
                      &ldquo;{c.quote.replace(/\s{2,}/g, '  ')}&rdquo;
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ol>
        </div>
      )}
      {response.retrieval && response.retrieval.passages.length > 0 && (
        <details className="mt-3 rounded-lg border border-slate-100 bg-slate-50/60 px-3 py-2 text-xs text-slate-500" data-testid="retrieval">
          <summary className="flex cursor-pointer items-center gap-1.5 font-medium text-slate-600">
            <Database className="size-3" />
            Vector search: {response.retrieval.vector_store}
          </summary>
          <p className="mt-1.5">Embeddings: {response.retrieval.embeddings}. Top passages by similarity:</p>
          <ul className="mt-1 space-y-0.5 tabular">
            {response.retrieval.passages.map((p, i) => (
              <li key={i} className="flex justify-between gap-3">
                <span>{shortDocName(p.document)}, p. {p.page}</span>
                <span className="text-emerald-700">{p.score.toFixed(3)}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
      <p className="mt-3 flex items-start gap-1.5 text-[11px] leading-relaxed text-slate-400">
        <Info className="mt-px size-3 shrink-0" />
        {response.disclaimer}
      </p>
    </div>
  )
}

export default function AssistantPage() {
  const { contractId = '' } = useParams()
  const { current } = useContracts()
  const navigate = useNavigate()
  const [messages, setMessages] = useState<Message[]>(() => loadHistory(contractId))
  const [loadedFor, setLoadedFor] = useState(contractId)
  const [input, setInput] = useState('')
  const [pending, setPending] = useState(false)
  const endRef = useRef<HTMLDivElement>(null)
  const seq = useRef(Date.now())

  if (loadedFor !== contractId) {
    setLoadedFor(contractId)
    setMessages(loadHistory(contractId))
  }

  useEffect(() => {
    try {
      sessionStorage.setItem(storageKey(contractId), JSON.stringify(messages.filter((m) => m.response || m.error)))
    } catch {
      /* ignore */
    }
  }, [messages, contractId])

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages, pending])

  const ask = async (q: string) => {
    const question = q.trim()
    if (!question || pending) return
    const id = ++seq.current
    setMessages((m) => [...m, { id, question }])
    setInput('')
    setPending(true)
    try {
      const response = await api.chat(contractId, question)
      setMessages((m) => m.map((x) => (x.id === id ? { ...x, response } : x)))
    } catch (e) {
      setMessages((m) => m.map((x) => (x.id === id ? { ...x, error: e instanceof Error ? e.message : String(e) } : x)))
    } finally {
      setPending(false)
    }
  }

  const openCitation = (c: Citation) => {
    if (c.document_id) navigate(evidenceHref(contractId, c))
  }

  return (
    <>
      <PageHeader
        title="AI assistant"
        description={<>Ask questions about {current?.tenant_name ? <span className="font-medium text-slate-700">{current.tenant_name}</span> : 'this contract'}. Every answer cites the exact page it comes from.</>}
        actions={
          messages.length > 0 && (
            <Button variant="outline" size="sm" onClick={() => setMessages([])}>
              <RotateCcw /> New conversation
            </Button>
          )
        }
      />

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_300px]">
        <Card className="flex min-h-[calc(100dvh-13rem)] flex-col">
          <div className="flex-1 space-y-6 p-4 sm:p-6" aria-live="polite">
            {messages.length === 0 && (
              <div className="flex flex-col items-center py-10 text-center">
                <div className="flex size-12 items-center justify-center rounded-2xl bg-gradient-to-br from-emerald-400 to-emerald-600 text-white shadow-md shadow-emerald-900/20">
                  <MessageSquareText className="size-6" />
                </div>
                <h2 className="mt-4 text-lg font-semibold text-navy-900">What would you like to know about your lease?</h2>
                <p className="mt-1 max-w-md text-sm text-slate-500">Answers come only from your uploaded documents. If the evidence is not there, the assistant says so.</p>
                <div className="mt-6 flex max-w-2xl flex-wrap justify-center gap-2">
                  {SUGGESTED_QUESTIONS.map((q) => (
                    <button
                      key={q}
                      onClick={() => ask(q)}
                      className="cursor-pointer rounded-full border border-slate-200 bg-white px-3.5 py-1.5 text-sm text-slate-700 shadow-xs transition hover:border-emerald-300 hover:bg-emerald-50 hover:text-emerald-900"
                    >
                      {q}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {messages.map((m) => (
              <div key={m.id} className="space-y-3">
                <div className="flex justify-end gap-2">
                  <div className="max-w-[80%] rounded-2xl rounded-tr-sm bg-navy-900 px-4 py-2.5 text-sm text-white">{m.question}</div>
                  <div className="flex size-7 shrink-0 items-center justify-center rounded-full bg-slate-200 text-slate-600">
                    <User className="size-3.5" />
                  </div>
                </div>
                <div className="flex gap-2">
                  <div className="flex size-7 shrink-0 items-center justify-center rounded-full bg-emerald-600 text-white">
                    <Bot className="size-3.5" />
                  </div>
                  <div className="min-w-0 max-w-[92%] flex-1">
                    {m.response ? (
                      <AnswerCard response={m.response} onCite={openCitation} />
                    ) : m.error ? (
                      <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
                        <p className="font-medium">The assistant could not answer.</p>
                        <p className="mt-1">{m.error}</p>
                        <Button size="sm" variant="outline" className="mt-3" onClick={() => ask(m.question)}>
                          <RotateCcw /> Try again
                        </Button>
                      </div>
                    ) : (
                      <div className="space-y-2 rounded-xl border border-slate-200 bg-white p-4" data-testid="chat-loading">
                        <p className="flex items-center gap-2 text-sm text-slate-500">
                          <Loader2 className="size-4 animate-spin text-emerald-600" /> Searching your documents…
                        </p>
                        <Skeleton className="h-3 w-5/6" />
                        <Skeleton className="h-3 w-2/3" />
                      </div>
                    )}
                  </div>
                </div>
              </div>
            ))}
            <div ref={endRef} />
          </div>

          <form
            className="sticky bottom-0 border-t border-slate-200 bg-white/95 p-3 backdrop-blur sm:p-4"
            onSubmit={(e) => {
              e.preventDefault()
              void ask(input)
            }}
          >
            <div className="relative">
              <Textarea
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault()
                    void ask(input)
                  }
                }}
                placeholder="Ask about rent, deadlines, obligations…"
                rows={2}
                maxLength={1000}
                className="resize-none pr-14"
                aria-label="Your question"
              />
              <Button type="submit" size="icon" className="absolute bottom-2 right-2 rounded-full" disabled={!input.trim() || pending} aria-label="Send">
                {pending ? <Loader2 className="animate-spin" /> : <ArrowUp />}
              </Button>
            </div>
            <p className="mt-2 text-center text-[11px] text-slate-400">Not legal advice. AI interpretations should be confirmed by a qualified adviser.</p>
          </form>
        </Card>

        <aside className="space-y-4">
          <Card className="p-4">
            <p className="mb-3 text-sm font-semibold text-navy-900">Suggested questions</p>
            <div className="flex flex-col gap-1">
              {SUGGESTED_QUESTIONS.map((q) => (
                <button
                  key={q}
                  disabled={pending}
                  onClick={() => ask(q)}
                  className="cursor-pointer rounded-lg px-2.5 py-2 text-left text-sm text-slate-600 transition hover:bg-emerald-50 hover:text-emerald-900 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {q}
                </button>
              ))}
            </div>
          </Card>
          <Card className="space-y-3 p-4 text-xs leading-relaxed text-slate-600">
            <p className="text-sm font-semibold text-navy-900">How to read answers</p>
            <div className="flex items-start gap-2">
              <BasisBadge basis="contractual_fact" />
            </div>
            <p>Stated in your documents, with the quote and page.</p>
            <BasisBadge basis="calculation" />
            <p>Arithmetic over verified values, e.g. invoice vs contract.</p>
            <BasisBadge basis="ai_interpretation" />
            <p>An assessment by the AI. Have it confirmed before you act.</p>
          </Card>
        </aside>
      </div>
    </>
  )
}
