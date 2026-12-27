/** Cliente de la API. Las formas siguen los contracts/api.yaml de specs/001, specs/002 y specs/003. */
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
  contract_id: string | null; contract_alias: string | null; scheduled_date: string | null; order_id: string | null
  evidence_ids: string[]; source: string; note: string | null; recorded_at: string
}
export interface Draft {
  id: string; expires_at: string; warnings: string[]; possible_duplicates: string[]; deviations: string[]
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
  revoked_at: string | null; last_used_at: string | null; can_prepare: boolean
}
export interface SecondFactor {
  active: boolean; activated_at: string | null; locked_until: string | null; recovery_codes_left: number
}
export type OrderSide = 'BUY' | 'SELL'
export type OrderMode = 'real' | 'practice'
export type OrderStatus =
  | 'prepared' | 'approved' | 'captured' | 'partial' | 'filled' | 'cancelled' | 'rejected' | 'expired'
export interface Limits {
  max_order_mxn: string; max_month_mxn: string; max_price_age_days: number; listing_ids: string[]
}
export interface Rules {
  account_id: string; currency: string; tolerance: string; allow_sells: boolean
  contribution_amount: string | null; contribution_days: number[]; targets: { listing_id: string; weight: string }[]
}
export interface TradingSettings {
  paused: boolean; real_enabled: boolean; practice: { buy_done: boolean; sell_done: boolean }
  limits: Limits | null
  usage: { mode: OrderMode; used_month_mxn: string; left_month_mxn: string | null }[]
  fees: { account_id: string; commission_rate: string; vat_rate: string }[]
  rules: Rules[]
  sale_tax_rates: { listing_id: string; country: string; rate: string; valid_from: string; source: string }[]
  contributions_due: { account_id: string; due_date: string; amount: string; currency: string }[]
}
export type ProposalKind = 'CONTRIBUTION' | 'REBALANCE'
export interface OrderCost {
  currency: string; gross: string; commission: string; vat: string; total: string; gross_mxn: string
  fx_to_base: string | null; fx_date: string | null; fx_source: string | null
}
export interface SaleEstimate {
  currency: string; gain: string | null; tax: string | null; tax_rate: string | null; tax_country: string | null
  tax_source: string | null; tax_valid_from: string | null
}
export interface ProposedOrder {
  listing_id: string; ticker: string; market: Market; side: OrderSide; quantity: string; limit_price: string
  cost: OrderCost; sale_estimate: SaleEstimate | null
}
export interface Proposal {
  kind: ProposalKind; mode: OrderMode; account_id: string; currency: string; as_of: string; amount: string | null
  prices: { listing_id: string; value: string; currency: string; date: string; source: string }[]
  fx: { rate: string; date: string; source: string } | null
  allocation: { instrument_id: string; name: string; value: string; weight: string | null; target: string; gap: string }[]
  orders: ProposedOrder[]; next_buys: ProposedOrder[]; leftover: string; notes: string[]
}
export interface Order {
  id: string; terms_id: string; mode: OrderMode; status: OrderStatus; needs_confirmation: boolean
  account_id: string; listing_id: string; ticker: string; market: Market; side: OrderSide
  quantity: string; limit_price: string; currency: string; valid_until: string
  cost: OrderCost; sale_estimate: SaleEstimate | null
  reserved_cash: string; reserved_quantity: string; available_after: { cash: string; quantity: string }
  filled_quantity: string; pending_quantity: string; transaction_ids: string[]; deviations: string[]
  issues: { code: string; message: string; blocking: boolean }[]; passed_checks: string[]
  can_capture: boolean; approved_at: string | null; prepared_by: 'user' | 'api_token'; prepared_at: string
  proposal_id: string | null; proposal_kind: ProposalKind | null; rationale: string | null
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
