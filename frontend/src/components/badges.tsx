import { AlertTriangle, Calculator, CheckCircle2, CircleDashed, CircleHelp, FileWarning, Loader2, ScrollText, ShieldAlert, Sparkles, XCircle } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Tip } from '@/components/ui/tooltip'
import { docTypeLabel } from '@/lib/format'
import type { Basis, Severity, ValidationStatus } from '@/lib/types'
import { cn } from '@/lib/utils'

const BASIS: Record<Basis, { label: string; hint: string; className: string; Icon: typeof ScrollText }> = {
  contractual_fact: {
    label: 'Contractual fact',
    hint: 'Quoted directly from your documents, with a page reference.',
    className: 'border-navy-900/15 bg-navy-900 text-white',
    Icon: ScrollText,
  },
  calculation: {
    label: 'Calculation',
    hint: 'Deterministic arithmetic over verified contract values and invoice lines.',
    className: 'border-sky-200 bg-sky-50 text-sky-800',
    Icon: Calculator,
  },
  ai_interpretation: {
    label: 'AI interpretation',
    hint: 'An assessment by the AI. A qualified adviser should confirm it before you act.',
    className: 'border-violet-200 bg-violet-50 text-violet-800',
    Icon: Sparkles,
  },
}

export function basisLabel(basis: string): string {
  return BASIS[basis as Basis]?.label ?? basis
}

export function BasisBadge({ basis, className }: { basis: Basis | string; className?: string }) {
  const meta = BASIS[basis as Basis] ?? BASIS.ai_interpretation
  return (
    <Tip content={meta.hint}>
      <Badge variant="outline" className={cn(meta.className, 'cursor-help', className)} data-basis={basis}>
        <meta.Icon />
        {meta.label}
      </Badge>
    </Tip>
  )
}

const SEVERITY: Record<Severity, { label: string; variant: 'danger' | 'warning' | 'secondary' }> = {
  high: { label: 'High', variant: 'danger' },
  medium: { label: 'Medium', variant: 'warning' },
  low: { label: 'Low', variant: 'secondary' },
}

export function SeverityBadge({ severity, className }: { severity: Severity | string; className?: string }) {
  const meta = SEVERITY[severity as Severity] ?? SEVERITY.low
  return (
    <Badge variant={meta.variant} className={className}>
      <span
        className={cn('size-1.5 rounded-full', {
          'bg-red-500': severity === 'high',
          'bg-amber-500': severity === 'medium',
          'bg-slate-400': severity !== 'high' && severity !== 'medium',
        })}
      />
      {meta.label}
    </Badge>
  )
}

const VALIDATION: Record<ValidationStatus, { label: string; variant: 'success' | 'secondary' | 'warning' | 'danger'; hint: string; Icon: typeof CheckCircle2 }> = {
  verified: { label: 'Verified', variant: 'success', hint: 'The value was found in the quoted text on the cited page.', Icon: CheckCircle2 },
  not_found: { label: 'Not found', variant: 'secondary', hint: 'This term was not found in the document.', Icon: CircleDashed },
  unsupported: { label: 'Unsupported', variant: 'warning', hint: 'A value was proposed but the quote does not support it, so it was discarded.', Icon: CircleHelp },
  invalid: { label: 'Invalid', variant: 'danger', hint: 'The extracted value failed validation (format or plausibility).', Icon: XCircle },
  conflict: { label: 'Conflict', variant: 'danger', hint: 'Different extraction methods disagree. Please check the source.', Icon: AlertTriangle },
}

export function ValidationBadge({ status, reason }: { status: ValidationStatus | string; reason?: string | null }) {
  const meta = VALIDATION[status as ValidationStatus] ?? VALIDATION.not_found
  return (
    <Tip content={reason ? `${meta.hint} (${reason})` : meta.hint}>
      <Badge variant={meta.variant} className="cursor-help" data-validation={status}>
        <meta.Icon />
        {meta.label}
      </Badge>
    </Tip>
  )
}

export function DocTypeBadge({ type }: { type: string | null }) {
  const variant = type === 'invoice' ? 'info' : type === 'amendment' ? 'violet' : type === 'lease_agreement' ? 'navy' : 'secondary'
  return <Badge variant={variant}>{docTypeLabel(type)}</Badge>
}

export function DocStatusBadge({ status }: { status: string }) {
  switch (status) {
    case 'analyzed':
      return (
        <Badge variant="success">
          <CheckCircle2 /> Analysed
        </Badge>
      )
    case 'queued':
    case 'processing':
      return (
        <Badge variant="info">
          <Loader2 className="animate-spin" /> {status === 'queued' ? 'Queued' : 'Processing'}
        </Badge>
      )
    case 'needs_review':
      return (
        <Badge variant="warning">
          <AlertTriangle /> Needs review
        </Badge>
      )
    case 'failed':
      return (
        <Badge variant="danger">
          <XCircle /> Failed
        </Badge>
      )
    case 'ocr_required':
      return (
        <Badge variant="warning">
          <FileWarning /> OCR required
        </Badge>
      )
    case 'uploaded':
      return <Badge variant="secondary">Not analysed</Badge>
    default:
      return <Badge variant="secondary">{status}</Badge>
  }
}

export function SecurityFlagBadge({ count }: { count: number }) {
  if (!count) return null
  return (
    <Tip content="Instruction-like text was found in this document (possible prompt injection). It was neutralised before reaching the AI, but please check the document.">
      <Badge variant="danger" className="cursor-help">
        <ShieldAlert /> {count} security {count === 1 ? 'flag' : 'flags'}
      </Badge>
    </Tip>
  )
}
