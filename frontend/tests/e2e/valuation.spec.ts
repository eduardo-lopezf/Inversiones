/** Recorrido 3 de quickstart.md: un ETF en pesos y otro en dólares, con las cifras de ambas tablas. */
import { expect, test, type Page } from '@playwright/test'
import { confirm, expectRow, field, fill, login, watchProblems } from './helpers'

const figure = (page: Page, name: string) =>
  page.locator('.figures > div').filter({ has: page.getByText(name, { exact: true }) }).getByRole('definition')

test('valuar en MXN, separar el efecto del dólar y señalar lo que falta', async ({ page }) => {
  const problems = watchProblems(page)
  await login(page, 'valuacion')
  await page.getByRole('link', { name: 'Cuentas y ETF' }).click()
  await field(page, 'Nombre').fill('Bolsa')
  await page.getByRole('button', { name: 'Agregar cuenta' }).click()
  await field(page, 'Nombre del ETF').fill('ETF Doble')
  await field(page, 'Clave').fill('DOS')
  await page.getByRole('button', { name: 'Agregar ETF' }).click()
  await expect(page.getByText('DOS · SIC · MXN')).toBeVisible()
  await page.getByRole('combobox', { name: 'ETF' }).selectOption({ label: 'ETF Doble' })
  await field(page, 'Mercado').selectOption({ label: 'EE. UU.' })
  await field(page, 'Clave').fill('DOS')
  await page.getByRole('button', { name: 'Agregar ETF' }).click()
  await expect(page.getByText('DOS · EE. UU. · USD')).toBeVisible()

  await page.getByRole('link', { name: 'Capturar', exact: true }).click()
  await fill(page, 'Saldo inicial', '2026-01-02', { 'ETF (opcional)': 'DOS · SIC · ETF Doble',
    'Títulos que ya tienes': '24', 'Costo total (opcional)': '1,281.392' })
  await confirm(page)
  await field(page, 'Tipo de movimiento').selectOption({ label: 'Depósito' })
  await field(page, 'Moneda').selectOption('USD')
  await fill(page, 'Depósito', '2026-01-02', { Importe: '200' })
  await confirm(page)
  // El tipo de cambio se pide al elegir un ETF en dólares
  await field(page, 'Tipo de movimiento').selectOption({ label: 'Compra' })
  await field(page, 'ETF').selectOption({ label: 'DOS · EE. UU. · ETF Doble' })
  await field(page, /^Tipo de cambio/).fill('18')
  await field(page, /^Fecha del tipo de cambio/).fill('2026-01-05')
  await field(page, /^Fuente del tipo de cambio/).fill('Prueba')
  await fill(page, 'Compra', '2026-01-05', { Títulos: '2', 'Precio por título (USD)': '100' })
  await confirm(page)

  await page.getByRole('link', { name: 'Portafolio' }).click()
  await expect(page.getByText('Falta: Precio de DOS (EE. UU.), Precio de DOS (SIC), Tipo de cambio MXN por USD.')).toBeVisible()
  await page.getByRole('link', { name: 'Capturar precios' }).click()
  await page.getByRole('button', { name: 'Actualizar con Banxico' }).click()
  await expect(page.getByRole('alert')).toContainText('Falta el token de Banxico')

  // Un valor rechazado no impide guardar los demás
  await field(page, 'Fecha del precio').fill('2026-01-09')
  await field(page, 'Precio de DOS (EE. UU.) en USD').fill('110')
  await field(page, 'Precio de DOS (SIC) en MXN').fill('0')
  await field(page, 'Tipo de cambio, MXN por USD').fill('17.50')
  await page.getByRole('button', { name: 'Guardar precios' }).click()
  await expect(page.getByText('Se guardaron 2 valores.')).toBeVisible()
  await expect(page.getByText('Debe ser mayor que cero')).toBeVisible()

  await page.getByRole('link', { name: 'Portafolio' }).click()
  await field(page, 'A la fecha').fill('2026-01-09')
  await expect(page.getByText('Falta: Precio de DOS (SIC).')).toBeVisible()
  await expect(figure(page, 'Valor parcial')).toHaveText('3,850.00 MXN')
  await expect(figure(page, 'Rendimiento')).toHaveText('—')

  await page.getByRole('link', { name: 'Capturar precios' }).click()
  await field(page, 'Fecha del precio').fill('2026-01-09')
  await field(page, 'Precio de DOS (SIC) en MXN').fill('60')
  await page.getByRole('button', { name: 'Guardar precios' }).click()
  await expect(page.getByText('Se guardó 1 valor.')).toBeVisible()
  await page.getByRole('link', { name: 'Portafolio' }).click()
  await field(page, 'A la fecha').fill('2026-01-09')
  await expect(figure(page, 'Valor total')).toHaveText('5,290.00 MXN')
  await expectRow(page, 'DOS SIC ETF Doble', 'Bolsa', '24', /60 MXN.*09 ene 2026.*Bancanet/, '1,440.00 MXN',
    '1,281.39 MXN', /158\.61 MXN.*12\.38 %/, '0.00 MXN')
  await expectRow(page, 'DOS EE. UU. ETF Doble', 'Bolsa', '2', /110 USD/, /3,850\.00 MXN.*220\.00 USD/,
    /3,600\.00 MXN.*200\.00 USD/, /250\.00 MXN.*6\.94 %.*Por el ETF: 350\.00.*Por el dólar: -100\.00/, '0.00 MXN')
  await expectRow(page, 'ETF Doble', /DOS · SIC: 1,440\.00 MXN.*DOS · EE\. UU\.: 3,850\.00 MXN/, '5,290.00 MXN', '100.00 %')
  await expect(page.getByText('No hay dividendos en este periodo.')).toBeVisible()

  // Vender uno separa también la ganancia realizada
  await page.getByRole('link', { name: 'Capturar', exact: true }).click()
  await field(page, 'Tipo de movimiento').selectOption({ label: 'Venta' })
  await field(page, 'ETF').selectOption({ label: 'DOS · EE. UU. · ETF Doble' })
  await field(page, /^Tipo de cambio/).fill('17.50')
  await field(page, /^Fecha del tipo de cambio/).fill('2026-01-09')
  await field(page, /^Fuente del tipo de cambio/).fill('Prueba')
  await fill(page, 'Venta', '2026-01-09', { Títulos: '1', 'Precio por título (USD)': '110' })
  await confirm(page)
  await page.getByRole('link', { name: 'Portafolio' }).click()
  await field(page, 'A la fecha').fill('2026-01-09')
  await expect(page.getByText(/125\.00 MXN.*Por el ETF: 175\.00.*Por el dólar: -50\.00/).first()).toBeVisible()

  await page.setViewportSize({ width: 375, height: 812 })
  for (const path of ['/', '/catalogo']) {
    await page.goto(path)
    await expect(page.getByRole('table').first()).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), path).toBeLessThanOrEqual(0)
  }
  expect(problems).toEqual([])
})
