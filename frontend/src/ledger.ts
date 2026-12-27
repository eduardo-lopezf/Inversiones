/** Qué pide cada tipo de movimiento. La validación definitiva está en backend/app/ledger/legs.py. */
import type { CapturedType, ReconciliationStatus, Transaction, TransactionType } from './api/client'
import { today, toPlain } from './format'

export const TYPE_NAMES: Record<TransactionType, string> = {
  OPENING: 'Saldo inicial', BUY: 'Compra', SELL: 'Venta', DIVIDEND: 'Dividendo', FEE: 'Comisión', TAX: 'Impuesto',
  DEPOSIT: 'Depósito', WITHDRAWAL: 'Retiro', FX_CONVERSION: 'Cambio de divisa', SPLIT: 'Split', PLACEMENT: 'Contratación',
  INTEREST: 'Interés', REDEMPTION: 'Devolución de capital', REVERSAL: 'Reversa',
}
export const MARKET_NAMES = { SIC: 'SIC', BMV: 'BMV', US: 'EE. UU.' }

export const RECONCILIATION_NAMES: Record<ReconciliationStatus, string> = {
  never: 'Nunca conciliada', balanced: 'Cuadrada', differences: 'Con diferencias', needs_review: 'Por revisar',
}

const EMPTY = {
  account_id: '', trade_date: '', settlement_date: '', listing_id: '', quantity: '', unit_price: '', opening_cost: '',
  currency: '', amount: '', to_currency: '', to_amount: '', fee: '', vat: '', withholding: '',
  fx_to_base: '', fx_date: '', fx_source: '', split_from: '', split_to: '', contract_id: '', principal: '', interest: '', scheduled_date: '', order_id: '', note: '',
}
export type Field = keyof typeof EMPTY
export type Form = Record<Field, string> & { type: CapturedType }

export const emptyForm = (): Form => ({ ...EMPTY, type: 'OPENING', trade_date: today(), currency: 'MXN' })

const FIELDS: Record<CapturedType, Field[]> = {
  OPENING: ['listing_id', 'quantity', 'opening_cost', 'amount', 'currency'],
  BUY: ['settlement_date', 'listing_id', 'quantity', 'unit_price', 'fee', 'vat', 'order_id'],
  SELL: ['settlement_date', 'listing_id', 'quantity', 'unit_price', 'fee', 'vat', 'withholding', 'order_id'],
  DIVIDEND: ['settlement_date', 'listing_id', 'amount', 'currency', 'withholding'],
  FEE: ['amount', 'currency', 'vat'],
  TAX: ['amount', 'currency'],
  DEPOSIT: ['settlement_date', 'amount', 'currency'],
  WITHDRAWAL: ['settlement_date', 'amount', 'currency'],
  FX_CONVERSION: ['settlement_date', 'amount', 'currency', 'to_amount', 'to_currency', 'fee'],
  SPLIT: ['listing_id', 'split_from', 'split_to'],
  PLACEMENT: ['contract_id', 'principal'],
  INTEREST: ['contract_id', 'interest', 'withholding', 'scheduled_date'],
  REDEMPTION: ['contract_id', 'principal', 'interest', 'withholding', 'scheduled_date'],
}
const NUMBERS = new Set<Field>([
  'quantity', 'unit_price', 'opening_cost', 'amount', 'to_amount', 'fee', 'vat', 'withholding', 'fx_to_base',
  'split_from', 'split_to', 'principal', 'interest',
])

/** Los contratos se registran en su pantalla; aquí solo se corrigen sus movimientos. */
export function typesFor(original: Transaction | null): [CapturedType, string][] {
  const allowed = (type: TransactionType) => {
    if (type === 'REVERSAL') return false
    const isPayment = type === 'INTEREST' || type === 'REDEMPTION'
    if (!original?.contract_id) return !isPayment && type !== 'PLACEMENT'
    return original.type === 'INTEREST' || original.type === 'REDEMPTION' ? isPayment : type === original.type
  }
  return (Object.entries(TYPE_NAMES) as [TransactionType, string][])
    .filter((entry): entry is [CapturedType, string] => allowed(entry[0]))
}

