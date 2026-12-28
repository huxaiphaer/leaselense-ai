export type Money = string // decimal string from the API, e.g. "2700.00"

export type Basis = 'contractual_fact' | 'calculation' | 'ai_interpretation'
export type Severity = 'high' | 'medium' | 'low'
export type FindingStatus = 'open' | 'pending_review' | 'approved' | 'rejected'
export type ValidationStatus = 'verified' | 'not_found' | 'unsupported' | 'invalid' | 'conflict'

export interface Evidence {
  document_id: string | null
  document: string
  doc_type?: string | null
  field?: string | null
  page: number | null
  quote: string
  verified?: boolean
}

export interface Deadline {
  id: string
  title: string
  due_date: string
  severity: Severity
  contract_id: string
}

export interface DiscrepancyPoint {
  contract: string
  period: string
  invoice: string
  expected: Money
  charged: Money
  overpayment: Money
}

export interface AiUsage {
  llm_calls: number
  prompt_tokens: number
  completion_tokens: number
  cost_usd: string
  avg_llm_latency_ms: number | null
  avg_analysis_ms: number | null
}

export interface Dashboard {
  contracts_under_management: number
  total_monthly_rent: Money
  annual_rental_expenditure: Money
  potential_monthly_overpayment: Money
  projected_annual_overpayment: Money
  average_rent_per_sqm: Money | null
  flagged_risks: number
  pending_reviews: number
  upcoming_deadlines: Deadline[]
  risk_breakdown: Partial<Record<Severity, number>>
  discrepancy_chart: DiscrepancyPoint[]
  documents_by_status: Record<string, number>
  ai_usage: AiUsage
}

export interface ContractSummary {
  id: string
  title: string
  reference: string | null
  tenant_name: string | null
  landlord_name: string | null
  property_address: string | null
  review_status: string
  document_count: number
  monthly_total: Money | null
  potential_monthly_overpayment: Money | null
  open_risks: number
  updated_at: string
}

export interface SecurityFlag {
  [key: string]: unknown
}

export type DocumentStatus =
  | 'uploaded'
  | 'queued'
  | 'processing'
  | 'analyzed'
  | 'failed'
  | 'ocr_required'
  | string

export interface DocumentOut {
  id: string
  contract_id: string | null
  filename: string
  doc_type: string | null
  doc_type_confidence: number | null
  language: string | null
  page_count: number
  size_bytes: number
  ocr_required: boolean
  status: DocumentStatus
  progress: number
  progress_message: string | null
  error: string | null
  security_flags: SecurityFlag[]
  created_at: string
  analyzed_at: string | null
}

export interface ExtractedField {
  label: string
  kind: string
  value: string | number | null
  source_document_id?: string | null
  source_document?: string | null
  page: number | null
  quote: string | null
  validation_status: ValidationStatus
  reason: string | null
  rejected_value?: unknown
  confidence: number | null
  method: string | null
  alternatives?: unknown[]
}

export interface TraceStep {
  ms: number
  node: string
  status: string
  llm_calls: number
}

export interface DocumentDetail extends DocumentOut {
  fields: Record<string, ExtractedField>
  extraction_method?: string | null
  last_run?: {
    id: string
    status: string
    trace: TraceStep[]
    latency_ms: number | null
    error: string | null
  } | null
}

export interface TermValue {
  value: string | number
  evidence: Evidence | null
}

export interface TimelineEntry {
  value: string | number
  source: string
  evidence: Evidence | null
  effective_from: string | null
  effective_evidence?: Evidence | null
}

export interface Terms {
  static: Record<string, TermValue>
  timeline: Record<string, TimelineEntry[]>
}

export interface InvoiceLine {
  item: string
  status: 'match' | 'overcharged' | 'undercharged' | string
  charged: Money | null
  expected: Money | null
  difference: Money | null
}

export interface InvoiceComparison {
  document_id: string
  invoice_number: string | null
  billing_period: string | null
  expected_total: Money | null
  charged_total: Money | null
  monthly_overpayment: Money | null
  annual_impact: Money | null
  lines: InvoiceLine[]
}

export interface CurrentTerms {
  reference_date: string | null
  monthly_base_rent: Money | null
  monthly_service_charges: Money | null
  monthly_total: Money | null
  annual_total: Money | null
  rent_per_sqm: Money | null
  rental_area_sqm: Money | null
  evidence: Record<string, Evidence>
  scheduled: TimelineEntry[]
  superseded: TimelineEntry[]
}

export interface Financial {
  current: CurrentTerms | null
  invoices: InvoiceComparison[]
  latest_invoice: InvoiceComparison | null
  total_overpaid_to_date: Money | null
  projected_annual_impact: Money | null
  potential_monthly_overpayment: Money | null
}

export interface FinancialAnalysis extends Financial {
  contract_id: string
  terms: Terms
  findings: Finding[]
}

export interface ReportFact {
  label: string
  value: string
  evidence: Evidence | null
}

export interface Report {
  contract_id?: string
  title?: string
  facts: ReportFact[]
  disclaimer: string
  generated_at: string | null
  pending_review: number
  summary_source: string | null
  recommendations: string[]
  executive_summary: string
}

export interface ContractDetail extends ContractSummary {
  terms: Terms | null
  financial: Financial | null
  report: Report | null
  documents: DocumentOut[]
  fields: Record<string, ExtractedField>
}

export interface Finding {
  id: string
  contract_id: string | null
  document_id: string | null
  kind: string
  severity: Severity
  basis: Basis
  title: string
  description: string
  amount: Money | null
  annual_impact: Money | null
  due_date: string | null
  confidence: number
  evidence: Evidence[]
  requires_review: boolean
  status: FindingStatus
  review_note: string | null
  reviewed_at: string | null
}

export interface Citation {
  id: string
  document_id: string | null
  document: string
  page: number | null
  quote: string
  kind?: string
  doc_type?: string | null
}

export interface ChatResponse {
  answer: string
  citations: Citation[]
  insufficient_evidence: boolean
  basis: Basis | string
  mode: 'llm' | 'deterministic'
  disclaimer: string
  usage: Record<string, unknown>
  retrieval?: {
    vector_store: string
    embeddings: string
    passages: { document: string; page: number; score: number }[]
  }
}

export interface AnalyzeResponse {
  document_id: string
  status: string
  run_id: string | null
  message: string
}

export interface SessionUser {
  email: string
  name: string
  organisation: string
}
