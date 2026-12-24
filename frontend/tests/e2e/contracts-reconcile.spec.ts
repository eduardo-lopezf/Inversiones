/** Recorrido 2 de specs/002-renta-fija-bim/quickstart.md: un interés olvidado aparece como diferencia de 757.15. */
import { expect, test } from '@playwright/test'
import { confirm, expectRow, field, login, referenceCase, watchProblems } from './helpers'
import { day } from '../../src/format'

test('conciliar contratos, encontrar el interés faltante y señalar uno sin registrar', async ({ page }) => {
  const problems = watchProblems(page)
  await login(page, 'contratos-conciliacion')
  await referenceCase(page, ['2026-02-15', '2026-04-15'])

  // Propone solo lo vigente en esa fecha, sin revelar el capital registrado
  await page.getByRole('link', { name: 'Conciliar' }).click()
  await field(page, 'Saldos a la fecha').fill('2026-04-16')
  await expect(page.getByText('Escribe lo que muestra BIM en esa fecha')).toBeVisible()
  await expect(field(page, 'Capital de CEDE enero')).toHaveValue('')
  await expect(field(page, 'Capital de PRLV enero')).toHaveCount(0)
  await field(page, 'Capital de CEDE enero').fill('120,000')
  await field(page, 'Total MXN').fill('134,737.09')
  await page.getByRole('button', { name: 'Comparar' }).click()

  const result = page.getByRole('region', { name: 'Conciliación de BIM demo' })
  await expect(result.getByText('Con diferencias')).toBeVisible()
  await expect(result.getByRole('columnheader', { name: 'BIM' })).toBeVisible()
  await expectRow(page, 'CEDE enero', '120,000.00 MXN', '120,000.00 MXN', '0.00 MXN', '')
  await expectRow(page, 'Efectivo total MXN', '134,737.09 MXN', '133,979.94 MXN', '757.15 MXN',
    /Registrar movimiento\s*Registrar pago de un contrato/)

  await result.getByRole('link', { name: 'Registrar pago de un contrato' }).click()
  await page.getByRole('button', { name: 'CEDE enero' }).click()
  await page.getByRole('button', { name: `Registrar el pago del ${day('2026-03-15')}` }).click()
  await page.getByRole('button', { name: 'Ver efecto' }).click()
  await confirm(page)
  await page.getByRole('link', { name: 'Conciliar' }).click()
  await result.getByRole('button', { name: 'Recalcular' }).click()
  await expect(result.getByText('Cuadrada')).toBeVisible()

  // Un contrato que solo está en el estado de cuenta
  await field(page, 'Saldos a la fecha').fill('2026-04-17')
  await field(page, 'Capital de CEDE enero').fill('120000')
  await field(page, 'Total MXN').fill('134737.09')
  await page.getByRole('button', { name: 'Agregar un contrato que no tengo registrado' }).click()
  await field(page, 'Contrato sin registrar 1').fill('Folio 99')
  await field(page, 'Su capital 1 (MXN)').fill('0')
  await page.getByRole('button', { name: 'Comparar' }).click()
  await expect(page.getByText('Debe ser mayor que 0')).toBeVisible()
  await field(page, 'Su capital 1 (MXN)').fill('50,000')
  await page.getByRole('button', { name: 'Comparar' }).click()
  await expect(result).toHaveCount(2)
  await expectRow(page, 'Sin registrar: Folio 99', '50,000.00 MXN', '0.00 MXN', '50,000.00 MXN',
    /Registrar contrato\s*Después haz otra conciliación/)
  await result.first().getByRole('link', { name: 'Registrar contrato' }).click()
  await expect(page.getByRole('heading', { name: 'Registrar contrato' })).toBeVisible()
  await expect(field(page, 'Cuenta').locator('option:checked')).toHaveText('BIM demo')

  // En un teléfono las tablas se desplazan, no la página
  await page.setViewportSize({ width: 375, height: 812 })
  for (const path of ['/contratos', '/conciliar']) {
    await page.goto(path)
    await expect(page.getByRole('table').first()).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), path).toBeLessThanOrEqual(0)
  }
  expect(problems).toEqual([])
})
