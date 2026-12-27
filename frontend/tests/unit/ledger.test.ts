import { describe, expect, it } from 'vitest'
import type { Leg, Transaction } from '../../src/api/client'
import { buildInput, emptyForm, visibleFields, toForm, typesFor } from '../../src/ledger'

const leg = (data: Partial<Leg>): Leg => ({
  kind: 'CASH', category: 'principal', listing_id: null, market: null, ticker: null, quantity: null,
  currency: null, amount: null, cost_amount: null, ...data,
})
const movement = (data: Partial<Transaction>): Transaction => ({
  id: 't', account_id: 'a', type: 'BUY', trade_date: '2026-01-05', settlement_date: '2026-01-07', legs: [],
  fx_to_base: null, fx_date: null, fx_source: null, split_from: null, split_to: null, reverses_id: null,
  reversed_by_id: null, replaces_id: null, contract_id: null, contract_alias: null, scheduled_date: null, order_id: null, evidence_ids: [], source: 'manual', note: null, recorded_at: '', ...data,
})

describe('campos por tipo', () => {
  it('pide tipo de cambio solo en USD', () => {
    const form = { ...emptyForm(), type: 'BUY' as const }
    expect(visibleFields(form, 'MXN')).not.toContain('fx_to_base')
    expect(visibleFields(form, 'USD')).toContain('fx_to_base')
  })
  it('en un saldo inicial en USD solo lo pide si se conoce el costo', () => {
    const form = { ...emptyForm(), type: 'OPENING' as const }
    expect(visibleFields(form, 'USD')).not.toContain('fx_to_base')
    expect(visibleFields({ ...form, opening_cost: '100' }, 'USD')).toContain('fx_to_base')
  })
})

describe('buildInput', () => {
  it('no envía lo vacío ni lo que quedó de otro tipo', () => {
    const form = { ...emptyForm(), account_id: 'a', type: 'DEPOSIT' as const, trade_date: '2026-01-05',
      currency: 'MXN', amount: '1,000', quantity: '9' }
    expect(buildInput(form, undefined)).toEqual(
      { account_id: 'a', type: 'DEPOSIT', trade_date: '2026-01-05', currency: 'MXN', amount: '1000' })
  })
  it('conserva la orden de una compra y la omite en lo demás', () => {
    const form = { ...emptyForm(), account_id: 'a', type: 'BUY' as const, order_id: 'o' }
    expect(buildInput(form, 'MXN')).toHaveProperty('order_id', 'o')
    expect(buildInput({ ...form, type: 'DEPOSIT' }, 'MXN')).not.toHaveProperty('order_id')
    expect(toForm(movement({ order_id: 'o' })).order_id).toBe('o')
  })
  it('omite la moneda del saldo inicial sin efectivo', () => {
    const form = { ...emptyForm(), account_id: 'a', trade_date: '2026-01-05', listing_id: 'l', quantity: '1',
      currency: 'MXN' }
    expect(buildInput(form, 'MXN')).not.toHaveProperty('currency')
  })
})

describe('toForm', () => {
  it('recupera la captura de una compra', () => {
    const form = toForm(movement({ note: 'x', legs: [
      leg({ kind: 'SECURITY', listing_id: 'l', quantity: '3' }), leg({ currency: 'MXN', amount: '-100' }),
      leg({ category: 'fee', currency: 'MXN', amount: '-1.5' }), leg({ category: 'vat', currency: 'MXN', amount: '-0.24' }),
    ] }))
    expect(form).toMatchObject({ listing_id: 'l', quantity: '3', unit_price: '33.3333333333', fee: '1.5', vat: '0.24',
      settlement_date: '2026-01-07', note: 'x' })
  })
  it('recupera un cambio de divisa', () => {
    const form = toForm(movement({ type: 'FX_CONVERSION', legs: [
      leg({ category: 'conversion', currency: 'MXN', amount: '-1800' }),
      leg({ category: 'conversion', currency: 'USD', amount: '100' }),
    ] }))
    expect(form).toMatchObject({ currency: 'MXN', amount: '1800', to_currency: 'USD', to_amount: '100' })
  })
  it('distingue una comisión de su IVA', () => {
    const form = toForm(movement({ type: 'FEE', legs: [
      leg({ category: 'fee', currency: 'MXN', amount: '-10' }), leg({ category: 'vat', currency: 'MXN', amount: '-1.6' }),
    ] }))
    expect(form).toMatchObject({ amount: '10', fee: '', vat: '1.6' })
  })
  it('conserva el costo desconocido como vacío', () => {
    const form = toForm(movement({ type: 'OPENING', legs: [
      leg({ kind: 'SECURITY', category: 'opening', listing_id: 'l', quantity: '3' }) ] }))
    expect(form).toMatchObject({ quantity: '3', opening_cost: '', amount: '' })
  })
})

describe('movimientos de contratos', () => {
  const payment = movement({ type: 'REDEMPTION', trade_date: '2026-04-16', settlement_date: '2026-04-16',
    contract_id: 'c', scheduled_date: '2026-04-16', legs: [
      leg({ kind: 'CONTRACT', currency: 'MXN', amount: '-100000' }), leg({ currency: 'MXN', amount: '100000' }),
      leg({ category: 'income', currency: 'MXN', amount: '2527.78' }),
      leg({ category: 'withholding', currency: 'MXN', amount: '-224.38' }),
    ] })

  it('corregir sin cambios envía los mismos datos', () => {
    expect(buildInput(toForm(payment), undefined)).toEqual({
      account_id: 'a', type: 'REDEMPTION', trade_date: '2026-04-16', contract_id: 'c', principal: '100000',
      interest: '2527.78', withholding: '224.38', scheduled_date: '2026-04-16' })
  })
  it('un corte con contrato no pide efectivo ni ETF', () => {
    const form = toForm(movement({ type: 'OPENING', settlement_date: '2026-01-05', contract_id: 'c', legs: [
      leg({ kind: 'CONTRACT', category: 'opening', currency: 'MXN', amount: '700' })] }))
    expect(buildInput(form, undefined)).toEqual(
      { account_id: 'a', type: 'OPENING', trade_date: '2026-01-05', contract_id: 'c', principal: '700' })
  })
  it('solo ofrece los tipos que corresponden', () => {
    expect(typesFor(null).map(([type]) => type)).not.toContain('PLACEMENT')
    expect(typesFor(payment).map(([type]) => type)).toEqual(['INTEREST', 'REDEMPTION'])
    expect(typesFor(movement({ type: 'PLACEMENT', contract_id: 'c' })).map(([type]) => type)).toEqual(['PLACEMENT'])
  })
})
