/** Recorrido 3 de specs/002-renta-fija-bim/quickstart.md: calendario, intereses, constancia y portafolio con Banamex. */
import { readFile } from 'node:fs/promises'
import { expect, test, type Page } from '@playwright/test'
import { confirm, expectRow, field, fill, login, referenceCase, watchProblems } from './helpers'
import { day } from '../../src/format'

const figure = (page: Page, name: string) =>
  page.locator('.figures > div').filter({ has: page.getByText(name, { exact: true }) }).getByRole('definition')

test('ver vencimientos, comparar la constancia y sumar Banamex con BIM', async ({ page }) => {
  // Reúne la captura completa de dos instituciones
  test.setTimeout(60_000)
  const problems = watchProblems(page)
  await login(page, 'intereses')
  await referenceCase(page, ['2026-02-15', '2026-03-15', '2026-04-15'])

  await page.getByRole('link', { name: 'Intereses' }).click()
  const calendar = page.getByRole('region', { name: 'Calendario de pagos' })
  // El pago de mayo ya venció: aparece aunque el periodo sea otro
  await expect(calendar.getByText(/sin registrar\. Aparecen aquí/)).toBeVisible()
  await calendar.getByLabel('Hasta').fill('2020-01-01')
  await expect(calendar.getByText('Debe ser igual o posterior a la fecha inicial')).toBeVisible()
  await calendar.getByLabel('Desde').fill('2026-04-01')
  await calendar.getByLabel('Hasta').fill('2026-04-30')
  const row = (status: string, date: string) =>
    calendar.getByRole('row').filter({ hasText: status }).filter({ hasText: day(date) })
  await expect(row('Falta registrar', '2026-05-15').getByRole('cell')).toHaveText(
    [day('2026-05-15'), 'Falta registrar', '', /900\.00 MXN\s*Estimado/, /88\.77 MXN/, /811\.23 MXN/])
  await expect(row('Pagado', '2026-04-16').getByRole('cell')).toHaveText(
    [/Vencimiento/, 'Pagado', '100,000.00 MXN', '2,527.78 MXN', '224.38 MXN', '2,303.40 MXN'])
  await expect(row('Pagado', '2026-04-15')).toHaveCount(1)

  const interest = page.getByRole('region', { name: 'Intereses cobrados' })
  await interest.getByLabel('Desde').fill('2026-01-01')
  await interest.getByLabel('Hasta').fill('2026-12-31')
  await expectRow(page, 'CEDE enero 2026', '2,700.00 MXN', '266.31 MXN', '2,433.69 MXN')
  await expectRow(page, 'Total 2026', '5,227.78 MXN', '490.69 MXN', '4,737.09 MXN')
  const download = page.waitForEvent('download')
  await interest.getByRole('link', { name: 'Exportar estos pagos a CSV' }).click()
  const csv = await readFile(await (await download).path(), 'utf8')
  expect(csv.trim().split('\n')).toHaveLength(5)

  await field(page, 'Año de la constancia').fill('2026')
  await field(page, 'Interés nominal (MXN)').fill('5,227.78')
  await field(page, 'ISR retenido (MXN)').fill('-1')
  await page.getByRole('button', { name: 'Comparar constancia' }).click()
  await expect(page.getByText('No puede ser negativo')).toBeVisible()
  await field(page, 'ISR retenido (MXN)').fill('500')
  await page.getByRole('button', { name: 'Comparar constancia' }).click()
  const certificates = page.getByRole('region', { name: 'Constancias fiscales' })
  await expect(certificates.getByRole('row').filter({ hasText: 'ISR retenido' }).getByRole('cell')).toHaveText(
    ['ISR retenido', '500.00 MXN', '490.69 MXN', '9.31 MXN'])
  await expect(certificates.getByRole('row').filter({ hasText: 'Interés nominal' }).getByRole('cell').last())
    .toHaveText('0.00 MXN')

  await expectRow(page, '2026', '0.9 %', /Ley de Ingresos/)
  await page.getByText('Agregar o corregir la tasa de un año').click()
  await field(page, 'Año de la tasa').fill('2025')
  await field(page, 'Tasa anual de ISR (%)').fill('0.50')
  await field(page, 'Fuente de la tasa').fill('Prueba')
  await page.getByRole('button', { name: 'Guardar tasa' }).click()
  await expectRow(page, '2025', '0.5 %', /Prueba\s*Agregada por ti/)

  // Una cuenta de Banamex junto a la de BIM
  await page.getByRole('link', { name: 'Cuentas y ETF' }).click()
  await field(page, 'Institución').selectOption('BANAMEX')
  await field(page, 'Nombre').fill('Bolsa')
  await page.getByRole('button', { name: 'Agregar cuenta' }).click()
  await field(page, 'Nombre del ETF').fill('ETF Uno')
  await field(page, 'Clave').fill('UNO')
  await page.getByRole('button', { name: 'Agregar ETF' }).click()
  await expect(page.getByText('UNO · SIC · MXN')).toBeVisible()
  await page.getByRole('link', { name: 'Capturar', exact: true }).click()
  await fill(page, 'Saldo inicial', '2026-01-02', { Cuenta: 'Bolsa', 'ETF (opcional)': 'UNO · SIC · ETF Uno',
    'Títulos que ya tienes': '10', 'Costo total (opcional)': '1000' })
  await confirm(page)
  await page.getByRole('link', { name: 'Cuentas y ETF' }).click()
  await field(page, 'Fecha del precio').fill('2026-04-16')
  await field(page, 'Precio de UNO (SIC) en MXN').fill('120')
  await page.getByRole('button', { name: 'Guardar precios' }).click()
  await expect(page.getByText('Se guardó 1 valor.')).toBeVisible()

  await page.getByRole('link', { name: 'Portafolio' }).click()
  await expect(page.getByText('Pagos vencidos sin registrar')).toBeVisible()
  await expect(page.getByText(`CEDE enero: interés del ${day('2026-05-15')}`)).toBeVisible()
  await field(page, 'A la fecha').fill('2026-04-16')
  await expect(figure(page, 'Valor total')).toHaveText('255,937.09 MXN')
  await expect(figure(page, 'En ETF')).toHaveText('1,200.00 MXN')
  await expect(figure(page, 'En renta fija')).toHaveText('120,000.00 MXN')
  await expect(figure(page, 'En efectivo')).toHaveText('134,737.09 MXN')
  await field(page, 'A la fecha').fill('2026-04-30')
  await expectRow(page, 'CEDE enero CEDE', 'BIM demo', 'Vigente', day('2027-01-15'), '120,000.00 MXN', '450.00 MXN')
  await expect(figure(page, 'Valor total')).toHaveText('255,937.09 MXN')
  await field(page, 'Mercado').selectOption({ label: 'SIC' })
  await expect(page.getByText('no se incluyen el efectivo ni la renta fija')).toBeVisible()
  await expect(figure(page, 'Valor total')).toHaveText('1,200.00 MXN')

  await page.setViewportSize({ width: 375, height: 812 })
  for (const path of ['/', '/intereses']) {
    await page.goto(path)
    await expect(page.getByRole('table').first()).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), path).toBeLessThanOrEqual(0)
  }
  expect(problems).toEqual([])
})
