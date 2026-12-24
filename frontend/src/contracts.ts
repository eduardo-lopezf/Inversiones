/** Captura de contratos a plazo. Un estimado nunca se convierte en pago si no se marca (FR-005 de specs/002). */
import type { ContractStatus, Estimate, ScheduledPayment } from './api/client'
import { toPlain } from './format'

export const PRODUCT_NAMES = { PRLV: 'PRLV', CEDE: 'CEDE' }
export const CONTRACT_STATUS: Record<ContractStatus, string> = {
  active: 'Vigente', overdue: 'Vencido sin registrar', finished: 'Terminado',
}
export const PAYMENT_STATUS: Record<ScheduledPayment['status'], string> = {
  before_opening: 'Anterior al corte', paid: 'Pagado', cancelled: 'Sin capital', overdue: 'Falta registrar',
  expected: 'Por llegar',
}

export interface PaymentRow {
  scheduled_date: string; is_maturity: boolean; estimate: Estimate | null
  /** Solo lo marcado se registra. */
  paid: boolean; paid_on: string; principal: string; interest: string; withholding: string
}
export interface PaymentInput {
  type: 'INTEREST' | 'REDEMPTION'; trade_date: string; scheduled_date?: string
  principal?: string; interest?: string; withholding?: string
}

const proposed = (item: ScheduledPayment): PaymentRow => ({
  scheduled_date: item.scheduled_date, is_maturity: item.is_maturity, estimate: item.estimate, paid: false,
  paid_on: item.scheduled_date, principal: item.is_maturity ? item.principal : '', interest: item.estimate?.gross ?? '',
  withholding: item.estimate?.withholding ?? '',
})

/** Filas para un calendario recalculado. Lo que ya se marcó o editó no se pierde. */
export function updateRows(current: PaymentRow[], items: ScheduledPayment[]): PaymentRow[] {
  const before = new Map(current.map((row) => [row.scheduled_date, row]))
  return items.filter((item) => item.status !== 'before_opening').map((item) => {
    const row = before.get(item.scheduled_date)
    const fresh = proposed(item)
    if (!row) return fresh
    const edited = row.paid || row.paid_on !== row.scheduled_date || row.interest !== (row.estimate?.gross ?? '')
      || row.withholding !== (row.estimate?.withholding ?? '')
    return edited ? { ...row, is_maturity: item.is_maturity, estimate: item.estimate } : fresh
  })
}

export function paymentInput(data: Omit<PaymentRow, 'paid' | 'estimate' | 'is_maturity'>): PaymentInput {
  const principal = toPlain(data.principal)
  const input: PaymentInput = { type: principal ? 'REDEMPTION' : 'INTEREST', trade_date: data.paid_on }
  const optional = { scheduled_date: data.scheduled_date, principal, interest: toPlain(data.interest),
    withholding: toPlain(data.withholding) }
  for (const [field, value] of Object.entries(optional)) if (value) input[field as keyof typeof optional] = value
  return input
}

export const toPayments = (rows: PaymentRow[]): PaymentInput[] => rows.filter((row) => row.paid).map(paymentInput)

/** Mueve el punto decimal sobre el texto, sin pasar por punto flotante. */
function shift(value: string, places: number): string {
  if (!/^\d+(\.\d+)?$/.test(value)) return value
  const [whole = '', fraction = ''] = value.split('.')
  const digits = places < 0 ? whole.padStart(1 - places, '0') + fraction : whole + fraction.padEnd(places, '0')
  const point = Math.max(whole.length, places < 0 ? 1 - places : 0) + places
  const result = `${digits.slice(0, point)}.${digits.slice(point)}`.replace(/0+$/, '').replace(/\.$/, '')
  return result.replace(/^0+(?=\d)/, '') || '0'
}
/** «10» por ciento es la fracción 0.1 que espera la API. */
export const toFraction = (percent: string) => shift(percent.trim(), -2)
export const toPercent = (fraction: string) => shift(fraction, 2)

function cents(value: string): bigint | null {
  const match = /^(-?)(\d+)(?:\.(\d{1,2})0*)?$/.exec(value)
  if (!match) return null
  const amount = BigInt(match[2]! + (match[3] ?? '').padEnd(2, '0'))
  return match[1] ? -amount : amount
}

/** Lo escrito menos lo estimado; nulo si falta alguno. */
export function difference(typed: string, estimated: string | null | undefined): string | null {
  const [a, b] = [cents(toPlain(typed)), cents(estimated ?? '')]
  if (a === null || b === null) return null
  const digits = (a > b ? a - b : b - a).toString().padStart(3, '0')
  return `${a < b ? '-' : ''}${digits.slice(0, -2)}.${digits.slice(-2)}`
}
