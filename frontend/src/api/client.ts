/** Cliente de la API. Las formas siguen los contracts/api.yaml de specs/001 y specs/002. */
import { ref } from 'vue'

export type Market = 'SIC' | 'BMV' | 'US'
export type CapturedType =
  | 'OPENING' | 'BUY' | 'SELL' | 'DIVIDEND' | 'FEE' | 'TAX' | 'DEPOSIT' | 'WITHDRAWAL' | 'FX_CONVERSION' | 'SPLIT'
  | 'PLACEMENT' | 'INTEREST' | 'REDEMPTION'
export type TransactionType = CapturedType | 'REVERSAL'

export type ReconciliationStatus = 'never' | 'balanced' | 'differences' | 'needs_review'

export interface Account {
  id: string; institution_code: string; alias: string; masked_number: string | null
  reconciliation_status: ReconciliationStatus
}
export interface Evidence { id: string; media_type: string; size_bytes: number; original_name: string }
export interface ReconciliationItem {
  kind: 'SECURITY' | 'CASH_TOTAL' | 'CASH_AVAILABLE' | 'CONTRACT' | 'CONTRACT_UNKNOWN'
  listing_id: string | null; contract_id: string | null; currency: string | null
  label: string; observed: string | null; calculated: string; difference: string
}
export interface Reconciliation {
  id: string; account_id: string; as_of: string; status: Exclude<ReconciliationStatus, 'never'>
  observed_at: string; evidence_id: string | null; items: ReconciliationItem[]
}
export interface Listing { id: string; market: Market; ticker: string; currency: string }
export interface Instrument { id: string; name: string; isin: string | null; listings: Listing[] }
export interface Leg {
  kind: 'SECURITY' | 'CASH' | 'CONTRACT'; category: string; listing_id: string | null; market: Market | null
  ticker: string | null; quantity: string | null; currency: string | null; amount: string | null
  cost_amount: string | null
}
export interface Transaction {
  id: string; account_id: string; type: TransactionType; trade_date: string; settlement_date: string; legs: Leg[]
  fx_to_base: string | null; fx_date: string | null; fx_source: string | null
  split_from: string | null; split_to: string | null
  reverses_id: string | null; reversed_by_id: string | null; replaces_id: string | null
  contract_id: string | null; contract_alias: string | null; scheduled_date: string | null
  evidence_ids: string[]; source: string; note: string | null; recorded_at: string
}
export interface Draft {
  id: string; expires_at: string; warnings: string[]; possible_duplicates: string[]
  effect: {
    positions: {
      listing_id: string; ticker: string; market: Market; currency: string
      quantity_before: string; quantity_after: string; cost_before: string | null; cost_after: string | null
    }[]
    cash: { currency: string; total_before: string; total_after: string }[]
    contracts: {
      contract_id: string | null; alias: string; currency: string; principal_before: string; principal_after: string
      interest: string; withholding: string
    }[]
  }
}
export type Product = 'PRLV' | 'CEDE'
export type ContractStatus = 'active' | 'overdue' | 'finished'
export interface ContractTerms {
  annual_rate: string; start_date: string; payment_dates: string[]; interest_basis: number; withholding_basis: number
}
export interface Estimate { gross: string; withholding: string | null; net: string | null }
export interface ScheduledPayment {
  scheduled_date: string; status: 'before_opening' | 'paid' | 'cancelled' | 'overdue' | 'expected'
  is_maturity: boolean; principal: string; estimate: Estimate | null
  paid: {
    paid_on: string; principal: string; gross: string; withholding: string; net: string
    gross_difference: string | null; withholding_difference: string | null
  } | null
}
export interface Contract {
  id: string; account_id: string; product: Product; alias: string; masked_number: string | null; currency: string
  status: ContractStatus; principal: string; initial_principal: string; terms: ContractTerms; maturity_date: string
  history_complete: boolean; accrued_interest: string; missing: string[]; schedule: ScheduledPayment[]
}
export interface CalendarItem extends ScheduledPayment {
  contract_id: string; alias: string; product: Product; account_id: string
}
export interface PaymentCalendar {
  from: string; to: string; currency: string; missing: string[]; overdue: CalendarItem[]; items: CalendarItem[]
  totals: { principal: string; gross: string; withholding: string | null; net: string | null }
}
export interface InterestAmounts { gross: string; withholding: string; net: string }
export interface Interest {
  from: string; to: string; currency: string; total: InterestAmounts
  items: (InterestAmounts & { contract_id: string; alias: string; product: Product; year: number })[]
  years: (InterestAmounts & { year: number })[]
}
export interface TaxCertificate {
  id: string; account_id: string; year: number; currency: string; nominal_interest: string; withholding: string
  recorded_interest: string; recorded_withholding: string; interest_difference: string; withholding_difference: string
  history_complete: boolean; evidence_id: string | null
}
export interface WithholdingRate { country: string; year: number; rate: string; source: string; shared: boolean }
export interface Quote { value: string; date: string; source: string; stale: boolean }
export interface ListingQuote extends Quote { listing_id: string }
export interface IncomeTotal { currency: string; gross: string; withholding: string; net: string }
export interface Income {
  from: string; to: string; totals: IncomeTotal[]
  items: (IncomeTotal & { listing_id: string; name: string; ticker: string; market: Market })[]
}
export interface Position {
  account_id: string; listing_id: string; name: string; market: Market; ticker: string; currency: string
  quantity: string; cost: string | null; cost_mxn: string | null; value: string | null; value_mxn: string | null
  realized_gain: string | null; realized_gain_mxn: string | null
  realized_asset_effect_mxn: string | null; realized_fx_effect_mxn: string | null
  unrealized_gain_mxn: string | null; unrealized_return_pct: string | null
  asset_effect_mxn: string | null; fx_effect_mxn: string | null
  price: Quote | null; fx: Quote | null
}
export interface Portfolio {
  as_of: string; complete: boolean; missing: string[]; total_mxn: string; includes_cash: boolean
  securities_mxn: string; fixed_income_mxn: string; cash_mxn: string
  cost_mxn: string | null; unrealized_gain_mxn: string | null; unrealized_return_pct: string | null
  fx: Quote | null
  positions: Position[]
  exposure: {
    instrument_id: string; name: string; value_mxn: string | null; share_pct: string | null
    listings: { listing_id: string; market: Market; ticker: string; value_mxn: string | null }[]
  }[]
  cash: { account_id: string; currency: string; total: string; available: string; value_mxn: string | null }[]
  contracts: {
    contract_id: string; account_id: string; product: Product; alias: string; status: ContractStatus; currency: string
    principal: string; value_mxn: string; accrued_interest: string; maturity_date: string
  }[]
  reconciliation: { account_id: string; alias: string; status: ReconciliationStatus; as_of: string | null }[]
}
export interface ApiToken {
  id: string; name: string; scope: 'read'; created_at: string; expires_at: string
  revoked_at: string | null; last_used_at: string | null
}
export interface AuditEvent {
  id: string; actor_type: 'user' | 'api_token' | 'system'; actor_id: string | null
  action: string; target: string | null; outcome: 'ok' | 'denied'; occurred_at: string
}

