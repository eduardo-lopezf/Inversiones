import { describe, expect, it } from 'vitest'
import { emptyOrder, requestIds, sum, toTerms } from '../../src/orders'

describe('toTerms', () => {
  const form = { ...emptyOrder(), account_id: 'a', listing_id: 'l', quantity: '1,900', limit_price: '$500.10' }
  it('envía los números como texto y sin comas', () => {
    expect(toTerms(form)).toEqual(
      { account_id: 'a', listing_id: 'l', side: 'BUY', quantity: '1900', limit_price: '500.10' })
  })
  it('incluye la vigencia solo si se eligió', () => {
    expect(toTerms({ ...form, valid_until: '2026-12-24' })).toHaveProperty('valid_until', '2026-12-24')
  })
  it('no interpreta lo ambiguo', () => {
    expect(toTerms({ ...form, quantity: '1,9' }).quantity).toBe('1,9')
  })
})

describe('requestIds', () => {
  const counter = () => { let n = 0; return requestIds(() => `id-${++n}`) }
  it('reutiliza el identificador al reintentar lo mismo', () => {
    const ids = counter()
    expect([ids.for({ q: '1' }), ids.for({ q: '1' })]).toEqual(['id-1', 'id-1'])
  })
  it('lo renueva si cambian los datos o ya se preparó', () => {
    const ids = counter()
    expect([ids.for({ q: '1' }), ids.for({ q: '2' }), ids.for({ q: '1' })]).toEqual(['id-1', 'id-2', 'id-3'])
    ids.done()
    expect(ids.for({ q: '1' })).toBe('id-4')
  })
})

describe('sum', () => {
  it('suma sin errores de punto flotante', () => {
    expect(sum(['0.1', '0.2'])).toBe('0.3')
    expect(sum(['33.3333333333', '33.3333333333', '33.3333333334'])).toBe('100')
    expect(sum([])).toBe('0')
  })
  it('no suma lo que no es un número', () => expect(sum(['60', ''])).toBeNull())
})
