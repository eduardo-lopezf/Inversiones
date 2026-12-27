/** Escenarios 2 y 3 de specs/003-ordenes-etf/quickstart.md. tests/seed_orders.py deja lista la cuenta del caso. */
import { readFile } from 'node:fs/promises'
import { expect, test, type Page } from '@playwright/test'
import { expectRow, field, login, phone, watchProblems } from './helpers'

type Code = () => Promise<string>

async function prepare(page: Page, side: string, etf: string, quantity: string, price: string) {
  await field(page, 'Operación').selectOption({ label: side })
  await field(page, 'ETF').selectOption({ label: `${etf} · SIC · ETF Ejemplo` })
  await field(page, 'Títulos').fill(quantity)
  await field(page, 'Precio límite (MXN)').fill(price)
  await page.getByRole('button', { name: 'Preparar', exact: true }).click()
  return page.getByRole('article', { name: `${side} de ${quantity} ${etf}` })
}

async function approve(page: Page, order: ReturnType<Page['getByRole']>, code: Code) {
  await order.getByRole('button', { name: 'Aprobar…' }).click()
  const dialog = page.getByRole('dialog')
  await field(page, 'Código de 6 dígitos').fill(await code())
  await dialog.getByRole('button', { name: 'Aprobar esta orden' }).click()
  await expect(dialog).toHaveCount(0)
  await expect(order.getByText('Aprobada', { exact: true })).toBeVisible()
}

async function fillReal(page: Page, order: ReturnType<Page['getByRole']>, values: Record<string, string>) {
  await order.getByRole('link', { name: 'Registrar ejecución' }).click()
  await expect(page.getByText('Copia de Bancanet lo que realmente se ejecutó')).toBeVisible()
  for (const [label, value] of Object.entries(values)) await field(page, label).fill(value)
  await page.getByRole('button', { name: 'Ver efecto' }).click()
}

test('practicar, habilitar y completar una orden real en partes', async ({ page }) => {
  test.setTimeout(150_000)
  const problems = watchProblems(page)
  const code = phone((await readFile(process.env.E2E_TOTP_FILE!, 'utf8')).trim())
  await login(page, 'ordenes')

  await page.getByRole('link', { name: 'Órdenes' }).click()
  await expect(page.getByText('Compra: pendiente')).toBeVisible()
  for (const [side, etf, quantity, price] of [['Compra', 'AAA', '1', '500'], ['Venta', 'BBB', '1', '250']] as const) {
    const order = await prepare(page, side, etf, quantity, price)
    await approve(page, order, code)
    await order.getByRole('button', { name: 'Simular la captura' }).click()
    await order.getByRole('button', { name: 'Simular', exact: true }).click()
    await expect(order.getByText('Ejecutada', { exact: true })).toBeVisible()
  }
  await expect(page.getByText('Venta: completa')).toBeVisible()
  // La práctica no toca lo real
  await page.getByRole('link', { name: 'Portafolio' }).click()
  await expectRow(page, 'Bolsa', '10,000.00 MXN', '10,000.00 MXN', '10,000.00 MXN')

  await page.getByRole('link', { name: 'Reglas y límites' }).click()
  await page.getByRole('button', { name: 'Habilitar órdenes reales' }).click()
  await field(page, 'Código de 6 dígitos').fill(await code())
  await page.getByRole('button', { name: 'Confirmar y habilitar' }).click()
  await expect(page.getByText('Habilitadas. Cada una necesita tu aprobación.')).toBeVisible()

  await page.getByRole('link', { name: 'Órdenes' }).click()
  await expect(field(page, 'Ver')).toHaveValue('real')
  await expect(page.getByText('Todavía no hay órdenes.')).toBeVisible()
  await prepare(page, 'Compra', 'AAA', '21', '500')
  await expect(page.getByRole('alert')).toContainText('Rebasa tu máximo por orden')
  const order = await prepare(page, 'Compra', 'AAA', '19', '500')
  await expect(order.getByText('9,527.55 MXN')).toBeVisible()
  await expect(order.getByRole('button', { name: /Ya la capturé/ })).toHaveCount(0)
  await approve(page, order, code)
  await order.getByRole('button', { name: 'Ya la capturé en Bancanet' }).click()
  await expect(order.getByText('En curso', { exact: true })).toBeVisible()

  await fillReal(page, order, { Títulos: '10', 'Precio por título (MXN)': '500', 'Comisión (opcional)': '12.50', 'IVA (opcional)': '2' })
  await expectRow(page, 'Títulos de AAA (SIC)', '100', '110')
  await expectRow(page, 'Efectivo MXN', '10,000.00 MXN', '4,985.50 MXN')
  await page.getByRole('button', { name: 'Confirmar' }).click()
  await expect(order.getByText('Ejecutada en parte')).toBeVisible()
  await expect(order.getByText('Apartado: 4,513.05 MXN')).toBeVisible()

  // Un precio peor que el aprobado se avisa antes de registrar
  await fillReal(page, order, { 'Precio por título (MXN)': '501', 'Comisión (opcional)': '11.25', 'IVA (opcional)': '1.80' })
  await expect(page.getByText('El precio fue peor que el límite aprobado de 500 MXN')).toBeVisible()
  await page.getByRole('button', { name: 'Volver a editar' }).click()
  await expect(field(page, 'Títulos')).toHaveValue('9')
  await field(page, 'Precio por título (MXN)').fill('499.80')
  await page.getByRole('button', { name: 'Ver efecto' }).click()
  await expectRow(page, 'Títulos de AAA (SIC)', '110', '119')
  await expectRow(page, 'Efectivo MXN', '4,985.50 MXN', '474.25 MXN')
  await page.getByRole('button', { name: 'Confirmar' }).click()
  await expect(order.getByText('Ejecutada', { exact: true })).toBeVisible()

  // Revertir la segunda parte vuelve a abrir la orden
  await page.getByRole('link', { name: 'Movimientos' }).click()
  await page.getByRole('row', { name: /Compra.*4,498\.20/ }).getByRole('button', { name: 'Corregir' }).click()
  await expect(field(page, 'Orden que ejecuta (opcional)')).not.toHaveValue('')
  await field(page, 'Motivo de la corrección').fill('No se ejecutó')
  await page.getByLabel('El movimiento no existió: solo cancelarlo').check()
  await page.getByRole('button', { name: 'Ver efecto' }).click()
  await page.getByRole('button', { name: 'Confirmar' }).click()
  await expect(page).toHaveURL('/movimientos')
  await page.getByRole('link', { name: 'Órdenes' }).click()
  await expect(order.getByText('Ejecutada en parte')).toBeVisible()
  await expect(order.getByText('Ejecutados 10 de 19 títulos')).toBeVisible()
  expect(problems).toEqual([])
})
