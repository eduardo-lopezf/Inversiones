import { describe, expect, it } from 'vitest'
import type { ScheduledPayment } from '../../src/api/client'
import { difference, toFraction, toPayments, toPercent, updateRows } from '../../src/contracts'

const item = (scheduled_date: string, gross: string, data: Partial<ScheduledPayment> = {}): ScheduledPayment => ({
  scheduled_date, status: 'overdue', is_maturity: false, principal: '0',
  estimate: { gross, withholding: '91.73', net: null }, paid: null, ...data,
})
const february = item('2026-02-15', '930')
const march = item('2026-03-15', '840')
const maturity = item('2026-04-15', '930', { is_maturity: true, principal: '120000' })

describe('tabla de pagos', () => {
  it('llega prellenada, pero sin ningún pago marcado', () => {
    const rows = updateRows([], [february, maturity])
    expect(rows.map((r) => [r.paid, r.paid_on, r.interest, r.withholding, r.principal])).toEqual([
      [false, '2026-02-15', '930', '91.73', ''], [false, '2026-04-15', '930', '91.73', '120000'],
    ])
    expect(toPayments(rows)).toEqual([])
  })

  it('solo envía lo marcado, con capital en el vencimiento', () => {
    const rows = updateRows([], [february, march, maturity])
    rows[0]!.paid = rows[2]!.paid = true
    rows[0]!.interest = '1,930.50'
    rows[0]!.withholding = ''
    expect(toPayments(rows)).toEqual([
      { type: 'INTEREST', trade_date: '2026-02-15', scheduled_date: '2026-02-15', interest: '1930.50' },
      { type: 'REDEMPTION', trade_date: '2026-04-15', scheduled_date: '2026-04-15', principal: '120000',
        interest: '930', withholding: '91.73' },
    ])
  })

  it('en el vencimiento sin capital solo registra el interés', () => {
    const rows = updateRows([], [maturity])
    Object.assign(rows[0]!, { paid: true, principal: '' })
    expect(toPayments(rows)[0]).toMatchObject({ type: 'INTEREST', interest: '930' })
  })

  it('al recalcular conserva lo editado o marcado y actualiza lo demás', () => {
    const rows = updateRows([], [february, march, maturity])
    rows[0]!.interest = '931'
    rows[1]!.paid = true
    const next = updateRows(rows, [item('2026-02-15', '800'), item('2026-03-15', '700'), item('2026-04-15', '800')])
    expect(next.map((r) => [r.interest, r.estimate?.gross, r.paid])).toEqual([
      ['931', '800', false], ['840', '700', true], ['800', '800', false],
    ])
  })

  it('quita las fechas anteriores al corte', () => {
    expect(updateRows([], [item('2026-02-15', '1', { status: 'before_opening', estimate: null }), march])).toHaveLength(1)
  })

  it('deja vacía una retención sin tasa', () => {
    const unknown = item('2025-02-15', '9', { estimate: { gross: '9', withholding: null, net: null } })
    expect(updateRows([], [unknown])[0]!.withholding).toBe('')
  })
})

describe('importes', () => {
  it('convierte la tasa sin punto flotante', () => {
    expect(['10', '9.5', '0.07', '10.123', '100', '1,5', ''].map(toFraction)).toEqual(
      ['0.1', '0.095', '0.0007', '0.10123', '1', '1,5', ''])
    expect(['0.1', '0.095', '0.0007', '1'].map(toPercent)).toEqual(['10', '9.5', '0.07', '100'])
  })
  it('resta en centavos', () => {
    expect(difference('930.50', '930')).toBe('0.50')
    expect(difference('1,929.99', '1930')).toBe('-0.01')
    expect(difference('930', '930')).toBe('0.00')
    expect([difference('', '1'), difference('x', '1'), difference('1', null)]).toEqual([null, null, null])
  })
})
