/** Escenario 6 de specs/003-ordenes-etf/quickstart.md, en práctica. tests/seed_orders.py deja lista la cuenta del caso. */
import { readFile } from 'node:fs/promises'
import { expect, request, test } from '@playwright/test'
import { expectRow, field, login, phone, watchProblems } from './helpers'

test('calcular y preparar una aportación y un rebalanceo', async ({ page, baseURL }) => {
  test.setTimeout(90_000)
  const problems = watchProblems(page)
  const code = phone((await readFile(`${process.env.E2E_TOTP_FILE!}-propuestas`, 'utf8')).trim())
  await login(page, 'propuestas')
  await page.getByRole('link', { name: 'Órdenes' }).click()
  await expect(page.getByText('Define tu distribución objetivo')).toBeVisible()

  await page.getByRole('link', { name: 'Reglas y límites' }).first().click()
  await field(page, 'ETF 1').selectOption({ label: 'AAA · SIC' })
  await field(page, 'Porcentaje 1').fill('60')
  await page.getByRole('button', { name: 'Agregar otro ETF' }).click()
  await field(page, 'ETF 2').selectOption({ label: 'BBB · SIC' })
  await field(page, 'Porcentaje 2').fill('40')
  await field(page, 'Aportación (opcional)').fill('10,000')
  await page.getByRole('button', { name: 'Guardar reglas' }).click()
  await expect(page.getByText('Reglas guardadas.')).toBeVisible()

  await page.getByRole('link', { name: 'Órdenes' }).click()
  await expect(field(page, 'Importe a invertir (MXN)')).toHaveValue('10000')
  await page.getByRole('button', { name: 'Calcular propuesta' }).click()
  await expectRow(page, 'Compra de AAA SIC', '19', '500.00 MXN', '9,527.55 MXN')
  await expect(page.getByText('Sobrante: 472.45 MXN')).toBeVisible()
  await expect(page.getByText('Faltan 16,000.00 MXN')).toBeVisible()
  await page.getByRole('button', { name: 'Preparar estas órdenes' }).click()
  const buy = page.getByRole('article', { name: 'Compra de 19 AAA' })
  await expect(buy).toContainText('Propuesta de aportación')
  await expect(buy.getByText('Por aprobar', { exact: true })).toBeVisible()

  // Sin permiso de vender no hay rebalanceo
  await field(page, 'Qué quieres hacer').selectOption('REBALANCE')
  await expect(page.getByText('Sobrante:')).toHaveCount(0)
  await page.getByRole('button', { name: 'Calcular propuesta' }).click()
  await expect(page.getByText('Tus reglas no permiten ventas')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Preparar estas órdenes' })).toHaveCount(0)
  await page.getByRole('link', { name: 'Reglas y límites' }).first().click()
  await page.getByRole('checkbox', { name: /ventas|vender/i }).check()
  await page.getByRole('button', { name: 'Guardar reglas' }).click()
  await expect(page.getByText('Reglas guardadas.')).toBeVisible()

  await page.getByRole('link', { name: 'Órdenes' }).click()
  await field(page, 'Qué quieres hacer').selectOption('REBALANCE')
  await page.getByRole('button', { name: 'Calcular propuesta' }).click()
  await expectRow(page, 'Venta de BBB SIC', '40', '250.00 MXN', '9,971.00 MXN')
  await expectRow(page, 'Compra de AAA SIC', '19', '500.00 MXN', '9,527.55 MXN')
  await expect(page.getByText('ganancia estimada 1,971.00 MXN')).toBeVisible()
  await expect(page.getByText('falta la tasa o el costo')).toBeVisible()
  await expect(page.getByText('Sobrante: 443.45 MXN')).toBeVisible()
  await page.getByRole('button', { name: 'Preparar estas órdenes' }).click()
  const sale = page.getByRole('article', { name: 'Venta de 40 BBB' })
  await expect(sale).toContainText('Propuesta de rebalanceo')

  // Cada una se aprueba por separado
  await sale.getByRole('button', { name: 'Aprobar…' }).click()
  await field(page, 'Código de 6 dígitos').fill(await code())
  await page.getByRole('button', { name: 'Aprobar esta orden' }).click()
  await expect(sale.getByText('Aprobada', { exact: true })).toBeVisible()
  await expect(buy.getByText('Por aprobar', { exact: true })).toBeVisible()

  // Lo que prepara Claude aparece aquí con su motivo, y sigue esperando
  const session = page.context().request
  const headers = { Origin: baseURL! }
  const expires_at = new Date(Date.now() + 86_400_000).toISOString()
  const { token } = await (await session.post('/api/v1/api-tokens', { headers, data: { name: 'Claude', expires_at, can_prepare: true } })).json()
  const [account] = await (await session.get('/api/v1/accounts')).json()
  const claude = await request.newContext({ baseURL, extraHTTPHeaders: { Authorization: `Bearer ${token}` } })
  const made = await claude.post('/api/v1/order-proposals', { data: {
    request_id: 'recorrido-claude', account_id: account.id, kind: 'CONTRIBUTION', mode: 'practice', amount: '1500',
    rationale: 'Aportación que pidió el usuario',
  } })
  expect(made.status()).toBe(201)
  const [order] = (await made.json()).orders
  const approval = { data: { terms_id: order.terms_id, code: '000000' } }
  expect((await claude.post(`/api/v1/orders/${order.id}/approve`, approval)).status()).toBe(403)
  await claude.dispose()
  await page.reload()
  const prepared = page.getByRole('article', { name: 'Compra de 2 AAA' })
  await expect(prepared).toContainText('La preparó Claude')
  await expect(prepared).toContainText('Motivo: Aportación que pidió el usuario')

  await page.setViewportSize({ width: 375, height: 812 })
  await page.getByRole('button', { name: 'Calcular propuesta' }).click()
  await expect(page.getByText('Sobrante:')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
  expect(problems).toEqual([])
})
