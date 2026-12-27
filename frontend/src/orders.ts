/** Textos y armado de una orden. Las validaciones y los costos están en backend/app/trading. */
import type { ApiError, Order, OrderSide, OrderStatus } from './api/client'
import { toPlain } from './format'

export const SIDE_NAMES: Record<OrderSide, string> = { BUY: 'Compra', SELL: 'Venta' }
export const STATUS_NAMES: Record<OrderStatus, string> = {
  prepared: 'Por aprobar', approved: 'Aprobada', captured: 'En curso', partial: 'Ejecutada en parte',
  filled: 'Ejecutada', cancelled: 'Cancelada', rejected: 'Rechazada', expired: 'Vencida',
}
export const CHECK_NAMES: Record<string, string> = {
  trading_paused: 'El paro no está activo', real_disabled: 'Las órdenes reales están habilitadas',
  limits_missing: 'Hay límites definidos', fees_missing: 'La cuenta tiene comisión registrada',
  listing_not_allowed: 'El ETF está permitido', order_limit: 'Cabe en tu máximo por orden',
  month_limit: 'Cabe en tu máximo mensual', insufficient_cash: 'Hay efectivo disponible',
  insufficient_position: 'Hay títulos disponibles', stale_price: 'El precio de referencia es reciente',
  stale_fx: 'El tipo de cambio es reciente', split_since: 'No hubo un split después',
  practice_reset_required: 'La práctica es congruente con tu cuenta',
}
export const PROPOSAL_NAMES = { CONTRIBUTION: 'Propuesta de aportación', REBALANCE: 'Propuesta de rebalanceo' }

export const OPEN: OrderStatus[] = ['prepared', 'approved', 'captured', 'partial']
export const isOpen = (order: Order) => OPEN.includes(order.status)

export interface OrderFields {
  account_id: string; listing_id: string; side: OrderSide; quantity: string; limit_price: string; valid_until: string
}
export const emptyOrder = (): OrderFields =>
  ({ account_id: '', listing_id: '', side: 'BUY', quantity: '', limit_price: '', valid_until: '' })

export function toTerms(form: OrderFields): Record<string, string> {
  const terms: Record<string, string> = {
    account_id: form.account_id, listing_id: form.listing_id, side: form.side, quantity: toPlain(form.quantity),
    limit_price: toPlain(form.limit_price),
  }
  if (form.valid_until) terms.valid_until = form.valid_until
  return terms
}

/** Reintentar lo mismo reutiliza el identificador, para no crear dos órdenes; cambiar algo lo renueva. */
export function requestIds(create: () => string = () => crypto.randomUUID()) {
  let last = ''
  let id = ''
  return {
    for(body: unknown): string {
      const content = JSON.stringify(body)
      if (content !== last) { last = content; id = create() }
      return id
    },
    done() { last = '' },
  }
}

/** Suma textos decimales de hasta 10 decimales sin punto flotante. null si alguno no es un número. */
export function sum(values: string[]): string | null {
  let total = 0n
  for (const value of values) {
    const match = /^(\d+)(?:\.(\d{1,10}))?$/.exec(toPlain(value))
    if (!match) return null
    total += BigInt(match[1]! + (match[2] ?? '').padEnd(10, '0'))
  }
  const text = total.toString().padStart(11, '0')
  return `${text.slice(0, -10)}.${text.slice(-10)}`.replace(/\.?0+$/, '') || '0'
}

export const asksCode = (error: ApiError) => error.code === 'code_required' || error.code === 'invalid_code'