export function visibleFields(form: Form, listingCurrency: string | undefined): Field[] {
  if (form.type === 'OPENING' && form.contract_id) return FIELDS.PLACEMENT
  const priced = form.type === 'BUY' || form.type === 'SELL' || (form.type === 'OPENING' && form.opening_cost !== '')
  const rate: Field[] = listingCurrency === 'USD' && priced ? ['fx_to_base', 'fx_date', 'fx_source'] : []
  return [...FIELDS[form.type], ...rate]
}

export function buildInput(form: Form, listingCurrency: string | undefined): Record<string, string> {
  const input: Record<string, string> = { account_id: form.account_id, type: form.type, trade_date: form.trade_date }
  for (const field of [...visibleFields(form, listingCurrency), 'note'] as Field[]) {
    const value = NUMBERS.has(field) ? toPlain(form[field]) : form[field].trim()
    if (value) input[field] = value
  }
  // En un saldo inicial el efectivo es opcional; la moneda sola no significa nada
  if (form.type === 'OPENING' && !input.amount) delete input.currency
  return input
}

const absolute = (value: string | null | undefined) => value?.replace('-', '') ?? ''

/** Importe / títulos con 10 decimales: basta para reproducir el importe original en centavos. */
function unitPrice(amount: string, quantity: string): string {
  const scaled = (value: string) => {
    const [whole = '0', fraction = ''] = value.split('.')
    return BigInt(whole + fraction.padEnd(10, '0'))
  }
  const divisor = scaled(quantity)
  const digits = ((scaled(amount) * 10n ** 10n + divisor / 2n) / divisor).toString().padStart(11, '0')
  return `${digits.slice(0, -10)}.${digits.slice(-10)}`.replace(/\.?0+$/, '')
}

/** Recupera la captura de un movimiento registrado, para corregirlo sin escribir todo otra vez. */
export function toForm(t: Transaction): Form {
  const security = t.legs.find((leg) => leg.kind === 'SECURITY')
  const cash = t.legs.filter((leg) => leg.kind === 'CASH')
  const find = (category: string) => cash.find((leg) => leg.category === category)
  const mainCategory = t.type === 'FEE' ? 'fee' : t.type === 'TAX' ? 'withholding' : undefined
  const main = mainCategory
    ? find(mainCategory)
    : cash.find((leg) => !['fee', 'vat', 'withholding'].includes(leg.category))
  const charge = (category: string) => (category === mainCategory ? '' : absolute(find(category)?.amount))
  const contract = t.legs.find((leg) => leg.kind === 'CONTRACT')
  const trade = t.type === 'BUY' || t.type === 'SELL'
  const target = t.type === 'FX_CONVERSION' ? cash[1] : undefined
  const quantity = trade || t.type === 'OPENING' ? absolute(security?.quantity) : ''
  return {
    ...EMPTY,
    type: t.type as CapturedType, account_id: t.account_id, trade_date: t.trade_date,
    settlement_date: t.settlement_date === t.trade_date ? '' : t.settlement_date,
    listing_id: security?.listing_id ?? '', quantity,
    unit_price: trade && main?.amount ? unitPrice(absolute(main.amount), quantity) : '',
    opening_cost: security?.cost_amount ?? '',
    currency: main?.currency ?? 'MXN', amount: trade || t.contract_id ? '' : absolute(main?.amount),
    to_currency: target?.currency ?? '', to_amount: target?.amount ?? '',
    fee: charge('fee'), vat: charge('vat'), withholding: charge('withholding'),
    fx_to_base: t.fx_to_base ?? '', fx_date: t.fx_date ?? '', fx_source: t.fx_source ?? '',
    split_from: t.split_from ?? '', split_to: t.split_to ?? '', contract_id: t.contract_id ?? '',
    principal: absolute(contract?.amount), interest: t.contract_id ? absolute(find('income')?.amount) : '',
    scheduled_date: t.scheduled_date ?? '', order_id: t.order_id ?? '', note: t.note ?? '',
  }
}
