/** Recorrido 2 de quickstart.md: un dividendo olvidado aparece como diferencia de 18.00 y al registrarlo cuadra. */
import { readFile } from 'node:fs/promises'
import { expect, test } from '@playwright/test'
import { confirm, expectRow, field, fill, login, watchProblems } from './helpers'

const ACCOUNT = 'Bolsa por conciliar'
const ETF = 'CONC · SIC · ETF Conciliado'
// PNG de un píxel
const PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64')

test('conciliar, encontrar el dividendo faltante y cuadrar', async ({ page }) => {
  const problems = watchProblems(page)
  await login(page, 'conciliacion')
  await page.getByRole('link', { name: 'Cuentas y ETF' }).click()
  await field(page, 'Nombre').fill(ACCOUNT)
  await page.getByRole('button', { name: 'Agregar cuenta' }).click()
  await expect(page.getByText(ACCOUNT)).toBeVisible()
  await field(page, 'Nombre del ETF').fill('ETF Conciliado')
  await field(page, 'Clave').fill('CONC')
  await page.getByRole('button', { name: 'Agregar ETF' }).click()
  await expect(page.getByText('CONC · SIC · MXN')).toBeVisible()

  // El caso de referencia sin el dividendo
  await page.getByRole('link', { name: 'Capturar', exact: true }).click()
  await fill(page, 'Saldo inicial', '2026-01-02', { Cuenta: ACCOUNT, 'ETF (opcional)': ETF,
    'Títulos que ya tienes': '10', 'Costo total (opcional)': '1000', 'Efectivo inicial (opcional)': '5000' })
  await confirm(page)
  const trade = { ETF, Títulos: '5', 'Precio por título (MXN)': '120', 'Comisión (opcional)': '1.50',
    'IVA (opcional)': '0.24' }
  await fill(page, 'Compra', '2026-01-05', trade)
  await confirm(page)
  await fill(page, 'Venta', '2026-01-06', { ...trade, Títulos: '3', 'Precio por título (MXN)': '130',
    'Comisión (opcional)': '1', 'IVA (opcional)': '0.16' })
  await confirm(page)
  await fill(page, 'Split', '2026-01-08', { ETF, 'Por cada… títulos': '1', 'Recibes… títulos': '2' })
  await confirm(page)
  await fill(page, 'Depósito', '2026-01-09', { Importe: '1000' })
  await confirm(page)

  await page.getByRole('link', { name: 'Portafolio' }).click()
  await expect(page.getByText(`${ACCOUNT}: nunca conciliada`)).toBeVisible()
  await page.getByRole('link', { name: 'Conciliar tus cuentas' }).click()
  await field(page, 'Cuenta').selectOption({ label: ACCOUNT })
  await field(page, 'Saldos a la fecha').fill('2026-01-09')
  await field(page, 'CONC (SIC)').fill('24')
  await field(page, 'Total MXN').fill('5,805.10')

  await field(page, /^Evidencia/).setInputFiles({ name: 'pagina.png', mimeType: 'image/png', buffer: Buffer.from('<html>') })
  await expect(page.getByText('Solo se admiten imágenes PNG o JPEG y archivos PDF')).toBeVisible()
  await field(page, /^Evidencia/).setInputFiles({ name: 'bancanet.png', mimeType: 'image/png', buffer: PNG })
  await expect(page.getByRole('link', { name: 'bancanet.png' })).toBeVisible()
  await page.getByRole('button', { name: 'Comparar' }).click()

  const result = page.getByRole('region', { name: `Conciliación de ${ACCOUNT}` })
  await expect(result.getByText('Con diferencias')).toBeVisible()
  await expect(result.getByRole('columnheader', { name: 'Bancanet' })).toBeVisible()
  await expectRow(page, 'CONC (SIC)', '24', '24', '0', '')
  await expectRow(page, 'Efectivo total MXN', '5,805.10 MXN', '5,787.10 MXN', '18.00 MXN', 'Registrar movimiento')
  const download = page.waitForEvent('download')
  await result.getByRole('link', { name: 'Descargar evidencia' }).click()
  const file = await download
  expect(file.suggestedFilename()).toBe('bancanet.png')
  expect((await readFile(await file.path())).equals(PNG)).toBe(true)

  // La diferencia lleva a la captura con la cuenta elegida
  await result.getByRole('link', { name: 'Registrar movimiento' }).click()
  await expect(field(page, 'Cuenta').locator('option:checked')).toHaveText(ACCOUNT)
  await fill(page, 'Dividendo', '2026-01-07', { ETF, 'Dividendo bruto': '20', 'Retención (opcional)': '2' })
  await confirm(page)
  await page.getByRole('link', { name: 'Conciliar' }).click()
  await result.getByRole('button', { name: 'Recalcular' }).click()
  await expect(result.getByText('Cuadrada')).toBeVisible()
  await expectRow(page, 'Efectivo total MXN', '5,805.10 MXN', '5,805.10 MXN', '0.00 MXN', '')

  await page.getByRole('link', { name: 'Portafolio' }).click()
  await expect(page.getByText(`${ACCOUNT} cuadra con lo que capturaste al 09 ene 2026`)).toBeVisible()

  // Un movimiento anterior a la conciliación la deja por revisar
  await page.getByRole('link', { name: 'Capturar', exact: true }).click()
  await fill(page, 'Depósito', '2026-01-03', { Cuenta: ACCOUNT, Importe: '1' })
  await confirm(page)
  await page.getByRole('link', { name: 'Portafolio' }).click()
  await expect(page.getByText(`${ACCOUNT}: por revisar al 09 ene 2026`)).toBeVisible()

  // En un teléfono las tablas se desplazan, no la página
  await page.setViewportSize({ width: 375, height: 812 })
  for (const path of ['/', '/movimientos', '/conciliar']) {
    await page.goto(path)
    await expect(page.getByRole('table').first()).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), path).toBeLessThanOrEqual(0)
  }
  expect(problems).toEqual([])
})
