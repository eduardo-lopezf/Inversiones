/** Escenarios 1 y 4 de specs/003-ordenes-etf/quickstart.md: código, límites, reglas y paro. */
import { expect, test } from '@playwright/test'
import { field, login, phone, watchProblems } from './helpers'

test('activar el código, definir límites y usar el paro', async ({ page }) => {
  test.setTimeout(120_000)
  const problems = watchProblems(page)
  await login(page, 'limites')

  await page.getByRole('link', { name: 'Cuentas y ETF' }).click()
  await field(page, 'Nombre').fill('Bolsa demo')
  await page.getByRole('button', { name: 'Agregar cuenta' }).click()
  await expect(page.getByText('Bolsa demo')).toBeVisible()
  for (const ticker of ['AAA', 'BBB']) {
    await field(page, 'Nombre del ETF').fill(`ETF ${ticker}`)
    await field(page, 'Clave').fill(ticker)
    await page.getByRole('button', { name: 'Agregar ETF' }).click()
    await expect(page.getByText(`${ticker} · SIC · MXN`)).toBeVisible()
  }

  // Sin segundo factor no se pueden definir los primeros límites
  await page.getByRole('link', { name: 'Reglas y límites' }).click()
  await field(page, 'Máximo por orden (MXN)').fill('10,000')
  await field(page, 'Máximo por mes (MXN)').fill('15000')
  await page.getByLabel('AAA · SIC').check()
  await page.getByRole('button', { name: 'Guardar límites' }).click()
  await expect(page.getByRole('alert')).toBeVisible()

  await page.getByRole('link', { name: 'Configuración' }).click()
  await field(page, 'Tu contraseña de esta aplicación').fill(process.env.E2E_PASSWORD!)
  await page.getByRole('button', { name: 'Activar', exact: true }).click()
  await expect(page.getByRole('img', { name: 'Código QR con la clave' })).toBeVisible()
  const code = phone(await field(page, 'Clave').inputValue())
  await field(page, 'Código de 6 dígitos').fill(await code())
  await page.getByRole('button', { name: 'Confirmar activación' }).click()
  await expect(page.getByRole('status').getByRole('listitem')).toHaveCount(10)
  await page.getByRole('button', { name: 'Ya los guardé' }).click()
  await expect(page.getByText('Te quedan 10 códigos de recuperación')).toBeVisible()
  await expect(page.getByRole('row', { name: /Código de 6 dígitos activado/ })).toBeVisible()

  await page.getByRole('link', { name: 'Reglas y límites' }).click()
  await field(page, 'Máximo por orden (MXN)').fill('10,000')
  await field(page, 'Máximo por mes (MXN)').fill('15000')
  await page.getByLabel('AAA · SIC').check()
  await page.getByRole('button', { name: 'Guardar límites' }).click()
  await field(page, 'Código de 6 dígitos').fill(await code())
  await page.getByRole('button', { name: 'Guardar límites' }).click()
  await expect(page.getByText('Límites guardados.')).toBeVisible()
  await expect(page.getByRole('row', { name: /^Real/ }).getByRole('cell')).toHaveText(['0.00 MXN', '15,000.00 MXN'])

  // Reducir no pide código
  await field(page, 'Máximo por orden (MXN)').fill('9000')
  await expect(field(page, 'Código de 6 dígitos')).toHaveCount(0)
  await page.getByRole('button', { name: 'Guardar límites' }).click()
  await expect(page.getByText('Límites guardados.')).toBeVisible()

  await field(page, 'Cuenta de la comisión').selectOption({ label: 'Bolsa demo' })
  await field(page, 'Comisión (%)').fill('0.25')
  await field(page, 'IVA de la comisión (%)').fill('16')
  await page.getByRole('button', { name: 'Guardar comisión' }).click()
  await expect(page.getByText('Bolsa demo: 0.25 % más 16 % de IVA')).toBeVisible()

  await field(page, 'ETF 1').selectOption({ label: 'AAA · SIC' })
  await field(page, 'Porcentaje 1').fill('60')
  await expect(page.getByText('Debe ser 100 %')).toBeVisible()
  await page.getByRole('button', { name: 'Agregar otro ETF' }).click()
  await field(page, 'ETF 2').selectOption({ label: 'BBB · SIC' })
  await field(page, 'Porcentaje 2').fill('40')
  await field(page, 'Aportación (opcional)').fill('10,000')
  await field(page, 'Días del mes').fill('15, 1')
  await page.getByRole('button', { name: 'Guardar reglas' }).click()
  await expect(page.getByText('Reglas guardadas.')).toBeVisible()
  await page.reload()
  await expect(field(page, 'Días del mes')).toHaveValue('1, 15')

  // El paro es inmediato; quitarlo pide el código
  await page.getByRole('button', { name: 'Activar el paro' }).click()
  await expect(page.getByText('Paro activo.')).toBeVisible()
  await page.getByRole('link', { name: 'Órdenes' }).click()
  await expect(page.getByText('Paro activo.')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Preparar' })).toHaveCount(0)
  await page.getByRole('link', { name: 'Ir a Reglas y límites' }).click()
  await page.getByRole('button', { name: 'Quitar el paro' }).click()
  await field(page, 'Código de 6 dígitos').fill(await code())
  await page.getByRole('button', { name: 'Confirmar y quitar el paro' }).click()
  await expect(page.getByRole('button', { name: 'Activar el paro' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Habilitar órdenes reales' })).toBeDisabled()
  expect(problems).toEqual([])
})
