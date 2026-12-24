import { describe, expect, it } from 'vitest'
import { decimal, money, plusDays, toPlain } from '../../src/format'

describe('decimal', () => {
  it.each([
    ['1281.392', 2, '1,281.39'], ['0.005', 2, '0.01'], ['-0.005', 2, '-0.01'], ['-0.004', 2, '0.00'],
    ['999.999', 2, '1,000.00'], ['123456789012345678.1234567891', 2, '123,456,789,012,345,678.12'], ['5', 2, '5.00'],
  ])('redondea %s sin punto flotante', (value, places, expected) => {
    expect(decimal(value, places)).toBe(expected)
  })
  it('conserva los decimales de los títulos', () => {
    expect(decimal('1234.5678')).toBe('1,234.5678')
    expect(decimal('24')).toBe('24')
  })
  it('muestra lo desconocido como tal, nunca como cero', () => {
    expect(decimal(null, 2)).toBe('—')
    expect(money(null, 'MXN')).toBe('—')
    expect(money('0', 'MXN')).toBe('0.00 MXN')
  })
})

describe('toPlain', () => {
  it.each([['1,234.50', '1234.50'], [' $ 120 ', '120'], ['1,000,000', '1000000'], ['12.5', '12.5']])(
    'acepta %s', (typed, expected) => expect(toPlain(typed)).toBe(expected))
  it.each(['120,50', '1,23', '12,34.5', 'abc'])('no adivina %s: lo rechazará la validación', (typed) =>
    expect(toPlain(typed)).toBe(typed))
})

describe('plusDays', () => {
  it.each([['2026-12-23', 90, '2027-03-23'], ['2028-02-28', 1, '2028-02-29']])('%s más %i días', (from, days, to) => {
    expect(plusDays(from, days)).toBe(to)
  })
})