export class ApiError extends Error {
  constructor(
    readonly status: number, readonly code: string, title: string,
    readonly detail = '', readonly fields: Record<string, string> = {},
  ) { super(title) }
}

/** null: aún no se sabe. */
export const signedIn = ref<boolean | null>(null)

export async function api<T>(method: string, path: string, body?: unknown): Promise<T> {
  let response: Response
  const payload: RequestInit =
    body === undefined ? {}
    : body instanceof FormData ? { body }
    : { body: JSON.stringify(body), headers: { 'Content-Type': 'application/json' } }
  try {
    response = await fetch(`/api/v1${path}`, { method, ...payload })
  } catch {
    throw new ApiError(0, 'offline', 'No hay conexión con la aplicación', 'Comprueba que siga encendida.')
  }
  if (response.ok) {
    signedIn.value = !(method === 'DELETE' && path === '/session')
    return (response.status === 204 ? undefined : await response.json()) as T
  }
  if (response.status === 401) signedIn.value = false
  const problem = await response.json().catch(() => ({}))
  throw new ApiError(
    response.status, problem.code ?? 'unknown', problem.title ?? 'No se pudo completar la solicitud',
    problem.detail, problem.fields,
  )
}

export function query(params: Record<string, string>): string {
  const filled = Object.entries(params).filter(([, value]) => value !== '')
  return filled.length ? `?${new URLSearchParams(filled)}` : ''
}

export const asApiError = (error: unknown): ApiError =>
  error instanceof ApiError ? error : new ApiError(0, 'unknown', 'Ocurrió un error inesperado')
